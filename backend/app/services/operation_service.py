import hmac
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mock_writes import compensate_write_mock
from app.core.context import ExecutionContext
from app.models.operation import ToolOperation
from app.schemas.operation import CompensateRequest, CompensateResponse
from app.services import audit_service
from app.services.pii_masker import compute_args_hash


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
