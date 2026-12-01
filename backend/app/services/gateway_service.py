import time
from uuid import uuid4

from fastapi import HTTPException, status
from jsonschema import Draft7Validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mock_readonly import execute_readonly_mock
from app.core.context import ExecutionContext
from app.models.policy import PolicyEffect
from app.models.tool import RiskLevel, ToolDefinition, ToolStatus
from app.schemas.execution import ExecutionStatus, ToolExecuteRequest, ToolExecutionResult
from app.services import audit_service, policy_service, registry_service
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
        audit_service.record_audit_log(
            db,
            trace_id=trace_id,
            session_id=payload.context.session_id,
            operation_id=operation_id,
            ctx=ctx,
            tool_name=tool.name,
            tool_version=tool.version,
            risk_level=tool.risk_level,
            arguments=payload.arguments,
            args_hash=args_hash,
            policy_decision=policy_eval.decision,
            matched_policy_ids=list(policy_eval.matched_policy_ids),
            result_status=result.status.value,
            business_id=None,
            error_code=result.error_code,
            error_message=result.error_message,
            latency_ms=latency_ms,
            app_id=payload.context.app_id,
        )
        return status.HTTP_403_FORBIDDEN, result

    # Step 2: Guard write operations from direct auto execution in C2
    if not tool.is_read_only:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        error_msg = f"Tool '{tool.name}' is a write operation and cannot execute directly in auto mode"
        result = ToolExecutionResult(
            operation_id=operation_id,
            status=ExecutionStatus.FAILED,
            is_compensatable=tool.is_compensatable,
            retryable=False,
            handoff_required=False,
            policy_decision=policy_eval.decision,
            data=None,
            observation_summary=f"写操作工具 {tool.name} 禁止直接自动执行，需走写操作受控流程。",
            error_code="WRITE_OPERATION_NOT_ALLOWED_IN_AUTO",
            error_message=error_msg,
            latency_ms=latency_ms,
            trace_id=trace_id,
        )
        audit_service.record_audit_log(
            db,
            trace_id=trace_id,
            session_id=payload.context.session_id,
            operation_id=operation_id,
            ctx=ctx,
            tool_name=tool.name,
            tool_version=tool.version,
            risk_level=tool.risk_level,
            arguments=payload.arguments,
            args_hash=args_hash,
            policy_decision=policy_eval.decision,
            matched_policy_ids=list(policy_eval.matched_policy_ids),
            result_status=result.status.value,
            business_id=None,
            error_code=result.error_code,
            error_message=result.error_message,
            latency_ms=latency_ms,
            app_id=payload.context.app_id,
        )
        return status.HTTP_400_BAD_REQUEST, result

    # Step 3: Validate arguments against tool input_schema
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
        audit_service.record_audit_log(
            db,
            trace_id=trace_id,
            session_id=payload.context.session_id,
            operation_id=operation_id,
            ctx=ctx,
            tool_name=tool.name,
            tool_version=tool.version,
            risk_level=tool.risk_level,
            arguments=payload.arguments,
            args_hash=args_hash,
            policy_decision=policy_eval.decision,
            matched_policy_ids=list(policy_eval.matched_policy_ids),
            result_status=result.status.value,
            business_id=None,
            error_code=result.error_code,
            error_message=result.error_message,
            latency_ms=latency_ms,
            app_id=payload.context.app_id,
        )
        return status.HTTP_422_UNPROCESSABLE_ENTITY, result

    # Step 4: Execute read-only adapter and apply PII masking for sensitive tools
    outcome = execute_readonly_mock(tool, payload.arguments, ctx)
    response_data = mask_pii_data(outcome.data) if (outcome.data is not None and _should_mask_response(tool)) else outcome.data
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

    # Step 5: Persist immutable audit log
    audit_service.record_audit_log(
        db,
        trace_id=trace_id,
        session_id=payload.context.session_id,
        operation_id=operation_id,
        ctx=ctx,
        tool_name=tool.name,
        tool_version=tool.version,
        risk_level=tool.risk_level,
        arguments=payload.arguments,
        args_hash=args_hash,
        policy_decision=policy_eval.decision,
        matched_policy_ids=list(policy_eval.matched_policy_ids),
        result_status=result.status.value,
        business_id=result.business_id,
        error_code=result.error_code,
        error_message=result.error_message,
        latency_ms=latency_ms,
        app_id=payload.context.app_id,
    )
    return status.HTTP_200_OK, result
