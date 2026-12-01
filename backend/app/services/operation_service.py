import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mock_high_risk_writes import compensate_high_risk_write_mock
from app.adapters.mock_writes import compensate_write_mock
from app.core.config import settings
from app.core.context import ExecutionContext
from app.models.operation import ToolOperation
from app.schemas.confirmation import ConfirmationResponse
from app.schemas.operation import CompensateRequest, CompensateResponse, ReconcileResponse
from app.services import audit_service
from app.services.pii_masker import compute_args_hash
from app.services.resilience import resilience_manager


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_confirm_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_confirm_token() -> tuple[str, str]:
    raw_token = f"ctok_{secrets.token_hex(16)}"
    return raw_token, hash_confirm_token(raw_token)


def find_by_idempotency_key(
    db: Session,
    *,
    tenant_id: str,
    idempotency_key: str,
) -> ToolOperation | None:
    return db.scalar(
        select(ToolOperation).where(
            ToolOperation.tenant_id == tenant_id,
            ToolOperation.idempotency_key == idempotency_key,
        )
    )


def create_operation_record(
    db: Session,
    *,
    operation_id: str,
    tenant_id: str,
    user_id: str,
    idempotency_key: str | None,
    tool_name: str,
    tool_version: str,
    risk_level: str,
    args_hash: str,
    op_status: str,
    business_id: str | None,
    is_compensatable: bool,
    compensation_handle: str | None,
    compensation_payload: dict | None,
    result_payload: dict | None,
) -> ToolOperation:
    record = ToolOperation(
        operation_id=operation_id,
        tenant_id=tenant_id,
        user_id=user_id,
        idempotency_key=idempotency_key,
        tool_name=tool_name,
        tool_version=tool_version,
        risk_level=risk_level,
        args_hash=args_hash,
        status=op_status,
        business_id=business_id,
        is_compensatable=is_compensatable,
        compensation_handle=compensation_handle,
        compensation_payload=compensation_payload,
        result_payload=result_payload,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def create_prepared_operation(
    db: Session,
    *,
    operation_id: str,
    tenant_id: str,
    user_id: str,
    tool_name: str,
    tool_version: str,
    risk_level: str,
    args_hash: str,
    is_compensatable: bool,
    impact_summary: str,
    requires_approval: bool = False,
    approval_id: str | None = None,
    ttl_seconds: int | None = None,
) -> tuple[ToolOperation, str]:
    raw_token, token_hash = generate_confirm_token()
    ttl = ttl_seconds if ttl_seconds is not None else settings.confirm_token_ttl_seconds
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl)

    record = ToolOperation(
        operation_id=operation_id,
        tenant_id=tenant_id,
        user_id=user_id,
        idempotency_key=None,
        tool_name=tool_name,
        tool_version=tool_version,
        risk_level=risk_level,
        args_hash=args_hash,
        status="prepared",
        business_id=None,
        is_compensatable=is_compensatable,
        confirm_token_hash=token_hash,
        requires_approval=requires_approval,
        approval_id=approval_id,
        impact_summary=impact_summary,
        token_expires_at=expires_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record, raw_token


def confirm_by_token(
    db: Session,
    *,
    ctx: ExecutionContext,
    confirm_token: str,
) -> ConfirmationResponse:
    started_at = time.perf_counter()
    token_hash = hash_confirm_token(confirm_token)
    op = db.scalar(select(ToolOperation).where(ToolOperation.confirm_token_hash == token_hash))
    if op is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "INVALID_CONFIRM_TOKEN",
                "message": "Confirmation token is invalid or does not exist",
            },
        )

    if op.tenant_id != ctx.tenant_id or op.user_id != ctx.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "CONFIRMATION_FORBIDDEN",
                "message": "Only the initiating user in the same tenant can confirm this operation",
            },
        )

    now = datetime.now(timezone.utc)
    if op.token_consumed_at is not None or op.status in ("confirmed", "succeeded", "compensated"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "CONFIRM_TOKEN_ALREADY_USED",
                "message": f"Confirmation token has already been used (status: '{op.status}')",
            },
        )

    if op.token_expires_at is not None and _ensure_utc(op.token_expires_at) < now:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={
                "error_code": "CONFIRM_TOKEN_EXPIRED",
                "message": "Confirmation token has expired; please re-run prepare",
            },
        )

    op.status = "confirmed"
    op.confirmed_at = now
    op.confirmed_by = ctx.user_id
    db.commit()
    db.refresh(op)

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    confirm_args = {"operation_id": op.operation_id, "action": "user_confirm"}
    audit_service.record_audit_log(
        db,
        trace_id=uuid4().hex,
        session_id=None,
        operation_id=op.operation_id,
        ctx=ctx,
        tool_name=f"{op.tool_name}.confirm",
        tool_version=op.tool_version,
        risk_level=op.risk_level,
        arguments=confirm_args,
        args_hash=compute_args_hash(confirm_args),
        policy_decision="CONFIRMED",
        matched_policy_ids=[],
        result_status="confirmed",
        business_id=None,
        error_code=None,
        error_message=None,
        latency_ms=latency_ms,
    )

    return ConfirmationResponse(
        operation_id=op.operation_id,
        tool_name=op.tool_name,
        status=op.status,
        impact_summary=op.impact_summary,
        confirmed_by=ctx.user_id,
        confirmed_at=now,
    )


