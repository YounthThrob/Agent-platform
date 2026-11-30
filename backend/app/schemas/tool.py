import re
from datetime import datetime
from typing import Any

from jsonschema import Draft7Validator, SchemaError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.tool import RiskLevel, ToolProtocol, ToolStatus

TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
SEMVER_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")


def parse_semver(version: str) -> tuple[int, int, int]:
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


class ToolCreateRequest(BaseModel):
    name: str = Field(..., description="Canonical tool name in <domain>.<action> format")
    domain: str = Field(..., min_length=1, max_length=64)
    version: str = Field(default="1.0.0", description="Semantic version X.Y.Z")
    description: str = Field(..., min_length=1)
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None
    protocol: ToolProtocol = ToolProtocol.HTTP_REST
    endpoint_config: dict[str, Any] = Field(default_factory=dict)
    risk_level: RiskLevel
    is_read_only: bool = True
    supports_prepare: bool = False
    is_compensatable: bool = False
    default_timeout_ms: int = Field(default=5000, ge=100, le=120000)
    owner_team: str = Field(default="platform", min_length=1, max_length=64)
    tags: list[str] = Field(default_factory=list)
    status: ToolStatus = ToolStatus.ACTIVE

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not TOOL_NAME_PATTERN.match(value):
            raise ValueError("Tool name must match '<domain>.<action>' using lowercase letters, digits, or underscores")
        return value

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        if not SEMVER_PATTERN.match(value):
            raise ValueError("Version must follow semantic versioning 'X.Y.Z'")
        return value

    @field_validator("input_schema")
    @classmethod
    def validate_input_schema(cls, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("type") != "object":
            raise ValueError("input_schema must be a JSON Schema object with top-level 'type': 'object'")
        try:
            Draft7Validator.check_schema(value)
        except SchemaError as exc:
            raise ValueError(f"Invalid JSON Schema in input_schema: {exc.message}") from exc
        return value

    @model_validator(mode="after")
    def validate_risk_consistency(self) -> "ToolCreateRequest":
        if self.is_read_only and self.risk_level in (RiskLevel.L2, RiskLevel.L3):
            raise ValueError("Read-only tools cannot have risk_level L2 or L3")
        if self.risk_level in (RiskLevel.L2, RiskLevel.L3) and not self.supports_prepare:
            raise ValueError("High-risk write tools (L2/L3) must set supports_prepare=true")
        return self


class ToolStatusUpdateRequest(BaseModel):
    status: ToolStatus


class ToolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    domain: str
    version: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    protocol: ToolProtocol
    endpoint_config: dict[str, Any]
    risk_level: RiskLevel
    is_read_only: bool
    supports_prepare: bool
    is_compensatable: bool
    default_timeout_ms: int
    owner_team: str
    tags: list[str]
    status: ToolStatus
    created_at: datetime
    updated_at: datetime


class OpenAIFunctionSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class OpenAIFunctionTool(BaseModel):
    type: str = "function"
    function: OpenAIFunctionSpec


class ToolDiscoveryResponse(BaseModel):
    tenant_id: str
    user_id: str
    roles: list[str]
    total: int
    tools: list[OpenAIFunctionTool]
