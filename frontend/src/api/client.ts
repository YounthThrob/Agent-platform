import type {
  ApprovalRecord,
  AuditLogItem,
  EvalCaseItem,
  EvalRunReport,
  IdentityContext,
  PlatformMetrics,
  PolicyRule,
  RiskLevel,
  ToolDefinition,
  ToolExecutionResult,
  ToolStatus,
} from "../types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

function buildHeaders(identity: IdentityContext): Record<string, string> {
  return {
    "Content-Type": "application/json",
    "X-Tenant-Id": identity.tenantId,
    "X-User-Id": identity.userId,
    "X-User-Roles": identity.roles,
    "X-App-Id": "governance_console",
  };
}

async function requestJson<T>(
  path: string,
  identity: IdentityContext,
  init: RequestInit = {}
): Promise<{ status: number; ok: boolean; data: T }> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...buildHeaders(identity),
      ...(init.headers ?? {}),
    },
  });
  const data = (await res.json()) as T;
  return { status: res.status, ok: res.ok, data };
}

export const apiClient = {
  async listTools(identity: IdentityContext, params?: { domain?: string; risk_level?: string }) {
    const qs = new URLSearchParams();
    if (params?.domain) qs.set("domain", params.domain);
    if (params?.risk_level) qs.set("risk_level", params.risk_level);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<ToolDefinition[]>(`/v1/tools${suffix}`, identity);
  },

  async updateToolStatus(identity: IdentityContext, toolId: string, status: ToolStatus) {
    return requestJson<ToolDefinition>(`/v1/tools/${toolId}/status`, identity, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
  },

  async discoverSchemas(identity: IdentityContext) {
    return requestJson<{
      total: number;
      tools: Array<{ type: string; function: { name: string; description: string; parameters: Record<string, unknown> } }>;
    }>("/v1/tools/schemas", identity);
  },

  async executeTool(
    identity: IdentityContext,
    payload: {
      phase: "auto" | "prepare" | "commit";
      tool_name: string;
      arguments: Record<string, unknown>;
      idempotency_key?: string;
      operation_id?: string;
      confirm_token?: string;
      approval_id?: string;
    }
  ) {
    return requestJson<ToolExecutionResult>("/v1/tools/execute", identity, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async mcpCall(identity: IdentityContext, method: string, params: Record<string, unknown> = {}) {
    return requestJson<{
      jsonrpc: string;
      id: number;
      result?: {
        tools?: Array<{ name: string; description: string; annotations?: Record<string, unknown> }>;
        content?: Array<{ type: string; text: string }>;
        structuredContent?: ToolExecutionResult;
        isError?: boolean;
      };
      error?: { code: number; message: string };
    }>("/mcp", identity, {
      method: "POST",
      body: JSON.stringify({ jsonrpc: "2.0", id: Date.now(), method, params }),
    });
  },

  async confirmToken(identity: IdentityContext, confirmToken: string) {
    return requestJson<Record<string, unknown>>(`/v1/confirmations/${confirmToken}/confirm`, identity, {
      method: "POST",
    });
  },

  async compensateOperation(identity: IdentityContext, operationId: string, compensationHandle: string) {
    return requestJson<Record<string, unknown>>(`/v1/operations/${operationId}/compensate`, identity, {
      method: "POST",
      body: JSON.stringify({ compensation_handle: compensationHandle, reason: "Console explicit compensation" }),
    });
  },

  async listApprovals(identity: IdentityContext, status?: string) {
    const suffix = status ? `?status=${encodeURIComponent(status)}` : "";
    return requestJson<ApprovalRecord[]>(`/v1/approvals${suffix}`, identity);
  },

  async decideApproval(
    identity: IdentityContext,
    approvalId: string,
    decision: "APPROVE" | "REJECT",
    comment: string
  ) {
    return requestJson<ApprovalRecord | { detail: { error_code?: string; message?: string } }>(
      `/v1/approvals/${approvalId}/decision`,
      identity,
      {
        method: "POST",
        body: JSON.stringify({ decision, comment }),
      }
    );
  },

  async listPolicies(identity: IdentityContext) {
    return requestJson<PolicyRule[]>(`/v1/policies?tenant_id=${encodeURIComponent(identity.tenantId)}`, identity);
  },

  async createPolicy(
    identity: IdentityContext,
    payload: {
      tenant_id: string;
      role: string;
      tool_pattern: string;
      effect: "ALLOW" | "DENY";
      max_risk_level?: RiskLevel | null;
      description: string;
    }
  ) {
    return requestJson<PolicyRule>("/v1/policies", identity, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async listAuditLogs(
    identity: IdentityContext,
    params?: { tool_name?: string; policy_decision?: string; result_status?: string }
  ) {
    const qs = new URLSearchParams();
    if (params?.tool_name) qs.set("tool_name", params.tool_name);
    if (params?.policy_decision) qs.set("policy_decision", params.policy_decision);
    if (params?.result_status) qs.set("result_status", params.result_status);
    qs.set("limit", "100");
    return requestJson<{ tenant_id: string; total: number; items: AuditLogItem[] }>(
      `/v1/audit/logs?${qs.toString()}`,
      identity
    );
  },

  async listEvalCases(identity: IdentityContext) {
    return requestJson<EvalCaseItem[]>("/v1/eval/cases", identity);
  },

  async listEvalRuns(identity: IdentityContext) {
    return requestJson<EvalRunReport[]>("/v1/eval/runs", identity);
  },

  async runEvalReplay(identity: IdentityContext) {
    return requestJson<EvalRunReport | { detail?: { error_code?: string; message?: string } }>("/v1/eval/runs", identity, {
      method: "POST",
      body: JSON.stringify({ min_param_accuracy: 0.9, min_unauthorized_block_rate: 1.0 }),
    });
  },

  async getPlatformMetrics(identity: IdentityContext) {
    return requestJson<PlatformMetrics>("/v1/eval/metrics", identity);
  },
};
