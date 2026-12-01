from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext
from app.models.audit import AuditLog
from app.services.pii_masker import mask_pii_data


def record_audit_log(
    db: Session,
    *,
    trace_id: str,
    session_id: str | None,
    operation_id: str,
    ctx: ExecutionContext,
    tool_name: str,
    tool_version: str,
    risk_level: str,
    arguments: dict,
    args_hash: str,
    policy_decision: str,
    matched_policy_ids: list[str],
    result_status: str,
    business_id: str | None,
    error_code: str | None,
    error_message: str | None,
    latency_ms: int,
    retry_count: int = 0,
    app_id: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        trace_id=trace_id,
        session_id=session_id,
        operation_id=operation_id,
        tenant_id=ctx.tenant_id,
        app_id=app_id or ctx.app_id,
        user_id=ctx.user_id,
        roles=list(ctx.roles),
        tool_name=tool_name,
        tool_version=tool_version,
        risk_level=risk_level,
        args_summary=mask_pii_data(arguments),
        args_hash=args_hash,
        policy_decision=policy_decision,
        matched_policy_ids=matched_policy_ids,
        result_status=result_status,
        business_id=business_id,
        error_code=error_code,
        error_message=error_message,
        latency_ms=latency_ms,
        retry_count=retry_count,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def query_audit_logs(
    db: Session,
    *,
    tenant_id: str,
    tool_name: str | None = None,
    user_id: str | None = None,
    operation_id: str | None = None,
    trace_id: str | None = None,
    policy_decision: str | None = None,
    result_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[AuditLog]]:
    base_stmt = select(AuditLog).where(AuditLog.tenant_id == tenant_id)
    if tool_name:
        base_stmt = base_stmt.where(AuditLog.tool_name == tool_name)
    if user_id:
        base_stmt = base_stmt.where(AuditLog.user_id == user_id)
    if operation_id:
        base_stmt = base_stmt.where(AuditLog.operation_id == operation_id)
    if trace_id:
        base_stmt = base_stmt.where(AuditLog.trace_id == trace_id)
    if policy_decision:
        base_stmt = base_stmt.where(AuditLog.policy_decision == policy_decision)
    if result_status:
        base_stmt = base_stmt.where(AuditLog.result_status == result_status)

    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    items = list(
        db.scalars(
            base_stmt.order_by(AuditLog.created_at.desc(), AuditLog.audit_id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return int(total), items
