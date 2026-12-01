import hmac
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status
from jsonschema import Draft7Validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mock_high_risk_writes import (
    execute_high_risk_write_mock,
    precheck_high_risk_write,
)
from app.adapters.mock_readonly import execute_readonly_mock
from app.adapters.mock_writes import execute_low_risk_write_mock
from app.core.config import settings
from app.core.context import ExecutionContext
from app.models.policy import PolicyEffect
from app.models.tool import RiskLevel, ToolDefinition, ToolStatus
from app.schemas.execution import ExecutionStatus, ToolExecuteRequest, ToolExecutionResult
from app.services import approval_service, audit_service, operation_service, policy_service, registry_service
from app.services.pii_masker import compute_args_hash, mask_pii_data
from app.services.resilience import (
    DownstreamTimeoutError,
    DownstreamTransientError,
    resilience_manager,
)

MAX_READONLY_RETRIES = 2


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_tool_name(raw_name: str) -> str:
    name = raw_name.strip()
    if "." not in name and "__" in name:
        return name.replace("__", ".", 1)
    return name


def _resolve_active_tool(db: Session, tool_name: str, tool_version: str | None) -> ToolDefinition:
    canonical_name = normalize_tool_name(tool_name)
    if tool_version:
        tool = db.scalar(
            select(ToolDefinition).where(
                ToolDefinition.name == canonical_name,
                ToolDefinition.version == tool_version,
                ToolDefinition.status == ToolStatus.ACTIVE.value,
            )
        )
        if tool is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "error_code": "TOOL_NOT_FOUND",
                    "message": f"Active tool '{canonical_name}' version '{tool_version}' not found",
                },
            )
        return tool

    candidates = registry_service.list_tools(db, name=canonical_name, tool_status=ToolStatus.ACTIVE)
    latest = registry_service.select_latest_active_versions(candidates)
    if not latest:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "TOOL_NOT_FOUND",
                "message": f"Active tool '{canonical_name}' not found",
            },
        )
    return latest[0]


def _validate_arguments(tool: ToolDefinition, arguments: dict) -> list[str]:
    validator = Draft7Validator(tool.input_schema)
    errors = sorted(validator.iter_errors(arguments), key=lambda err: list(err.path))
    messages: list[str] = []
    for err in errors:
        path = ".".join(str(p) for p in err.path)
        messages.append(f"{path}: {err.message}" if path else err.message)
    return messages


def _should_mask_response(tool: ToolDefinition) -> bool:
    tags = {str(t).lower() for t in (tool.tags or [])}
    return tool.risk_level == RiskLevel.L1.value or "pii" in tags


def _is_high_risk_write(tool: ToolDefinition) -> bool:
    return (not tool.is_read_only) and (
        tool.supports_prepare or tool.risk_level in (RiskLevel.L2.value, RiskLevel.L3.value)
    )


def _record_and_return(
    db: Session,
    *,
    http_status: int,
    result: ToolExecutionResult,
    ctx: ExecutionContext,
    tool: ToolDefinition,
    payload: ToolExecuteRequest,
    args_hash: str,
    matched_policy_ids: list[str],
    retry_count: int = 0,
) -> tuple[int, ToolExecutionResult]:
    audit_service.record_audit_log(
        db,
        trace_id=result.trace_id,
        session_id=payload.context.session_id,
        operation_id=result.operation_id,
        ctx=ctx,
        tool_name=tool.name,
        tool_version=tool.version,
        risk_level=tool.risk_level,
        arguments=payload.arguments,
        args_hash=args_hash,
        policy_decision=result.policy_decision,
        matched_policy_ids=matched_policy_ids,
        result_status=result.status.value,
        business_id=result.business_id,
        error_code=result.error_code,
        error_message=result.error_message,
        latency_ms=result.latency_ms,
        retry_count=retry_count,
        app_id=payload.context.app_id,
    )
    return http_status, result


