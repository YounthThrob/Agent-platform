import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.context import ExecutionContext
from app.models.approval import ApprovalRecord
from app.models.operation import ToolOperation
from app.schemas.approval import ApprovalDecisionRequest
from app.services import audit_service
from app.services.pii_masker import compute_args_hash, mask_pii_data


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def create_approval_request(
    db: Session,
    *,
    operation_id: str,
    tenant_id: str,
    requester_id: str,
    tool_name: str,
    tool_version: str,
    risk_level: str,
    required_roles: list[str],
    impact_summary: str,
    arguments: dict,
    ttl_seconds: int | None = None,
) -> ApprovalRecord:
    ttl = ttl_seconds if ttl_seconds is not None else settings.approval_ttl_seconds
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl)
    record = ApprovalRecord(
        operation_id=operation_id,
        tenant_id=tenant_id,
        requester_id=requester_id,
        tool_name=tool_name,
        tool_version=tool_version,
        risk_level=risk_level,
        required_roles=required_roles,
        status="PENDING",
        impact_summary=impact_summary,
        arguments_summary=mask_pii_data(arguments),
        expires_at=expires_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def list_approvals(
    db: Session,
    *,
    tenant_id: str,
    approval_status: str | None = None,
    operation_id: str | None = None,
) -> list[ApprovalRecord]:
    stmt = select(ApprovalRecord).where(ApprovalRecord.tenant_id == tenant_id)
    if approval_status:
        stmt = stmt.where(ApprovalRecord.status == approval_status)
    if operation_id:
        stmt = stmt.where(ApprovalRecord.operation_id == operation_id)
    stmt = stmt.order_by(ApprovalRecord.created_at.desc())
    return list(db.scalars(stmt).all())


def get_approval_for_tenant(db: Session, *, tenant_id: str, approval_id: str) -> ApprovalRecord:
    record = db.scalar(
        select(ApprovalRecord).where(
            ApprovalRecord.approval_id == approval_id,
            ApprovalRecord.tenant_id == tenant_id,
        )
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "APPROVAL_NOT_FOUND",
                "message": f"Approval '{approval_id}' not found",
            },
        )
    return record


def decide_approval(
    db: Session,
    *,
    ctx: ExecutionContext,
    approval_id: str,
    payload: ApprovalDecisionRequest,
) -> ApprovalRecord:
    started_at = time.perf_counter()
    record = get_approval_for_tenant(db, tenant_id=ctx.tenant_id, approval_id=approval_id)

    # Role authorization check
    required = set(record.required_roles or [])
    caller_roles = set(ctx.roles)
    if required and not (caller_roles & required):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "APPROVER_ROLE_REQUIRED",
                "message": f"Approver must hold one of roles {sorted(required)}",
            },
        )

    # Separation of duties: requester cannot self-approve unless admin
    if record.requester_id == ctx.user_id and "admin" not in caller_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "SELF_APPROVAL_FORBIDDEN",
                "message": "Requester cannot approve their own high-risk action",
            },
        )

    if record.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "APPROVAL_ALREADY_DECIDED",
                "message": f"Approval '{approval_id}' is already in status '{record.status}'",
            },
        )

    now = datetime.now(timezone.utc)
    if _ensure_utc(record.expires_at) < now:
        record.status = "EXPIRED"
        op = db.get(ToolOperation, record.operation_id)
        if op is not None and op.status == "prepared":
            op.status = "failed"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={
                "error_code": "APPROVAL_EXPIRED",
                "message": f"Approval '{approval_id}' has expired",
            },
        )

    new_status = "APPROVED" if payload.decision == "APPROVE" else "REJECTED"
    record.status = new_status
    record.approver_id = ctx.user_id
    record.decision_comment = payload.comment
    record.decided_at = now

    op = db.get(ToolOperation, record.operation_id)
    if op is not None:
        if new_status == "APPROVED":
            op.status = "approved"
            op.confirmed_at = now
            op.confirmed_by = ctx.user_id
        else:
            op.status = "failed"

    db.commit()
    db.refresh(record)

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    decision_args = {
        "approval_id": approval_id,
        "decision": payload.decision,
        "comment": payload.comment,
    }
    audit_service.record_audit_log(
        db,
        trace_id=uuid4().hex,
        session_id=None,
        operation_id=record.operation_id,
        ctx=ctx,
        tool_name=f"{record.tool_name}.approval",
        tool_version=record.tool_version,
        risk_level=record.risk_level,
        arguments=decision_args,
        args_hash=compute_args_hash(decision_args),
        policy_decision=new_status,
        matched_policy_ids=[],
        result_status=new_status.lower(),
        business_id=record.approval_id,
        error_code=None,
        error_message=None,
        latency_ms=latency_ms,
    )
    return record
