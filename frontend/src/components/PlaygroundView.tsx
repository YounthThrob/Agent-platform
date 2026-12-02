import { useEffect, useMemo, useState } from "react";
import type { NotifyFn } from "../App";
import { apiClient } from "../api/client";
import type { IdentityContext, PendingFlowState, ToolExecutionResult } from "../types";
import {
  IconArrowRight,
  IconCheck,
  IconCode,
  IconCopy,
  IconPlay,
  IconRefresh,
  IconRotateCcw,
  IconShield,
} from "./Icons";

interface Props {
  identity: IdentityContext;
  pendingFlow: PendingFlowState | null;
  setPendingFlow: (flow: PendingFlowState | null) => void;
  presetToolName: string | null;
  clearPresetToolName: () => void;
  onNavigateApprovals: () => void;
  onSwitchRole: (role: string) => void;
  notify: NotifyFn;
}

interface HistoryEntry {
  id: string;
  time: string;
  protocol: "fc" | "mcp";
  phase: string;
  toolName: string;
  httpStatus: number;
  resultStatus: string;
  latencyMs?: number;
  result: ToolExecutionResult | null;
  raw: unknown;
}

const DEFAULT_ARGS_BY_TOOL: Record<string, Record<string, unknown>> = {
  "kb.search_docs": { query: "VIP 退款政策", top_k: 3 },
  "order.get_detail": { order_id: "ORD-20261130-0088" },
  "crm.get_customer_profile": { customer_id: "CUST-VIP-1001" },
  "approval.get_instance": { instance_id: "OA-20261130-01" },
  "ticket.create_issue": {
    title: "VIP 订单物流延误",
    description: "订单 ORD-20261130-0088 已延误超过 48 小时",
    priority: "P1",
  },
  "crm.update_opportunity_stage": {
    opportunity_id: "OPP-2026-001",
    stage: "NEGOTIATION",
    note: "客户已确认技术方案",
  },
  "mail.draft_email": {
    to: "vip@example.com",
    subject: "关于您的订单跟进",
    body: "您好，我们正在优先处理您的订单诉求。",
  },
  "order.create_refund": {
    order_id: "ORD-20261130-0088",
    refund_amount: 1200,
    reason: "VIP 物流延误超 48 小时全额退款",
  },
  "mail.send_external_email": {
    to: "vip-customer@external.com",
    subject: "VIP 订单赔付正式通知",
    body: "尊敬的客户，您的退款申请已受理。",
  },
  "approval.submit_request": {
    approval_type: "COMPENSATION",
    summary: "VIP 客户专项赔付申请",
    amount: 500,
  },
  "ticket.escalate_p0": {
    ticket_id: "TK-DEMO",
    impact_scope: "核心订单支付链路",
  },
};

const QUICK_SCENARIOS = [
  {
    label: "L0 只读订单查询",
    cls: "l0",
    tool: "order.get_detail",
    args: DEFAULT_ARGS_BY_TOOL["order.get_detail"],
  },
  {
    label: "L1 幂等创建工单",
    cls: "l1",
    tool: "ticket.create_issue",
    args: DEFAULT_ARGS_BY_TOOL["ticket.create_issue"],
  },
  {
    label: "L2 大额退款审批流",
    cls: "l2",
    tool: "order.create_refund",
    args: DEFAULT_ARGS_BY_TOOL["order.create_refund"],
  },
  {
    label: "L3 外发邮件越权测试",
    cls: "l3",
    tool: "mail.send_external_email",
    args: DEFAULT_ARGS_BY_TOOL["mail.send_external_email"],
  },
];