def _check_resilience_guardrails(
    db: Session,
    *,
    ctx: ExecutionContext,
    tool: ToolDefinition,
    payload: ToolExecuteRequest,
    operation_id: str,
    trace_id: str,
    args_hash: str,
    matched_ids: list[str],
    started_at: float,
) -> tuple[int, ToolExecutionResult] | None:
    if not resilience_manager.check_rate_limit(ctx.tenant_id, tool.name):
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=True,
            handoff_required=False,
            policy_decision="ALLOW",
            observation_summary=f"工具 {tool.name} 触发租户级限流保护，请稍后重试。",
            error_code="RATE_LIMITED",
            error_message=f"Rate limit exceeded for tenant '{ctx.tenant_id}' on tool '{tool.name}'",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_429_TOO_MANY_REQUESTS,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    if resilience_manager.is_circuit_open(tool.name):
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=True,
            policy_decision="ALLOW",
            observation_summary=f"工具 {tool.name} 下游连续异常已触发熔断降级，建议转人工处理。",
            error_code="CIRCUIT_OPEN",
            error_message=f"Circuit breaker is OPEN for tool '{tool.name}'",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )
    return None


def _invoke_readonly_with_safe_retry(tool: ToolDefinition, arguments: dict, ctx: ExecutionContext):
    retry_count = 0
    for attempt in range(MAX_READONLY_RETRIES + 1):
        fault = resilience_manager.pop_injected_fault(tool.name)
        if fault == "timeout":
            if attempt < MAX_READONLY_RETRIES:
                retry_count += 1
                continue
            resilience_manager.record_failure(tool.name)
            raise DownstreamTimeoutError(f"Downstream timeout calling read-only tool '{tool.name}'")
        if fault == "transient_error":
            if attempt < MAX_READONLY_RETRIES:
                retry_count += 1
                continue
            resilience_manager.record_failure(tool.name)
            raise DownstreamTransientError(f"Downstream transient failure calling read-only tool '{tool.name}'")

        outcome = execute_readonly_mock(tool, arguments, ctx)
        resilience_manager.record_success(tool.name)
        return outcome, retry_count

    raise DownstreamTransientError(f"Exhausted retries for '{tool.name}'")


def _invoke_write_once_no_retry(
    executor,
    *,
    tool: ToolDefinition,
    arguments: dict,
    ctx: ExecutionContext,
    idempotency_key: str,
):
    """Execute a write adapter strictly once; NEVER retry on timeout."""
    fault = resilience_manager.pop_injected_fault(tool.name)
    if fault == "timeout":
        resilience_manager.record_failure(tool.name)
        raise DownstreamTimeoutError(f"Downstream timeout before commit on write tool '{tool.name}'")

    outcome = executor(tool, arguments, ctx)
    if outcome.succeeded:
        resilience_manager.record_downstream_committed(
            tenant_id=ctx.tenant_id,
            idempotency_key=idempotency_key,
            record={
                "business_id": outcome.business_id,
                "compensation_payload": outcome.compensation_payload,
                "data": outcome.data,
            },
        )
    if fault == "timeout_after_commit":
        resilience_manager.record_failure(tool.name)
        raise DownstreamTimeoutError(f"Downstream response timed out after commit on write tool '{tool.name}'")

    resilience_manager.record_success(tool.name)
    return outcome


