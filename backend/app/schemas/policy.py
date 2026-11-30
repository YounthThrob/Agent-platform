from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.policy import PolicyEffect
from app.models.tool import RiskLevel


class PolicyCreateRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=64)
    role: str = Field(..., min_length=1, max_length=64)
    tool_pattern: str = Field(..., min_length=1, max_length=128, description="Exact tool name or wildcard like 'order.*'")
    effect: PolicyEffect
    max_risk_level: RiskLevel | None = Field(
        default=None,
        description="Optional upper bound risk level (L0-L3) for ALLOW rules",
    )
    description: str = Field(default="")
    enabled: bool = Field(default=True)


class PolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str
    role: str
    tool_pattern: str
    effect: PolicyEffect
    max_risk_level: RiskLevel | None
    description: str
    enabled: bool
    created_at: datetime
