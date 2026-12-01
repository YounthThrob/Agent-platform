import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { IdentityContext, PendingFlowState, ToolExecutionResult } from "../types";

interface Props {
  identity: IdentityContext;
  pendingFlow: PendingFlowState | null;
  setPendingFlow: (flow: PendingFlowState | null) => void;
  onNavigateApprovals: () => void;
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

export function PlaygroundView({ identity, pendingFlow, setPendingFlow, onNavigateApprovals }: Props) {
  const [protocol, setProtocol] = useState<"fc" | "mcp">("fc");
  const [visibleTools, setVisibleTools] = useState<Array<{ name: string; description: string }>>([]);
  const [selectedTool, setSelectedTool] = useState<string>(
    () => pendingFlow?.toolName ?? "order.get_detail"
  );
  const [argsText, setArgsText] = useState<string>(
    () => pendingFlow?.argumentsText ?? JSON.stringify(DEFAULT_ARGS_BY_TOOL["order.get_detail"], null, 2)
  );
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => `idem_${Date.now()}`);
  const [lastHttpStatus, setLastHttpStatus] = useState<number | null>(null);
  const [lastResult, setLastResult] = useState<ToolExecutionResult | null>(null);
  const [rawResponse, setRawResponse] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAuthorizedTools = async () => {
    setError(null);
    try {
      if (protocol === "fc") {
        const res = await apiClient.discoverSchemas(identity);
        if (res.ok) {
          const items = res.data.tools.map((t) => ({
            name: t.function.name,
            description: t.function.description,
          }));
          setVisibleTools(items);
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

  const handleSelectTool = (name: string) => {
    setSelectedTool(name);
    const preset = DEFAULT_ARGS_BY_TOOL[name] ?? {};
    setArgsText(JSON.stringify(preset, null, 2));
    setIdempotencyKey(`idem_${name.replace(".", "_")}_${Date.now()}`);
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
        } else if (phase === "commit" && res.data.status === "succeeded") {
          setPendingFlow(null);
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
        } else if (phase === "commit" && sc && sc.status === "succeeded") {
          setPendingFlow(null);
        }
      }
    } catch (e) {
      setError(`请求失败: ${String(e)}`);
    }
  };

  const handleUserConfirm = async () => {
    if (!pendingFlow) return;
    const res = await apiClient.confirmToken(identity, pendingFlow.confirmToken);
    setLastHttpStatus(res.status);
    setRawResponse(res.data);
    if (res.ok) {
      setPendingFlow({ ...pendingFlow, confirmed: true });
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
  };

  return (
    <div className="grid-2">
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
          <h2 style={{ marginBottom: 0 }}>在线调试 Playground</h2>
          <div className="row">
            <button
              className={`btn ${protocol === "fc" ? "btn-primary" : ""}`}
              onClick={() => setProtocol("fc")}
            >
              Function Calling
            </button>
            <button
              className={`btn ${protocol === "mcp" ? "btn-primary" : ""}`}
              onClick={() => setProtocol("mcp")}
            >
              MCP JSON-RPC 2.0
            </button>
          </div>
        </div>

        <p className="muted" style={{ marginTop: 0 }}>
          当前角色可见工具数：<strong>{visibleTools.length}</strong>（已自动按 Policy Engine 最小权限裁剪）
        </p>

        {error && <div className="alert alert-err">{error}</div>}

        <div style={{ marginBottom: 12 }}>
          <label className="muted" style={{ display: "block", marginBottom: 4 }}>
            选择授权工具（或手动输入以测试越权拦截）
          </label>
          <div className="row">
            <select
              style={{ flex: 1 }}
              value={selectedTool}
              onChange={(e) => handleSelectTool(e.target.value)}
            >
              {visibleTools.map((t) => (
                <option key={t.name} value={t.name}>
                  {t.name} — {t.description}
                </option>
              ))}
              {!visibleTools.some((t) => t.name === selectedTool) && (
                <option value={selectedTool}>{selectedTool}（当前角色未授权 - 可测 403 拦截）</option>
              )}
            </select>
            <button
              className="btn btn-danger"
              title="填入大额退款参数测试越权或人审"
              onClick={() => handleSelectTool("order.create_refund")}
            >
              测试退款
            </button>
          </div>
        </div>

        <div style={{ marginBottom: 12 }}>
          <label className="muted" style={{ display: "block", marginBottom: 4 }}>
            Idempotency Key（写操作防重幂等键）
          </label>
          <div className="row">
            <input
              style={{ flex: 1 }}
              value={idempotencyKey}
              onChange={(e) => setIdempotencyKey(e.target.value)}
            />
            <button className="btn" onClick={() => setIdempotencyKey(`idem_${Date.now()}`)}>
              重新生成
            </button>
          </div>
        </div>

        <div style={{ marginBottom: 12 }}>
          <label className="muted" style={{ display: "block", marginBottom: 4 }}>
            Arguments (JSON)
          </label>
          <textarea rows={8} value={argsText} onChange={(e) => setArgsText(e.target.value)} />
        </div>

        <div className="row">
          <button className="btn btn-primary" onClick={() => void runInvoke("auto")}>
            1. Auto 直接执行
          </button>
          <button className="btn btn-warning" onClick={() => void runInvoke("prepare")}>
            2. Prepare 预检
          </button>
          <button
            className="btn btn-success"
            disabled={!pendingFlow}
            onClick={() => void runInvoke("commit")}
          >
            3. Commit 提交
          </button>
        </div>

        {pendingFlow && (
          <div className="alert alert-info" style={{ marginTop: 14 }}>
            <div>
              <strong>待确认/审批操作：</strong> <code>{pendingFlow.operationId}</code>（{pendingFlow.policyDecision}）
            </div>
            <div style={{ margin: "6px 0" }}>{pendingFlow.impactSummary}</div>
            <div className="row" style={{ marginTop: 8 }}>
              {pendingFlow.approvalId ? (
                <button className="btn btn-primary" onClick={onNavigateApprovals}>
                  前往审批工作台处理 ({pendingFlow.approvalId})
                </button>
              ) : (
                <button
                  className="btn btn-success"
                  disabled={pendingFlow.confirmed}
                  onClick={() => void handleUserConfirm()}
                >
                  {pendingFlow.confirmed ? "已完成二次确认 ✓" : "用户二次确认 (Confirm)"}
                </button>
              )}
              <button className="btn" onClick={() => setPendingFlow(null)}>
                清除挂起态
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
          <h2 style={{ marginBottom: 0 }}>结构化执行结果</h2>
          {lastHttpStatus !== null && (
            <span className={`badge ${lastHttpStatus < 400 ? "badge-ok" : "badge-err"}`}>
              HTTP {lastHttpStatus}
            </span>
          )}
        </div>

        {lastResult && (
          <div style={{ marginBottom: 12 }}>
            <div className="row" style={{ marginBottom: 8 }}>
              <span
                className={`badge ${
                  lastResult.status === "succeeded"
                    ? "badge-ok"
                    : lastResult.status === "pending"
                      ? "badge-warn"
                      : "badge-err"
                }`}
              >
                status: {lastResult.status}
              </span>
              <span className="badge badge-muted">policy: {lastResult.policy_decision}</span>
              <span className="badge badge-muted">{lastResult.latency_ms} ms</span>
              {lastResult.error_code && <span className="badge badge-err">{lastResult.error_code}</span>}
            </div>
            <div style={{ fontSize: 13 }}>{lastResult.observation_summary}</div>
            {lastResult.compensation_handle && (
              <div style={{ marginTop: 10 }}>
                <button className="btn btn-warning" onClick={() => void handleCompensate()}>
                  使用 compensation_handle 执行逆向补偿
                </button>
              </div>
            )}
          </div>
        )}

        <label className="muted">完整响应报文：</label>
        <pre>{rawResponse ? JSON.stringify(rawResponse, null, 2) : "尚未发起调用..."}</pre>
      </div>
    </div>
  );
}
