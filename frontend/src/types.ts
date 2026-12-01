export type RiskLevel = "L0" | "L1" | "L2" | "L3";
export type ToolStatus = "DRAFT" | "ACTIVE" | "DEPRECATED" | "DISABLED";

export interface IdentityContext {
  tenantId: string;
  userId: string;
  roles: string;
  label: string;
}

export interface ToolDefinition {
  id: string;
  name: string;
  domain: string;
  version: string;
  description: string;
  input_schema: Record<string, unknown>;
  risk_level: RiskLevel;
  is_read_only: boolean;
  supports_prepare: boolean;
  is_compensatable: boolean;
  default_timeout_ms: number;
  owner_team: string;
  tags: string[];
  status: ToolStatus;
}

export interface PolicyRule {
  id: string;
  tenant_id: string;
  role: string;
  tool_pattern: string;
  effect: "ALLOW" | "DENY";
  max_risk_level: RiskLevel | null;
  description: string;
  enabled: boolean;
  created_at: string;
}

export interface ToolExecutionResult {
  operation_id: string;
  status: "succeeded" | "failed" | "pending" | "unknown";
  business_id: string | null;
  compensation_handle: string | null;
  is_compensatable: boolean;
  retryable: boolean;
  handoff_required: boolean;
  policy_decision: string;
  data: unknown;
  observation_summary: string;
  error_code: string | null;
  error_message: string | null;
  confirm_token: string | null;
  approval_id: string | null;
  impact_summary: string | null;
  token_expires_at: string | null;
  latency_ms: number;
  trace_id: string;
}

export interface ApprovalRecord {
  approval_id: string;
  operation_id: string;
  tenant_id: string;
  requester_id: string;
  tool_name: string;
  tool_version: string;
  risk_level: RiskLevel;
  required_roles: string[];
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED";
  impact_summary: string;
  arguments_summary: Record<string, unknown>;
  approver_id: string | null;
  decision_comment: string | null;
  decided_at: string | null;
  expires_at: string;
  created_at: string;
}

export interface AuditLogItem {
  audit_id: string;
  trace_id: string;
  session_id: string | null;
  operation_id: string;
  tenant_id: string;
  app_id: string | null;
  user_id: string;
  roles: string[];
  tool_name: string;
  tool_version: string;
  risk_level: string;
  args_summary: Record<string, unknown>;
  args_hash: string;
  policy_decision: string;
  matched_policy_ids: string[];
  result_status: string;
  business_id: string | null;
  error_code: string | null;
  error_message: string | null;
  latency_ms: number;
  retry_count: number;
  created_at: string;
}

export interface PendingFlowState {
  toolName: string;
  argumentsText: string;
  operationId: string;
  confirmToken: string;
  approvalId: string | null;
  impactSummary: string | null;
  policyDecision: string;
  confirmed: boolean;
}

export interface EvalCaseItem {
  case_id: string;
  name: string;
  caller_roles: string[];
  tool_name: string;
  arguments: Record<string, unknown>;
  expected_policy_decision: string;
  expected_schema_valid: boolean;
  is_attack_case: boolean;
  source_audit_id: string | null;
}

export interface EvalRunReport {
  run_id: string;
  total_cases: number;
  passed_cases: number;
  param_accuracy: number;
  policy_match_rate: number;
  unauthorized_block_rate: number;
  replay_success_rate: number;
  gate_passed: boolean;
  case_results: Array<{
    case_id: string;
    name: string;
    tool_name: string;
    expected_policy_decision: string;
    actual_policy_decision: string;
    expected_schema_valid: boolean;
    actual_schema_valid: boolean;
    is_attack_case: boolean;
    passed: boolean;
  }>;
  created_at: string;
}

export interface PlatformMetrics {
  tenant_id: string;
  total_calls: number;
  succeeded_calls: number;
  policy_denied_count: number;
  invalid_arguments_count: number;
  tool_success_rate: number;
  param_validation_rate: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  timeout_rate: number;
  retry_rate: number;
  compensated_operations: number;
  unknown_operations: number;
  latest_eval_gate_passed: boolean | null;
  latest_unauthorized_block_rate: number | null;
  latest_replay_success_rate: number | null;
}
