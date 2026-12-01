from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    comment: str = Field(default="")


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    approval_id: str
    operation_id: str
    tenant_id: str
    requester_id: str
    tool_name: str
    tool_version: str
    risk_level: str
    required_roles: list[str]
    status: str
    impact_summary: str
    arguments_summary: dict[str, Any]
    approver_id: str | None
    decision_comment: str | None
    decided_at: datetime | None
    expires_at: datetime
    created_at: datetime
