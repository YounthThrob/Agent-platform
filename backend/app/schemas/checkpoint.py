from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CheckpointCreateRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    state_snapshot: dict[str, Any] = Field(default_factory=dict)
    waiting_operation_id: str | None = None
    waiting_approval_id: str | None = None


class CheckpointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    checkpoint_id: str
    session_id: str
    tenant_id: str
    user_id: str
    state_snapshot: dict[str, Any]
    waiting_operation_id: str | None
    waiting_approval_id: str | None
    status: str
    approval_status: str | None = None
    ready_to_resume: bool = False
    created_at: datetime
    updated_at: datetime
