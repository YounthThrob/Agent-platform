from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext
from app.models.approval import ApprovalRecord
from app.models.checkpoint import AgentCheckpoint
from app.schemas.checkpoint import CheckpointCreateRequest, CheckpointResponse


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_approval_status(db: Session, tenant_id: str, approval_id: str | None) -> str | None:
    if not approval_id:
        return None
    record = db.scalar(
        select(ApprovalRecord).where(
            ApprovalRecord.approval_id == approval_id,
            ApprovalRecord.tenant_id == tenant_id,
        )
    )
    if record is None:
        return None
    if record.status == "PENDING" and _ensure_utc(record.expires_at) < datetime.now(timezone.utc):
        record.status = "EXPIRED"
        db.commit()
    return record.status


def _to_response(db: Session, ckpt: AgentCheckpoint) -> CheckpointResponse:
    approval_status = _resolve_approval_status(db, ckpt.tenant_id, ckpt.waiting_approval_id)
    ready = ckpt.status == "SUSPENDED" and (
        approval_status == "APPROVED" if ckpt.waiting_approval_id else True
    )
    base = CheckpointResponse.model_validate(ckpt)
    return base.model_copy(update={"approval_status": approval_status, "ready_to_resume": ready})


def save_checkpoint(
    db: Session,
    *,
    ctx: ExecutionContext,
    payload: CheckpointCreateRequest,
) -> CheckpointResponse:
    ckpt = AgentCheckpoint(
        session_id=payload.session_id,
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        state_snapshot=payload.state_snapshot,
        waiting_operation_id=payload.waiting_operation_id,
        waiting_approval_id=payload.waiting_approval_id,
        status="SUSPENDED",
    )
    db.add(ckpt)
    db.commit()
    db.refresh(ckpt)
    return _to_response(db, ckpt)


def get_checkpoint_for_tenant(
    db: Session,
    *,
    tenant_id: str,
    checkpoint_id: str,
) -> AgentCheckpoint:
    ckpt = db.scalar(
        select(AgentCheckpoint).where(
            AgentCheckpoint.checkpoint_id == checkpoint_id,
            AgentCheckpoint.tenant_id == tenant_id,
        )
    )
    if ckpt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "CHECKPOINT_NOT_FOUND",
                "message": f"Checkpoint '{checkpoint_id}' not found",
            },
        )
    return ckpt


def get_checkpoint_response(
    db: Session,
    *,
    tenant_id: str,
    checkpoint_id: str,
) -> CheckpointResponse:
    ckpt = get_checkpoint_for_tenant(db, tenant_id=tenant_id, checkpoint_id=checkpoint_id)
    return _to_response(db, ckpt)


def list_checkpoints(
    db: Session,
    *,
    tenant_id: str,
    session_id: str | None = None,
) -> list[CheckpointResponse]:
    stmt = select(AgentCheckpoint).where(AgentCheckpoint.tenant_id == tenant_id)
    if session_id:
        stmt = stmt.where(AgentCheckpoint.session_id == session_id)
    stmt = stmt.order_by(AgentCheckpoint.created_at.desc())
    items = list(db.scalars(stmt).all())
    return [_to_response(db, item) for item in items]


def resume_checkpoint(
    db: Session,
    *,
    ctx: ExecutionContext,
    checkpoint_id: str,
) -> CheckpointResponse:
    ckpt = get_checkpoint_for_tenant(db, tenant_id=ctx.tenant_id, checkpoint_id=checkpoint_id)
    if ckpt.status == "RESUMED":
        return _to_response(db, ckpt)

    approval_status = _resolve_approval_status(db, ctx.tenant_id, ckpt.waiting_approval_id)
    if ckpt.waiting_approval_id:
        if approval_status == "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "CHECKPOINT_NOT_READY",
                    "message": f"Approval '{ckpt.waiting_approval_id}' is still PENDING",
                },
            )
        if approval_status != "APPROVED":
            ckpt.status = "FAILED"
            db.commit()
            db.refresh(ckpt)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "CHECKPOINT_APPROVAL_FAILED",
                    "message": f"Approval '{ckpt.waiting_approval_id}' ended in status '{approval_status}'",
                },
            )

    ckpt.status = "RESUMED"
    db.commit()
    db.refresh(ckpt)
    return _to_response(db, ckpt)
