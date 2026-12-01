import time
from uuid import uuid4

from fastapi import HTTPException, status
from jsonschema import Draft7Validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mock_readonly import execute_readonly_mock
from app.adapters.mock_writes import execute_low_risk_write_mock
from app.core.context import ExecutionContext
from app.models.policy import PolicyEffect
from app.models.tool import RiskLevel, ToolDefinition, ToolStatus
from app.schemas.execution import ExecutionStatus, ToolExecuteRequest, ToolExecutionResult
from app.services import audit_service, operation_service, policy_service, registry_service
from app.services.pii_masker import compute_args_hash, mask_pii_data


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
        app_id=payload.context.app_id,
    )
    return http_status, result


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

    # Step 2: Guard high-risk write tools (L2/L3 or supports_prepare=True) from direct auto execution
    if _is_high_risk_write(tool):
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

    # Step 5a: Read-only execution branch
    if tool.is_read_only:
        outcome = execute_readonly_mock(tool, payload.arguments, ctx)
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

    write_outcome = execute_low_risk_write_mock(tool, payload.arguments, ctx)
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
