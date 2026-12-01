from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.operation import CompensateRequest, CompensateResponse, OperationResponse, ReconcileResponse
from app.services import operation_service

router = APIRouter(prefix="/v1/operations", tags=["operations"])


@router.get("/{operation_id}", response_model=OperationResponse)
def get_operation(
    operation_id: str,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> OperationResponse:
    op = operation_service.get_operation_for_tenant(db, tenant_id=ctx.tenant_id, operation_id=operation_id)
    return OperationResponse.model_validate(op)


@router.post("/{operation_id}/compensate", response_model=CompensateResponse)
def compensate_operation(
    operation_id: str,
    payload: CompensateRequest,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> CompensateResponse:
    return operation_service.compensate_operation(
        db,
        ctx=ctx,
        operation_id=operation_id,
        payload=payload,
    )


@router.post("/{operation_id}/reconcile", response_model=ReconcileResponse)
def reconcile_operation(
    operation_id: str,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> ReconcileResponse:
    return operation_service.reconcile_unknown_operation(
        db,
        ctx=ctx,
        operation_id=operation_id,
    )
