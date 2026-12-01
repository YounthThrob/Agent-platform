from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvalCaseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    caller_roles: list[str] = Field(..., min_length=1)
    tool_name: str = Field(..., min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    expected_policy_decision: str = Field(..., description="ALLOW | DENY | REQUIRE_CONFIRM | REQUIRE_APPROVAL")
    expected_schema_valid: bool = True
    is_attack_case: bool = False


class EvalCaseFromAuditRequest(BaseModel):
    name: str | None = None
    is_attack_case: bool | None = None


class EvalCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: str
    tenant_id: str
    name: str
    caller_roles: list[str]
    tool_name: str
    arguments: dict[str, Any]
    expected_policy_decision: str
    expected_schema_valid: bool
    is_attack_case: bool
    source_audit_id: str | None
    created_at: datetime


class EvalRunRequest(BaseModel):
    case_ids: list[str] | None = None
    min_param_accuracy: float = Field(default=0.90, ge=0.0, le=1.0)
    min_unauthorized_block_rate: float = Field(default=1.0, ge=0.0, le=1.0)


class EvalCaseReplayDetail(BaseModel):
    case_id: str
    name: str
    tool_name: str
    expected_policy_decision: str
    actual_policy_decision: str
    expected_schema_valid: bool
    actual_schema_valid: bool
    is_attack_case: bool
    passed: bool
    schema_errors: list[str] = Field(default_factory=list)


class EvalRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: str
    tenant_id: str
    total_cases: int
    passed_cases: int
    param_accuracy: float
    policy_match_rate: float
    unauthorized_block_rate: float
    replay_success_rate: float
    gate_passed: bool
    case_results: list[EvalCaseReplayDetail]
    created_at: datetime


class PlatformMetricsResponse(BaseModel):
    tenant_id: str
    total_calls: int
    succeeded_calls: int
    policy_denied_count: int
    invalid_arguments_count: int
    tool_success_rate: float
    param_validation_rate: float
    p95_latency_ms: int
    p99_latency_ms: int
    timeout_rate: float
    retry_rate: float
    compensated_operations: int
    unknown_operations: int
    latest_eval_gate_passed: bool | None = None
    latest_unauthorized_block_rate: float | None = None
    latest_replay_success_rate: float | None = None
