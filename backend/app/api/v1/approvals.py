from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.approval import ApprovalDecisionRequest, ApprovalResponse
from app.services import approval_service

router = APIRouter(prefix="/v1/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalResponse])
def list_approvals(
    approval_status: str | None = Query(default=None, alias="status"),
    operation_id: str | None = Query(default=None),
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> list[ApprovalResponse]:
    records = approval_service.list_approvals(
        db,
        tenant_id=ctx.tenant_id,
        approval_status=approval_status,
        operation_id=operation_id,
    )
    return [ApprovalResponse.model_validate(item) for item in records]


@router.get("/{approval_id}", response_model=ApprovalResponse)
def get_approval(
    approval_id: str,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    record = approval_service.get_approval_for_tenant(
        db,
        tenant_id=ctx.tenant_id,
        approval_id=approval_id,
    )
    return ApprovalResponse.model_validate(record)


@router.post("/{approval_id}/decision", response_model=ApprovalResponse)
def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    record = approval_service.decide_approval(
        db,
        ctx=ctx,
        approval_id=approval_id,
        payload=payload,
    )
    return ApprovalResponse.model_validate(record)