def _handle_high_risk_prepare(
    db: Session,
    *,
    ctx: ExecutionContext,
    tool: ToolDefinition,
    payload: ToolExecuteRequest,
    operation_id: str,
    trace_id: str,
    args_hash: str,
    matched_ids: list[str],
    started_at: float,
) -> tuple[int, ToolExecutionResult]:
    schema_errors = _validate_arguments(tool, payload.arguments)
    if schema_errors:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        error_msg = "; ".join(schema_errors)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="ALLOW",
            observation_summary=f"工具 {tool.name} 参数校验失败：{error_msg}",
            error_code="INVALID_ARGUMENTS",
            error_message=error_msg,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    precheck = precheck_high_risk_write(tool, payload.arguments, ctx)
    if not precheck.passed:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="REQUIRE_CONFIRM",
            observation_summary=f"预检失败：{precheck.error_message}",
            error_code=precheck.error_code or "PRECHECK_FAILED",
            error_message=precheck.error_message,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_200_OK,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    approval_req = policy_service.evaluate_approval_requirement(tool, payload.arguments)
    approval_id: str | None = None
    ttl_seconds: int | None = None
    if approval_req.requires_approval:
        approval = approval_service.create_approval_request(
            db,
            operation_id=operation_id,
            tenant_id=ctx.tenant_id,
            requester_id=ctx.user_id,
            tool_name=tool.name,
            tool_version=tool.version,
            risk_level=tool.risk_level,
            required_roles=list(approval_req.required_roles),
            impact_summary=precheck.impact_summary,
            arguments=payload.arguments,
        )
        approval_id = approval.approval_id
        ttl_seconds = settings.approval_ttl_seconds

    op, raw_token = operation_service.create_prepared_operation(
        db,
        operation_id=operation_id,
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        tool_name=tool.name,
        tool_version=tool.version,
        risk_level=tool.risk_level,
        args_hash=args_hash,
        is_compensatable=tool.is_compensatable,
        impact_summary=precheck.impact_summary,
        requires_approval=approval_req.requires_approval,
        approval_id=approval_id,
        ttl_seconds=ttl_seconds,
    )
    latency_ms = int((time.perf_counter() - started_at) * 1000)
    decision_label = "REQUIRE_APPROVAL" if approval_req.requires_approval else "REQUIRE_CONFIRM"
    summary_prefix = "预检通过，触发风控规则需人工审批" if approval_req.requires_approval else "预检通过，等待用户二次确认"
    result = ToolExecutionResult(
        operation_id=op.operation_id,
        status=ExecutionStatus.PENDING,
        is_compensatable=tool.is_compensatable,
        policy_decision=decision_label,
        data={
            "phase": "prepare",
            "impact_summary": precheck.impact_summary,
            "requires_approval": approval_req.requires_approval,
            "approval_id": approval_id,
        },
        observation_summary=f"{summary_prefix}：{precheck.impact_summary}",
        confirm_token=raw_token,
        approval_id=approval_id,
        impact_summary=precheck.impact_summary,
        token_expires_at=op.token_expires_at,
        latency_ms=latency_ms,
        trace_id=trace_id,
    )
    return _record_and_return(
        db,
        http_status=status.HTTP_200_OK,
        result=result,
        ctx=ctx,
        tool=tool,
        payload=payload,
        args_hash=args_hash,
        matched_policy_ids=matched_ids,
    )


