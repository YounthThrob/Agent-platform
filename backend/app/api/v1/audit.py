from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.audit import AuditLogListResponse, AuditLogResponse
from app.services import audit_service

router = APIRouter(prefix="/v1/audit", tags=["audit"])


@router.get("/logs", response_model=AuditLogListResponse)
def list_audit_logs(
    tool_name: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    operation_id: str | None = Query(default=None),
    trace_id: str | None = Query(default=None),
    policy_decision: str | None = Query(default=None),
    result_status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    total, items = audit_service.query_audit_logs(
        db,
        tenant_id=ctx.tenant_id,
        tool_name=tool_name,
        user_id=user_id,
        operation_id=operation_id,
        trace_id=trace_id,
        policy_decision=policy_decision,
        result_status=result_status,
        limit=limit,
        offset=offset,
    )
    return AuditLogListResponse(
        tenant_id=ctx.tenant_id,
        total=total,
        limit=limit,
        offset=offset,
        items=[AuditLogResponse.model_validate(item) for item in items],
    )
