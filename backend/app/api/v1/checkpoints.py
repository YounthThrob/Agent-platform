from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.checkpoint import CheckpointCreateRequest, CheckpointResponse
from app.services import checkpoint_service

router = APIRouter(prefix="/v1/checkpoints", tags=["checkpoints"])


@router.post("", response_model=CheckpointResponse, status_code=status.HTTP_201_CREATED)
def create_checkpoint(
    payload: CheckpointCreateRequest,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> CheckpointResponse:
    return checkpoint_service.save_checkpoint(db, ctx=ctx, payload=payload)


@router.get("", response_model=list[CheckpointResponse])
def list_checkpoints(
    session_id: str | None = Query(default=None),
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> list[CheckpointResponse]:
    return checkpoint_service.list_checkpoints(db, tenant_id=ctx.tenant_id, session_id=session_id)


@router.get("/{checkpoint_id}", response_model=CheckpointResponse)
def get_checkpoint(
    checkpoint_id: str,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> CheckpointResponse:
    return checkpoint_service.get_checkpoint_response(
        db,
        tenant_id=ctx.tenant_id,
        checkpoint_id=checkpoint_id,
    )


@router.post("/{checkpoint_id}/resume", response_model=CheckpointResponse)
def resume_checkpoint(
    checkpoint_id: str,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> CheckpointResponse:
    return checkpoint_service.resume_checkpoint(
        db,
        ctx=ctx,
        checkpoint_id=checkpoint_id,
    )
