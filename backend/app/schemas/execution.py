from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class ExecutionStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    PENDING = "pending"
    UNKNOWN = "unknown"


class RequestContextMetadata(BaseModel):
    session_id: str | None = None
    checkpoint_id: str | None = None
    app_id: str | None = None
    trace_id: str | None = None


class ToolExecuteRequest(BaseModel):
    phase: Literal["auto", "prepare", "commit"] = "auto"
    tool_name: str = Field(..., min_length=1, description="Canonical name (order.get_detail) or OpenAI name (order__get_detail)")
    tool_version: str | None = Field(default=None, description="Optional explicit semver; defaults to latest ACTIVE")
    arguments: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None
    operation_id: str | None = None
    confirm_token: str | None = None
    approval_id: str | None = None
    context: RequestContextMetadata = Field(default_factory=RequestContextMetadata)


class ToolExecutionResult(BaseModel):
    operation_id: str
    status: ExecutionStatus
    business_id: str | None = None
    compensation_handle: str | None = None
    is_compensatable: bool = False
    retryable: bool = False
    handoff_required: bool = False
    policy_decision: str
    data: Any | None = None
    observation_summary: str
    error_code: str | None = None
    error_message: str | None = None
    confirm_token: str | None = None
    approval_id: str | None = None
    impact_summary: str | None = None
    token_expires_at: datetime | None = None
    latency_ms: int = 0
    trace_id: str