export function PlaygroundView({
  identity,
  pendingFlow,
  setPendingFlow,
  presetToolName,
  clearPresetToolName,
  onNavigateApprovals,
  onSwitchRole,
  notify,
}: Props) {
  const [protocol, setProtocol] = useState<"fc" | "mcp">("fc");
  const [visibleTools, setVisibleTools] = useState<Array<{ name: string; description: string }>>([]);
  const [selectedTool, setSelectedTool] = useState<string>(
    () => pendingFlow?.toolName ?? "order.get_detail"
  );
  const [argsText, setArgsText] = useState<string>(
    () => pendingFlow?.argumentsText ?? JSON.stringify(DEFAULT_ARGS_BY_TOOL["order.get_detail"], null, 2)
  );
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => `idem_${Date.now()}`);
  const [running, setRunning] = useState(false);
  const [lastHttpStatus, setLastHttpStatus] = useState<number | null>(null);
  const [lastResult, setLastResult] = useState<ToolExecutionResult | null>(null);
  const [rawResponse, setRawResponse] = useState<unknown>(null);
  const [resultTab, setResultTab] = useState<"trace" | "raw">("trace");
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [error, setError] = useState<string | null>(null);

  const jsonValidation = useMemo(() => {
    try {
      JSON.parse(argsText);
      return { valid: true, message: "JSON 有效" };
    } catch (err) {
      return { valid: false, message: err instanceof Error ? err.message : "JSON 语法错误" };
    }
  }, [argsText]);

  const isUnauthorizedTool = useMemo(
    () => visibleTools.length > 0 && !visibleTools.some((t) => t.name === selectedTool),
    [visibleTools, selectedTool]
  );

  const loadAuthorizedTools = async () => {
    setError(null);
    try {
      if (protocol === "fc") {
        const res = await apiClient.discoverSchemas(identity);
        if (res.ok) {
          setVisibleTools(
            res.data.tools.map((t) => ({
              name: t.function.name,
              description: t.function.description,
            }))
          );
        }
      } else {
        const res = await apiClient.mcpCall(identity, "tools/list");
        if (res.ok && res.data.result?.tools) {
          setVisibleTools(
            res.data.result.tools.map((t) => ({ name: t.name, description: t.description }))
          );
        }
      }
    } catch (e) {
      setError(`无法连接后端服务，请确认 FastAPI 已在 8000 端口启动: ${String(e)}`);
    }
  };

  useEffect(() => {
    void loadAuthorizedTools();
  }, [identity, protocol]);

  useEffect(() => {
    if (presetToolName) {
      handleSelectTool(presetToolName);
      clearPresetToolName();
    }
  }, [presetToolName]);

  const handleSelectTool = (name: string, customArgs?: Record<string, unknown>) => {
    setSelectedTool(name);
    const preset = customArgs ?? DEFAULT_ARGS_BY_TOOL[name] ?? {};
    setArgsText(JSON.stringify(preset, null, 2));
    setIdempotencyKey(`idem_${name.replace(/\./g, "_")}_${Date.now()}`);
  };

  const resetSession = () => {
    setPendingFlow(null);
    setLastResult(null);
    setRawResponse(null);
    setLastHttpStatus(null);
    setError(null);
    setIdempotencyKey(`idem_${Date.now()}`);
    notify("info", "已重置工作台会话");
  };

  const formatJson = () => {
    try {
      const parsed = JSON.parse(argsText);
      setArgsText(JSON.stringify(parsed, null, 2));
      notify("success", "JSON 已格式化");
    } catch {
      notify("error", "无法格式化", "请先修正 JSON 语法错误");
    }
  };

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      notify("success", `已复制 ${label}`);
    } catch {
      notify("error", "复制失败");
    }
  };

  const recordHistory = (
    phase: string,
    toolName: string,
    httpStatus: number,
    result: ToolExecutionResult | null,
    raw: unknown
  ) => {
    const entry: HistoryEntry = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      time: new Date().toLocaleTimeString(),
      protocol,
      phase,
      toolName,
      httpStatus,
      resultStatus: result?.status ?? (httpStatus < 400 ? "ok" : "error"),
      latencyMs: result?.latency_ms,
      result,
      raw,
    };
    setHistory((prev) => [entry, ...prev].slice(0, 6));
  };

  const runInvoke = async (phase: "auto" | "prepare" | "commit") => {
    setError(null);
    let parsedArgs: Record<string, unknown>;
    try {
      parsedArgs = JSON.parse(argsText) as Record<string, unknown>;
    } catch {
      setError("参数 JSON 格式不合法，请检查语法。");
      return;
    }

    const activeTool = phase === "commit" && pendingFlow ? pendingFlow.toolName : selectedTool;
    setRunning(true);
    try {
      if (protocol === "fc") {
        const res = await apiClient.executeTool(identity, {
          phase,
          tool_name: activeTool,
          arguments: parsedArgs,
          idempotency_key: idempotencyKey || undefined,
          operation_id: phase === "commit" ? pendingFlow?.operationId : undefined,
          confirm_token: phase === "commit" ? pendingFlow?.confirmToken : undefined,
          approval_id: phase === "commit" ? pendingFlow?.approvalId ?? undefined : undefined,
        });
        setLastHttpStatus(res.status);
        setLastResult(res.data);
        setRawResponse(res.data);
        recordHistory(phase, activeTool, res.status, res.data, res.data);

        if (phase === "prepare" && res.data.status === "pending" && res.data.confirm_token) {
          setPendingFlow({
            toolName: activeTool,
            argumentsText: argsText,
            operationId: res.data.operation_id,
            confirmToken: res.data.confirm_token,
            approvalId: res.data.approval_id,
            impactSummary: res.data.impact_summary,
            policyDecision: res.data.policy_decision,
            confirmed: false,
          });
          notify("warning", "已生成预检挂起单", res.data.policy_decision);
        } else if (phase === "commit" && res.data.status === "succeeded") {
          setPendingFlow(null);
          notify("success", "Commit 提交成功", res.data.business_id ?? res.data.operation_id);
        } else if (res.data.status === "succeeded") {
          notify("success", "工具执行成功", `${activeTool} · ${res.data.latency_ms}ms`);
        } else if (res.status >= 400 || res.data.status === "failed") {
          notify("error", `调用被拦截或失败 (HTTP ${res.status})`, res.data.error_code ?? undefined);
        }
      } else {
        const meta: Record<string, unknown> = {
          phase,
          idempotency_key: idempotencyKey || undefined,
        };
        if (phase === "commit" && pendingFlow) {
          meta.operation_id = pendingFlow.operationId;
          meta.confirm_token = pendingFlow.confirmToken;
          if (pendingFlow.approvalId) meta.approval_id = pendingFlow.approvalId;
        }
        const res = await apiClient.mcpCall(identity, "tools/call", {
          name: activeTool,
          arguments: parsedArgs,
          _meta: meta,
        });
        setLastHttpStatus(res.status);
        setRawResponse(res.data);
        const sc = res.data.result?.structuredContent ?? null;
        setLastResult(sc);
        recordHistory(phase, activeTool, res.status, sc, res.data);

        if (phase === "prepare" && sc && sc.status === "pending" && sc.confirm_token) {
          setPendingFlow({
            toolName: activeTool,
            argumentsText: argsText,
            operationId: sc.operation_id,
            confirmToken: sc.confirm_token,
            approvalId: sc.approval_id,
            impactSummary: sc.impact_summary,
            policyDecision: sc.policy_decision,
            confirmed: false,
          });
          notify("warning", "MCP Prepare 预检已挂起", sc.policy_decision);
        } else if (phase === "commit" && sc && sc.status === "succeeded") {
          setPendingFlow(null);
          notify("success", "MCP Commit 提交成功", sc.business_id ?? sc.operation_id);
        } else if (sc?.status === "succeeded") {
          notify("success", "MCP 工具执行成功", `${activeTool} · ${sc.latency_ms}ms`);
        } else if (res.data.error || sc?.status === "failed") {
          notify("error", "MCP 调用返回错误", sc?.error_code ?? res.data.error?.message);
        }
      }
    } catch (e) {
      setError(`请求失败: ${String(e)}`);
      notify("error", "请求异常", String(e));
    } finally {
      setRunning(false);
    }
  };

  const handleUserConfirm = async () => {
    if (!pendingFlow) return;
    const res = await apiClient.confirmToken(identity, pendingFlow.confirmToken);
    setLastHttpStatus(res.status);
    setRawResponse(res.data);
    if (res.ok) {
      setPendingFlow({ ...pendingFlow, confirmed: true });
      notify("success", "已完成用户二次确认", "现在可以点击 Commit 提交执行");
    } else {
      notify("error", "二次确认失败", `HTTP ${res.status}`);
    }
  };

  const handleCompensate = async () => {
    if (!lastResult?.compensation_handle) return;
    const res = await apiClient.compensateOperation(
      identity,
      lastResult.operation_id,
      lastResult.compensation_handle
    );
    setLastHttpStatus(res.status);
    setRawResponse(res.data);
    if (res.ok) {
      notify("success", "逆向补偿已执行", lastResult.compensation_handle);
    } else {
      notify("error", "逆向补偿失败", `HTTP ${res.status}`);
    }
  };

  // 4-step pipeline status — Figma Frame 2
  const step1 = lastResult || pendingFlow ? "done" : "active";
  const step2 = pendingFlow
    ? "done"
    : lastResult
      ? lastResult.policy_decision === "DENY"
        ? "active"
        : "done"
      : "idle";
  const step3 = pendingFlow
    ? pendingFlow.confirmed
      ? "done"
      : "active"
    : lastResult?.status === "succeeded"
      ? "done"
      : "idle";
  const step4 =
    lastResult?.status === "succeeded"
      ? "done"
      : pendingFlow && (pendingFlow.confirmed || pendingFlow.approvalId)
        ? "active"
        : "idle";

  return (
    <div>
      {/* Page Header — Figma Frame 2 */}
      <div className="page-header">
        <div>
          <h2>执行工作台</h2>
          <p>支持 OpenAI Function Calling &amp; MCP JSON-RPC 2.0 双协议与 3-Phase 事务安全调试</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-soft-primary btn-sm" onClick={resetSession}>
            <IconRefresh size={13} />
            重置会话
          </button>
        </div>
      </div>

      {/* Quick Scenario Bar */}
      <div className="scenario-bar">
        <span className="scenario-bar-label">快捷场景：</span>
        {QUICK_SCENARIOS.map((sc) => (
          <button
            key={sc.tool}
            className={`scenario-pill ${sc.cls}`}
            onClick={() => {
              handleSelectTool(sc.tool, sc.args);
              notify("info", `已载入场景：${sc.label}`, sc.tool);
            }}
          >
            {sc.label}
          </button>
        ))}
      </div>

      {/* 4-Step Pipeline Stepper — Figma Frame 2 */}
      <div className="pipeline-stepper">
        <div className={`pipeline-step ${step1}`}>
          <span className="pipeline-step-num">{step1 === "done" ? "✓" : "1"}</span>
          <div>
            <div className="pipeline-step-title">参数校验</div>
            <div className="pipeline-step-sub">JSON Schema &amp; Auth</div>
          </div>
        </div>
        <div className={`pipeline-step ${step2}`}>
          <span className="pipeline-step-num">{step2 === "done" ? "✓" : "2"}</span>
          <div>
            <div className="pipeline-step-title">策略评估</div>
            <div className="pipeline-step-sub">Policy Engine &amp; Risk</div>
          </div>
        </div>
        <div className={`pipeline-step ${step3}`}>
          <span className="pipeline-step-num">{step3 === "done" ? "✓" : "3"}</span>
          <div>
            <div className="pipeline-step-title">审批与凭证</div>
            <div className="pipeline-step-sub">Prepare &amp; Checkpoint</div>
          </div>
        </div>
        <div className={`pipeline-step ${step4}`}>
          <span className="pipeline-step-num">{step4 === "done" ? "✓" : "4"}</span>
          <div>
            <div className="pipeline-step-title">提交执行</div>
            <div className="pipeline-step-sub">Commit &amp; Audit Trail</div>
          </div>
        </div>
      </div>

      {/* Main 2-Column Workbench — Figma Frame 2 */}
      <div className="grid-workbench">
        {/* Left Card: Request Builder */}
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <div className="row" style={{ gap: 10 }}>
              <h3 className="card-title">请求构造</h3>
              <span className={`badge ${isUnauthorizedTool ? "badge-err" : "badge-ok"}`}>
                {isUnauthorizedTool
                  ? "未授权工具 · 将触发 Policy 拦截"
                  : `当前角色可见 ${visibleTools.length} 个工具`}
              </span>
            </div>
            <button
              className="icon-btn icon-btn-sm"
              onClick={() => void loadAuthorizedTools()}
              title="刷新可见工具"
            >
              <IconRefresh size={13} />
            </button>
          </div>

          {error && <div className="callout callout-red">{error}</div>}

          <div className="stack">
            {/* Full-width Protocol Segmented Switch */}
            <div className="segmented full" role="tablist" aria-label="协议切换">
              <button
                className={`segmented-item ${protocol === "fc" ? "active" : ""}`}
                onClick={() => setProtocol("fc")}
              >
                OpenAI Tool Call
              </button>
              <button
                className={`segmented-item ${protocol === "mcp" ? "active" : ""}`}
                onClick={() => setProtocol("mcp")}
              >
                MCP JSON-RPC 2.0
              </button>
            </div>

            <div className="field">
              <label className="field-label">目标工具</label>
              <select value={selectedTool} onChange={(e) => handleSelectTool(e.target.value)}>
                {visibleTools.map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.name} — {t.description}
                  </option>
                ))}
                {isUnauthorizedTool && (
                  <option value={selectedTool}>
                    {selectedTool}（当前角色未授权 · 越权测试）
                  </option>
                )}
              </select>
            </div>

            <div className="field">
              <div className="field-label">
                <span>调用身份上下文</span>
                <span className="muted">通过右上角切换</span>
              </div>
              <input
                readOnly
                className="mono"
                style={{ background: "var(--surface-subtle)" }}
                value={`${identity.tenantId}  ·  ${identity.userId}  (${identity.roles})`}
              />
            </div>

            <div className="field">
              <div className="field-label">
                <span>幂等键 (Idempotency Key)</span>
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => setIdempotencyKey(`idem_${Date.now()}`)}
                >
                  重新生成
                </button>
              </div>
              <input
                className="mono"
                value={idempotencyKey}
                onChange={(e) => setIdempotencyKey(e.target.value)}
              />
            </div>

            {/* Dark Navy JSON Editor — Figma Frame 2 */}
            <div className="field">
              <div className="field-label">
                <span>请求参数 (JSON Arguments)</span>
                <div className="row" style={{ gap: 6 }}>
                  <span className={`badge ${jsonValidation.valid ? "badge-ok" : "badge-err"}`}>
                    {jsonValidation.valid ? "JSON 合法" : "语法错误"}
                  </span>
                </div>
              </div>
              <div className="code-panel">
                <div className="code-panel-header">
                  <span>application/json</span>
                  <button
                    type="button"
                    style={{
                      border: "none",
                      background: "transparent",
                      color: "#94a3b8",
                      cursor: "pointer",
                      fontSize: 11.5,
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                    }}
                    onClick={formatJson}
                  >
                    <IconCode size={12} />
                    格式化
                  </button>
                </div>
                <textarea
                  className="code-editor-textarea"
                  rows={8}
                  spellCheck={false}
                  value={argsText}
                  onChange={(e) => setArgsText(e.target.value)}
                />
              </div>
            </div>

            {/* Bottom Action Buttons — Figma Frame 2 */}
            <div className="row" style={{ paddingTop: 2 }}>
              <button
                className="btn"
                disabled={running || !jsonValidation.valid}
                onClick={() => void runInvoke("prepare")}
              >
                <IconShield size={14} />
                Prepare 预检
              </button>
              <button
                className="btn btn-primary"
                disabled={running || !jsonValidation.valid}
                onClick={() => void runInvoke("auto")}
              >
                <IconPlay size={14} />
                {running ? "执行中..." : "发起执行"}
              </button>
              <button
                className="btn"
                disabled={running || !pendingFlow}
                onClick={() => void runInvoke("commit")}
              >
                <IconCheck size={14} />
                Commit 提交
              </button>
            </div>
          </div>
        </div>

        {/* Right Card: Execution Trace Timeline — Figma Frame 2 */}
        <div className="stack">
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header">
              <div className="row" style={{ gap: 8 }}>
                <h3 className="card-title">执行链路追踪</h3>
                {lastHttpStatus !== null && (
                  <span className={`badge tabular ${lastHttpStatus < 400 ? "badge-ok" : "badge-err"}`}>
                    HTTP {lastHttpStatus}
                  </span>
                )}
              </div>
              <div className="segmented">
                <button
                  className={`segmented-item ${resultTab === "trace" ? "active" : ""}`}
                  onClick={() => setResultTab("trace")}
                >
                  链路追踪
                </button>
                <button
                  className={`segmented-item ${resultTab === "raw" ? "active" : ""}`}
                  onClick={() => setResultTab("raw")}
                >
                  原始 JSON
                </button>
              </div>
            </div>

            {/* Amber Pending Checkpoint Callout — Figma Frame 2 */}
            {pendingFlow && (
              <div className="callout callout-amber">
                <div className="row-between" style={{ marginBottom: 6 }}>
                  <strong style={{ color: "#b45309" }}>
                    待确认 / 审批挂起 · {pendingFlow.policyDecision}
                  </strong>
                  <span className="badge badge-warn mono">{pendingFlow.operationId.slice(0, 14)}</span>
                </div>
                <div style={{ fontSize: 12.5, marginBottom: 10 }}>
                  {pendingFlow.impactSummary || "高风险写操作已挂起，请完成确认或审批后再点击 Commit 提交。"}
                </div>
                <div className="row" style={{ gap: 8 }}>
                  {pendingFlow.approvalId ? (
                    <>
                      <button className="btn btn-primary btn-sm" onClick={onNavigateApprovals}>
                        前往审批 ({pendingFlow.approvalId})
                        <IconArrowRight size={13} />
                      </button>
                      {identity.roles !== "manager" && identity.roles !== "admin" && (
                        <button
                          className="btn btn-sm"
                          onClick={() => {
                            onSwitchRole("manager");
                            onNavigateApprovals();
                          }}
                        >
                          切为 Manager 审批
                        </button>
                      )}
                    </>
                  ) : (
                    <button
                      className="btn btn-success-soft btn-sm"
                      disabled={pendingFlow.confirmed}
                      onClick={() => void handleUserConfirm()}
                    >
                      <IconCheck size={13} />
                      {pendingFlow.confirmed ? "已完成二次确认" : "执行二次确认 (Confirm)"}
                    </button>
                  )}
                </div>
              </div>
            )}

            {!rawResponse ? (
              <div className="empty-state" style={{ padding: "28px 16px" }}>
                <strong>等待发起工具调用</strong>
                <span className="muted">选择上方快捷场景或配置参数后，点击「发起执行」或「Prepare 预检」</span>
              </div>
            ) : resultTab === "trace" && lastResult ? (
              <div className="stack">
                {/* Vertical Trace Timeline — Figma Frame 2 */}
                <div className="trace-timeline">
                  <div className="trace-item">
                    <div className="trace-left">
                      <span className="trace-dot ok" />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>Schema 与身份鉴权</div>
                        <div className="muted">{protocol === "fc" ? "POST /v1/tools/execute" : "POST /mcp"}</div>
                      </div>
                    </div>
                    <span className="badge badge-ok">PASS</span>
                  </div>

                  <div className="trace-item">
                    <div className="trace-left">
                      <span
                        className={`trace-dot ${
                          lastResult.policy_decision === "DENY"
                            ? "err"
                            : lastResult.policy_decision.startsWith("REQUIRE")
                              ? "warn"
                              : "ok"
                        }`}
                      />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>Zero-Trust 策略评估</div>
                        <div className="muted">{lastResult.policy_decision}</div>
                      </div>
                    </div>
                    <span
                      className={`badge ${
                        lastResult.policy_decision === "DENY"
                          ? "badge-err"
                          : lastResult.policy_decision.startsWith("REQUIRE")
                            ? "badge-warn"
                            : "badge-ok"
                      }`}
                    >
                      {lastResult.policy_decision === "DENY"
                        ? "DENY"
                        : lastResult.policy_decision.startsWith("REQUIRE")
                          ? "GATED"
                          : "ALLOW"}
                    </span>
                  </div>

                  <div className="trace-item">
                    <div className="trace-left">
                      <span
                        className={`trace-dot ${
                          lastResult.status === "succeeded"
                            ? "ok"
                            : lastResult.status === "pending"
                              ? "warn"
                              : "err"
                        }`}
                      />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>业务执行与结果回执</div>
                        <div className="muted">
                          {lastResult.observation_summary || lastResult.error_message || "已完成"}
                        </div>
                      </div>
                    </div>
                    <span
                      className={`badge ${
                        lastResult.status === "succeeded"
                          ? "badge-ok"
                          : lastResult.status === "pending"
                            ? "badge-warn"
                            : "badge-err"
                      }`}
                    >
                      {lastResult.status.toUpperCase()}
                    </span>
                  </div>

                  <div className="trace-item">
                    <div className="trace-left">
                      <span className="trace-dot info" />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>不可篡改审计写入</div>
                        <div className="muted tabular">耗时 {lastResult.latency_ms} ms</div>
                      </div>
                    </div>
                    <span className="badge badge-info">RECORDED</span>
                  </div>
                </div>

                {/* Compensation Action if available */}
                {lastResult.compensation_handle && (
                  <div className="callout callout-amber" style={{ marginBottom: 0 }}>
                    <div className="row-between">
                      <div>
                        <strong>已签发逆向补偿句柄</strong>
                        <div className="mono" style={{ fontSize: 11.5, marginTop: 2 }}>
                          {lastResult.compensation_handle}
                        </div>
                      </div>
                      <button className="btn btn-warn-soft btn-sm" onClick={() => void handleCompensate()}>
                        <IconRotateCcw size={13} />
                        逆向补偿
                      </button>
                    </div>
                  </div>
                )}

                {/* Bottom Soft Indigo Summary Box — Figma Frame 2 */}
                <div className="callout callout-indigo" style={{ marginBottom: 0 }}>
                  <div className="row-between" style={{ marginBottom: 4 }}>
                    <strong style={{ fontSize: 12.5 }}>Trace &amp; Operation 标识</strong>
                    <button
                      className="link-btn"
                      onClick={() => void copyText(lastResult.trace_id, "Trace ID")}
                    >
                      <IconCopy size={12} />
                      复制 Trace
                    </button>
                  </div>
                  <div className="mono" style={{ fontSize: 11.5, wordBreak: "break-all" }}>
                    trace: {lastResult.trace_id}
                    <br />
                    op: {lastResult.operation_id}
                  </div>
                </div>

                {lastResult.data !== null && lastResult.data !== undefined && (
                  <div>
                    <div className="field-label" style={{ marginBottom: 6 }}>
                      <span>返回业务数据 (data)</span>
                      <button
                        className="link-btn"
                        onClick={() => void copyText(JSON.stringify(lastResult.data, null, 2), "业务数据")}
                      >
                        <IconCopy size={12} />
                        复制
                      </button>
                    </div>
                    <pre className="code-block" style={{ maxHeight: 200 }}>
                      {JSON.stringify(lastResult.data, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            ) : (
              <div>
                <div className="field-label" style={{ marginBottom: 6 }}>
                  <span>原始响应 JSON</span>
                  <button
                    className="link-btn"
                    onClick={() => void copyText(JSON.stringify(rawResponse, null, 2), "响应 JSON")}
                  >
                    <IconCopy size={12} />
                    复制 JSON
                  </button>
                </div>
                <pre className="code-block" style={{ maxHeight: 380 }}>
                  {JSON.stringify(rawResponse, null, 2)}
                </pre>
              </div>
            )}
          </div>

          {/* Mini Session History */}
          {history.length > 0 && (
            <div className="card" style={{ marginBottom: 0, padding: "14px 16px" }}>
              <div className="row-between" style={{ marginBottom: 10 }}>
                <strong style={{ fontSize: 13 }}>本次会话历史 ({history.length})</strong>
                <button className="link-btn" onClick={() => setHistory([])}>
                  清空
                </button>
              </div>
              <div className="stack" style={{ gap: 6 }}>
                {history.map((item) => (
                  <button
                    key={item.id}
                    className="btn btn-sm"
                    style={{ justifyContent: "space-between", width: "100%" }}
                    onClick={() => {
                      setLastHttpStatus(item.httpStatus);
                      setLastResult(item.result);
                      setRawResponse(item.raw);
                    }}
                  >
                    <span className="row" style={{ gap: 6 }}>
                      <span className="badge badge-muted">{item.phase}</span>
                      <span className="mono" style={{ fontSize: 12 }}>
                        {item.toolName}
                      </span>
                    </span>
                    <span className="row" style={{ gap: 6 }}>
                      <span
                        className={`badge ${
                          item.resultStatus === "succeeded"
                            ? "badge-ok"
                            : item.resultStatus === "pending"
                              ? "badge-warn"
                              : "badge-err"
                        }`}
                      >
                        {item.resultStatus}
                      </span>
                      <span className="muted tabular">{item.time}</span>
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