def _handle_high_risk_commit(
    db: Session,
    *,
    ctx: ExecutionContext,
    tool: ToolDefinition,
    payload: ToolExecuteRequest,
    operation_id: str,
    trace_id: str,
    args_hash: str,
    matched_ids: list[str],
    started_at: float,
) -> tuple[int, ToolExecutionResult]:
    idem_key = payload.idempotency_key.strip() if payload.idempotency_key else None
    confirm_token = payload.confirm_token.strip() if payload.confirm_token else None
    target_op_id = payload.operation_id.strip() if payload.operation_id else None

    if not target_op_id or not confirm_token or not idem_key:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        error_msg = "High-risk commit requires operation_id, confirm_token, and idempotency_key"
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="ALLOW",
            observation_summary="高风险写操作提交缺少必需凭证（operation_id / confirm_token / idempotency_key）。",
            error_code="MISSING_COMMIT_CREDENTIALS",
            error_message=error_msg,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_400_BAD_REQUEST,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    # Idempotency check before token consumption so safe retries return cached result
    existing_idem = operation_service.find_by_idempotency_key(
        db,
        tenant_id=ctx.tenant_id,
        idempotency_key=idem_key,
    )
    if existing_idem is not None:
        if existing_idem.tool_name != tool.name or existing_idem.args_hash != args_hash:
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            result = ToolExecutionResult(
                operation_id=target_op_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                policy_decision="ALLOW",
                observation_summary=f"幂等键 {idem_key} 参数冲突，拒绝提交。",
                error_code="IDEMPOTENCY_CONFLICT",
                error_message=f"idempotency_key '{idem_key}' already bound to different arguments",
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_409_CONFLICT,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )
        cached_result = ToolExecutionResult.model_validate(existing_idem.result_payload)
        return status.HTTP_200_OK, cached_result

    op = operation_service.get_operation_for_tenant(db, tenant_id=ctx.tenant_id, operation_id=target_op_id)
    provided_hash = operation_service.hash_confirm_token(confirm_token)
    if not op.confirm_token_hash or not hmac.compare_digest(provided_hash, op.confirm_token_hash):
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=target_op_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="DENY",
            observation_summary="confirm_token 无效或与 operation_id 不匹配。",
            error_code="INVALID_CONFIRM_TOKEN",
            error_message="confirm_token does not match operation_id",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_403_FORBIDDEN,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    if op.token_consumed_at is not None:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=target_op_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="DENY",
            observation_summary="confirm_token 已被消费，禁止重复使用。",
            error_code="CONFIRM_TOKEN_ALREADY_USED",
            error_message="confirm_token has already been consumed",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_409_CONFLICT,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    now = datetime.now(timezone.utc)
    if op.token_expires_at is not None and _ensure_utc(op.token_expires_at) < now:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=target_op_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="DENY",
            observation_summary="confirm_token 已过期，请重新执行 prepare。",
            error_code="CONFIRM_TOKEN_EXPIRED",
            error_message="confirm_token has expired",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_410_GONE,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    if op.requires_approval:
        provided_approval_id = payload.approval_id.strip() if payload.approval_id else None
        if not provided_approval_id:
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            result = ToolExecutionResult(
                operation_id=target_op_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                policy_decision="REQUIRE_APPROVAL",
                observation_summary="该高风险操作需要人工审批，提交缺少 approval_id。",
                error_code="MISSING_APPROVAL_ID",
                error_message="Commit requires approval_id for operations requiring human approval",
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_400_BAD_REQUEST,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )

        if provided_approval_id != op.approval_id:
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            result = ToolExecutionResult(
                operation_id=target_op_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                policy_decision="DENY",
                observation_summary="提供的 approval_id 与当前操作不匹配。",
                error_code="INVALID_APPROVAL_ID",
                error_message="Provided approval_id does not match operation record",
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_403_FORBIDDEN,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )

        approval = approval_service.get_approval_for_tenant(
            db,
            tenant_id=ctx.tenant_id,
            approval_id=provided_approval_id,
        )
        if approval.status == "PENDING" and _ensure_utc(approval.expires_at) < now:
            approval.status = "EXPIRED"
            db.commit()

        if approval.status == "PENDING":
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            result = ToolExecutionResult(
                operation_id=target_op_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                policy_decision="REQUIRE_APPROVAL",
                observation_summary="审批单仍在待审批中，禁止提前提交。",
                error_code="APPROVAL_PENDING",
                error_message=f"Approval '{provided_approval_id}' is still PENDING",
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_403_FORBIDDEN,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )
        if approval.status == "EXPIRED":
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            result = ToolExecutionResult(
                operation_id=target_op_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                policy_decision="DENY",
                observation_summary="审批单已过期，禁止提交。",
                error_code="APPROVAL_EXPIRED",
                error_message=f"Approval '{provided_approval_id}' has expired",
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_410_GONE,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )
        if approval.status != "APPROVED":
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            result = ToolExecutionResult(
                operation_id=target_op_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                policy_decision="DENY",
                observation_summary="审批单已被驳回，禁止提交。",
                error_code="APPROVAL_REJECTED",
                error_message=f"Approval '{provided_approval_id}' was rejected",
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_403_FORBIDDEN,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )
    elif op.status != "confirmed":
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=target_op_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="REQUIRE_CONFIRM",
            observation_summary="操作尚未完成二次确认，禁止提交执行。",
            error_code="CONFIRMATION_REQUIRED",
            error_message=f"Operation '{target_op_id}' must be confirmed before commit (current status: '{op.status}')",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_403_FORBIDDEN,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    # Anti-tampering (TOCTOU) defense: args_hash and tool_name MUST match prepared snapshot
    if op.tool_name != tool.name or not hmac.compare_digest(args_hash, op.args_hash):
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=target_op_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            policy_decision="DENY",
            observation_summary="检测到提交参数与预检确认参数不一致（疑似参数篡改），已拒绝执行！",
            error_code="ARGS_TAMPERED",
            error_message="Commit arguments hash does not match prepared args_hash",
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_403_FORBIDDEN,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    try:
        write_outcome = _invoke_write_once_no_retry(
            execute_high_risk_write_mock,
            tool=tool,
            arguments=payload.arguments,
            ctx=ctx,
            idempotency_key=idem_key,
        )
    except DownstreamTimeoutError as exc:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        needs_handoff = not tool.is_compensatable
        result = ToolExecutionResult(
            operation_id=target_op_id,
            status=ExecutionStatus.UNKNOWN,
            business_id=None,
            compensation_handle=None,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=needs_handoff,
            policy_decision="ALLOW_WITH_APPROVAL" if op.requires_approval else "ALLOW_WITH_CONFIRM",
            data=None,
            observation_summary=(
                f"高风险写操作 {tool.name} 下游响应超时，结果未知（严禁自动重试）。"
                + ("属不可逆操作，请转人工核对。" if needs_handoff else "请调用对账查单接口收敛状态。")
            ),
            error_code="DOWNSTREAM_TIMEOUT_UNKNOWN",
            error_message=str(exc),
            approval_id=op.approval_id,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        operation_service.finalize_committed_operation(
            db,
            op=op,
            idempotency_key=idem_key,
            op_status=ExecutionStatus.UNKNOWN.value,
            business_id=None,
            compensation_handle=None,
            compensation_payload=None,
            result_payload=result.model_dump(mode="json"),
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_200_OK,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    compensation_handle = (
        f"comp_{uuid4().hex}" if (write_outcome.succeeded and tool.is_compensatable) else None
    )
    latency_ms = int((time.perf_counter() - started_at) * 1000)
    result = ToolExecutionResult(
        operation_id=target_op_id,
        status=ExecutionStatus.SUCCEEDED if write_outcome.succeeded else ExecutionStatus.FAILED,
        business_id=write_outcome.business_id,
        compensation_handle=compensation_handle,
        is_compensatable=tool.is_compensatable,
        retryable=False,
        handoff_required=False,
        policy_decision="ALLOW_WITH_APPROVAL" if op.requires_approval else "ALLOW_WITH_CONFIRM",
        data=write_outcome.data,
        observation_summary=write_outcome.observation_summary,
        error_code=write_outcome.error_code,
        error_message=write_outcome.error_message,
        approval_id=op.approval_id,
        latency_ms=latency_ms,
        trace_id=trace_id,
    )

    operation_service.finalize_committed_operation(
        db,
        op=op,
        idempotency_key=idem_key,
        op_status=result.status.value,
        business_id=result.business_id,
        compensation_handle=compensation_handle,
        compensation_payload=write_outcome.compensation_payload,
        result_payload=result.model_dump(mode="json"),
    )

    return _record_and_return(
        db,
        http_status=status.HTTP_200_OK,
        result=result,
        ctx=ctx,
        tool=tool,
        payload=payload,
        args_hash=args_hash,
        matched_policy_ids=matched_ids,
    )


def execute_tool(
    db: Session,
    ctx: ExecutionContext,
    payload: ToolExecuteRequest,
) -> tuple[int, ToolExecutionResult]:
    started_at = time.perf_counter()
    operation_id = payload.operation_id or f"op_{uuid4().hex[:16]}"
    trace_id = payload.context.trace_id or uuid4().hex
    args_hash = compute_args_hash(payload.arguments)

    tool = _resolve_active_tool(db, payload.tool_name, payload.tool_version)

    # Step 1: Runtime Policy Engine check (never invoke downstream before authorization)
    policy_eval = policy_service.evaluate_execution(db, ctx, tool)
    matched_ids = list(policy_eval.matched_policy_ids)
    if policy_eval.decision != PolicyEffect.ALLOW.value:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=False,
            policy_decision=policy_eval.decision,
            data=None,
            observation_summary=f"策略引擎拒绝执行工具 {tool.name}：{policy_eval.reason}",
            error_code="POLICY_DENIED",
            error_message=policy_eval.reason,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_403_FORBIDDEN,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    # Step 1.5: Rate limit & Circuit breaker guardrails (skip during prepare precheck)
    if payload.phase != "prepare":
        blocked = _check_resilience_guardrails(
            db,
            ctx=ctx,
            tool=tool,
            payload=payload,
            operation_id=operation_id,
            trace_id=trace_id,
            args_hash=args_hash,
            matched_ids=matched_ids,
            started_at=started_at,
        )
        if blocked is not None:
            return blocked

    # Step 2: High-risk write tools (L2/L3 or supports_prepare=True) -> prepare/confirm/commit
    if _is_high_risk_write(tool):
        if payload.phase == "prepare":
            return _handle_high_risk_prepare(
                db,
                ctx=ctx,
                tool=tool,
                payload=payload,
                operation_id=operation_id,
                trace_id=trace_id,
                args_hash=args_hash,
                matched_ids=matched_ids,
                started_at=started_at,
            )
        if payload.phase == "commit":
            return _handle_high_risk_commit(
                db,
                ctx=ctx,
                tool=tool,
                payload=payload,
                operation_id=operation_id,
                trace_id=trace_id,
                args_hash=args_hash,
                matched_ids=matched_ids,
                started_at=started_at,
            )

        latency_ms = int((time.perf_counter() - started_at) * 1000)
        error_msg = f"High-risk write tool '{tool.name}' ({tool.risk_level}) requires prepare/confirm/commit flow"
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=False,
            policy_decision=policy_eval.decision,
            data=None,
            observation_summary=f"高风险写操作工具 {tool.name} 禁止直接自动执行，必须走 prepare/confirm/commit 流程。",
            error_code="HIGH_RISK_WRITE_REQUIRES_PREPARE",
            error_message=error_msg,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_400_BAD_REQUEST,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    # Step 3: Require idempotency_key for L1 low-risk write tools
    idem_key = payload.idempotency_key.strip() if payload.idempotency_key else None
    if not tool.is_read_only and not idem_key:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        error_msg = f"Write tool '{tool.name}' requires a non-empty idempotency_key"
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=False,
            policy_decision=policy_eval.decision,
            data=None,
            observation_summary=f"写操作工具 {tool.name} 缺少必填的 idempotency_key。",
            error_code="MISSING_IDEMPOTENCY_KEY",
            error_message=error_msg,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_400_BAD_REQUEST,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    # Step 4: Validate arguments against tool input_schema
    schema_errors = _validate_arguments(tool, payload.arguments)
    if schema_errors:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        error_msg = "; ".join(schema_errors)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=False,
            policy_decision=policy_eval.decision,
            data=None,
            observation_summary=f"工具 {tool.name} 参数校验失败：{error_msg}",
            error_code="INVALID_ARGUMENTS",
            error_message=error_msg,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    # Step 5a: Read-only execution branch (with safe retry up to MAX_READONLY_RETRIES)
    if tool.is_read_only:
        try:
            outcome, retry_count = _invoke_readonly_with_safe_retry(tool, payload.arguments, ctx)
        except (DownstreamTimeoutError, DownstreamTransientError) as exc:
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            is_timeout = isinstance(exc, DownstreamTimeoutError)
            http_code = status.HTTP_504_GATEWAY_TIMEOUT if is_timeout else status.HTTP_502_BAD_GATEWAY
            result = ToolExecutionResult(
                operation_id=operation_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                retryable=True,
                handoff_required=False,
                policy_decision=policy_eval.decision,
                data=None,
                observation_summary=f"只读工具 {tool.name} 重试 {MAX_READONLY_RETRIES} 次后仍调用失败。",
                error_code="DOWNSTREAM_TIMEOUT" if is_timeout else "DOWNSTREAM_ERROR",
                error_message=str(exc),
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=http_code,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
                retry_count=MAX_READONLY_RETRIES,
            )

        response_data = (
            mask_pii_data(outcome.data) if (outcome.data is not None and _should_mask_response(tool)) else outcome.data
        )
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.SUCCEEDED if outcome.succeeded else ExecutionStatus.FAILED,
            business_id=outcome.business_id,
            compensation_handle=None,
            is_compensatable=tool.is_compensatable,
            retryable=outcome.retryable,
            handoff_required=False,
            policy_decision=policy_eval.decision,
            data=response_data,
            observation_summary=outcome.observation_summary,
            error_code=outcome.error_code,
            error_message=outcome.error_message,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_200_OK,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
            retry_count=retry_count,
        )

    # Step 5b: L1 low-risk idempotent write branch
    assert idem_key is not None
    existing_op = operation_service.find_by_idempotency_key(
        db,
        tenant_id=ctx.tenant_id,
        idempotency_key=idem_key,
    )
    if existing_op is not None:
        if existing_op.tool_name != tool.name or existing_op.args_hash != args_hash:
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            error_msg = (
                f"idempotency_key '{idem_key}' was already used for tool '{existing_op.tool_name}' "
                "with different arguments"
            )
            result = ToolExecutionResult(
                operation_id=operation_id,
                status=ExecutionStatus.FAILED,
                is_compensatable=tool.is_compensatable,
                retryable=False,
                handoff_required=False,
                policy_decision=policy_eval.decision,
                data=None,
                observation_summary=f"幂等键 {idem_key} 参数冲突，拒绝重复执行。",
                error_code="IDEMPOTENCY_CONFLICT",
                error_message=error_msg,
                latency_ms=latency_ms,
                trace_id=trace_id,
            )
            return _record_and_return(
                db,
                http_status=status.HTTP_409_CONFLICT,
                result=result,
                ctx=ctx,
                tool=tool,
                payload=payload,
                args_hash=args_hash,
                matched_policy_ids=matched_ids,
            )

        cached_result = ToolExecutionResult.model_validate(existing_op.result_payload)
        return status.HTTP_200_OK, cached_result

    try:
        write_outcome = _invoke_write_once_no_retry(
            execute_low_risk_write_mock,
            tool=tool,
            arguments=payload.arguments,
            ctx=ctx,
            idempotency_key=idem_key,
        )
    except DownstreamTimeoutError as exc:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        needs_handoff = not tool.is_compensatable
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.UNKNOWN,
            business_id=None,
            compensation_handle=None,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=needs_handoff,
            policy_decision=policy_eval.decision,
            data=None,
            observation_summary=f"写操作 {tool.name} 下游超时进入 unknown 状态（严禁自动重试），请调用对账查单接口收敛。",
            error_code="DOWNSTREAM_TIMEOUT_UNKNOWN",
            error_message=str(exc),
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        operation_service.create_operation_record(
            db,
            operation_id=operation_id,
            tenant_id=ctx.tenant_id,
            user_id=ctx.user_id,
            idempotency_key=idem_key,
            tool_name=tool.name,
            tool_version=tool.version,
            risk_level=tool.risk_level,
            args_hash=args_hash,
            op_status=ExecutionStatus.UNKNOWN.value,
            business_id=None,
            is_compensatable=tool.is_compensatable,
            compensation_handle=None,
            compensation_payload=None,
            result_payload=result.model_dump(mode="json"),
        )
        return _record_and_return(
            db,
            http_status=status.HTTP_200_OK,
            result=result,
            ctx=ctx,
            tool=tool,
            payload=payload,
            args_hash=args_hash,
            matched_policy_ids=matched_ids,
        )

    compensation_handle = (
        f"comp_{uuid4().hex}" if (write_outcome.succeeded and tool.is_compensatable) else None
    )
    latency_ms = int((time.perf_counter() - started_at) * 1000)
    result = ToolExecutionResult(
        operation_id=operation_id,
        status=ExecutionStatus.SUCCEEDED if write_outcome.succeeded else ExecutionStatus.FAILED,
        business_id=write_outcome.business_id,
        compensation_handle=compensation_handle,
        is_compensatable=tool.is_compensatable,
        retryable=False,
        handoff_required=False,
        policy_decision=policy_eval.decision,
        data=write_outcome.data,
        observation_summary=write_outcome.observation_summary,
        error_code=write_outcome.error_code,
        error_message=write_outcome.error_message,
        latency_ms=latency_ms,
        trace_id=trace_id,
    )

    operation_service.create_operation_record(
        db,
        operation_id=operation_id,
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        idempotency_key=idem_key,
        tool_name=tool.name,
        tool_version=tool.version,
        risk_level=tool.risk_level,
        args_hash=args_hash,
        op_status=result.status.value,
        business_id=result.business_id,
        is_compensatable=tool.is_compensatable,
        compensation_handle=compensation_handle,
        compensation_payload=write_outcome.compensation_payload,
        result_payload=result.model_dump(mode="json"),
    )

    return _record_and_return(
        db,
        http_status=status.HTTP_200_OK,
        result=result,
        ctx=ctx,
        tool=tool,
        payload=payload,
        args_hash=args_hash,
        matched_policy_ids=matched_ids,
    )
