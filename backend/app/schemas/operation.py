from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class OperationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    operation_id: str
    tenant_id: str
    user_id: str
    idempotency_key: str | None
    tool_name: str
    tool_version: str
    risk_level: str
    args_hash: str
    status: str
    business_id: str | None
    is_compensatable: bool
    compensation_handle: str | None
    result_payload: dict[str, Any] | None
    compensated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CompensateRequest(BaseModel):
    compensation_handle: str = Field(..., min_length=1)
    reason: str = Field(default="Explicit compensation requested by caller")


class CompensateResponse(BaseModel):
    operation_id: str
    tool_name: str
    business_id: str | None
    status: str
    compensation_summary: str
    data: dict[str, Any] | None = None
    compensated_at: datetime


class ReconcileResponse(BaseModel):
    operation_id: str
    tool_name: str
    status: str
    reconciled: bool
    handoff_required: bool
    business_id: str | None = None
    compensation_handle: str | None = None
    summary: str