def finalize_committed_operation(
    db: Session,
    *,
    op: ToolOperation,
    idempotency_key: str,
    op_status: str,
    business_id: str | None,
    compensation_handle: str | None,
    compensation_payload: dict | None,
    result_payload: dict,
) -> ToolOperation:
    op.idempotency_key = idempotency_key
    op.status = op_status
    op.business_id = business_id
    op.compensation_handle = compensation_handle
    op.compensation_payload = compensation_payload
    op.result_payload = result_payload
    op.token_consumed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(op)
    return op


def get_operation_for_tenant(db: Session, *, tenant_id: str, operation_id: str) -> ToolOperation:
    op = db.scalar(
        select(ToolOperation).where(
            ToolOperation.operation_id == operation_id,
            ToolOperation.tenant_id == tenant_id,
        )
    )
    if op is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "OPERATION_NOT_FOUND",
                "message": f"Operation '{operation_id}' not found",
            },
        )
    return op


def compensate_operation(
    db: Session,
    *,
    ctx: ExecutionContext,
    operation_id: str,
    payload: CompensateRequest,
) -> CompensateResponse:
    started_at = time.perf_counter()
    op = get_operation_for_tenant(db, tenant_id=ctx.tenant_id, operation_id=operation_id)

    if op.status == "compensated":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "ALREADY_COMPENSATED",
                "message": f"Operation '{operation_id}' has already been compensated",
            },
        )

    if op.status != "succeeded":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "OPERATION_NOT_COMPENSATABLE_STATE",
                "message": f"Only succeeded operations can be compensated (current status: '{op.status}')",
            },
        )

    if not op.is_compensatable or not op.compensation_handle:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "COMPENSATION_NOT_SUPPORTED",
                "message": f"Operation '{operation_id}' ({op.tool_name}) does not support compensation",
            },
        )

    if not hmac.compare_digest(payload.compensation_handle, op.compensation_handle):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "INVALID_COMPENSATION_HANDLE",
                "message": "Provided compensation_handle does not match operation record",
            },
        )

    high_risk_comp = compensate_high_risk_write_mock(op.tool_name, op.compensation_payload)
    if high_risk_comp is not None:
        comp_data, comp_summary = high_risk_comp
    else:
        comp_data, comp_summary = compensate_write_mock(op.tool_name, op.compensation_payload)

    now = datetime.now(timezone.utc)
    op.status = "compensated"
    op.compensated_at = now
    db.commit()
    db.refresh(op)

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    comp_args = {"operation_id": operation_id, "reason": payload.reason}
    audit_service.record_audit_log(
        db,
        trace_id=uuid4().hex,
        session_id=None,
        operation_id=op.operation_id,
        ctx=ctx,
        tool_name=f"{op.tool_name}.compensate",
        tool_version=op.tool_version,
        risk_level=op.risk_level,
        arguments=comp_args,
        args_hash=compute_args_hash(comp_args),
        policy_decision="ALLOW",
        matched_policy_ids=[],
        result_status="compensated",
        business_id=op.business_id,
        error_code=None,
        error_message=None,
        latency_ms=latency_ms,
    )

    return CompensateResponse(
        operation_id=op.operation_id,
        tool_name=op.tool_name,
        business_id=op.business_id,
        status=op.status,
        compensation_summary=comp_summary,
        data=comp_data,
        compensated_at=now,
    )


