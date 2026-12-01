from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    audit_id: str
    trace_id: str
    session_id: str | None
    operation_id: str
    tenant_id: str
    app_id: str | None
    user_id: str
    roles: list[str]
    tool_name: str
    tool_version: str
    risk_level: str
    args_summary: dict[str, Any]
    args_hash: str
    policy_decision: str
    matched_policy_ids: list[str]
    result_status: str
    business_id: str | None
    error_code: str | None
    error_message: str | None
    latency_ms: int
    retry_count: int = 0
    created_at: datetime


class AuditLogListResponse(BaseModel):
    tenant_id: str
    total: int
    limit: int
    offset: int
    items: list[AuditLogResponse]