def reconcile_unknown_operation(
    db: Session,
    *,
    ctx: ExecutionContext,
    operation_id: str,
) -> ReconcileResponse:
    started_at = time.perf_counter()
    op = get_operation_for_tenant(db, tenant_id=ctx.tenant_id, operation_id=operation_id)

    if op.status != "unknown":
        return ReconcileResponse(
            operation_id=op.operation_id,
            tool_name=op.tool_name,
            status=op.status,
            reconciled=True,
            handoff_required=False,
            business_id=op.business_id,
            compensation_handle=op.compensation_handle,
            summary=f"操作 {op.operation_id} 当前已处于确定状态 '{op.status}'，无需对账。",
        )

    # Irreversible external tools without downstream status query cannot be auto-reconciled
    if not op.is_compensatable or not op.idempotency_key:
        return ReconcileResponse(
            operation_id=op.operation_id,
            tool_name=op.tool_name,
            status="unknown",
            reconciled=False,
            handoff_required=True,
            business_id=op.business_id,
            compensation_handle=None,
            summary=f"不可逆工具 {op.tool_name} 无自动查单对账能力，保持 unknown 状态，请转人工核对。",
        )

    downstream = resilience_manager.lookup_downstream_status(
        tenant_id=op.tenant_id,
        idempotency_key=op.idempotency_key,
    )
    if downstream is not None:
        comp_handle = f"comp_{uuid4().hex}" if op.is_compensatable else None
        op.status = "succeeded"
        op.business_id = downstream.get("business_id")
        op.compensation_handle = comp_handle
        op.compensation_payload = downstream.get("compensation_payload")
        if isinstance(op.result_payload, dict):
            updated_payload = dict(op.result_payload)
            updated_payload.update(
                {
                    "status": "succeeded",
                    "business_id": op.business_id,
                    "compensation_handle": comp_handle,
                    "data": downstream.get("data"),
                    "error_code": None,
                    "error_message": None,
                    "handoff_required": False,
                    "observation_summary": f"经对账查单确认下游已执行成功，业务单号 {op.business_id}。",
                }
            )
            op.result_payload = updated_payload
        db.commit()
        db.refresh(op)
        summary = f"对账查单确认下游已执行成功，操作 {op.operation_id} 已收敛为 succeeded（business_id={op.business_id}）。"
    else:
        op.status = "failed"
        if isinstance(op.result_payload, dict):
            updated_payload = dict(op.result_payload)
            updated_payload.update(
                {
                    "status": "failed",
                    "error_code": "RECONCILED_NOT_EXECUTED",
                    "error_message": "Downstream status lookup confirmed operation was not executed",
                    "handoff_required": False,
                    "observation_summary": "经对账查单确认下游未执行该写操作，已安全收敛为 failed。",
                }
            )
            op.result_payload = updated_payload
        db.commit()
        db.refresh(op)
        summary = f"对账查单确认下游未执行，操作 {op.operation_id} 已安全收敛为 failed。"

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    reconcile_args = {"operation_id": op.operation_id, "idempotency_key": op.idempotency_key}
    audit_service.record_audit_log(
        db,
        trace_id=uuid4().hex,
        session_id=None,
        operation_id=op.operation_id,
        ctx=ctx,
        tool_name=f"{op.tool_name}.reconcile",
        tool_version=op.tool_version,
        risk_level=op.risk_level,
        arguments=reconcile_args,
        args_hash=compute_args_hash(reconcile_args),
        policy_decision="ALLOW",
        matched_policy_ids=[],
        result_status=op.status,
        business_id=op.business_id,
        error_code=None if op.status == "succeeded" else "RECONCILED_NOT_EXECUTED",
        error_message=None,
        latency_ms=latency_ms,
    )

    return ReconcileResponse(
        operation_id=op.operation_id,
        tool_name=op.tool_name,
        status=op.status,
        reconciled=True,
        handoff_required=False,
        business_id=op.business_id,
        compensation_handle=op.compensation_handle,
        summary=summary,
    )
