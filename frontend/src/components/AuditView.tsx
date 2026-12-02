import { useEffect, useMemo, useState } from "react";
import type { NotifyFn } from "../App";
import { apiClient } from "../api/client";
import type { AuditLogItem, IdentityContext } from "../types";
import { IconCopy, IconRefresh, IconScrollText, IconSearch } from "./Icons";

interface Props {
  identity: IdentityContext;
  notify: NotifyFn;
}

const DECISION_PILLS = [
  { value: "", label: "全部决策" },
  { value: "ALLOW", label: "ALLOW" },
  { value: "DENY", label: "DENY" },
  { value: "REQUIRE_APPROVAL", label: "REQUIRE_APPROVAL" },
  { value: "REQUIRE_CONFIRM", label: "REQUIRE_CONFIRM" },
];

export function AuditView({ identity, notify }: Props) {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [toolFilter, setToolFilter] = useState("");
  const [decisionFilter, setDecisionFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const loadLogs = async () => {
    const res = await apiClient.listAuditLogs(identity, {
      tool_name: toolFilter.trim() || undefined,
      policy_decision: decisionFilter || undefined,
      result_status: statusFilter || undefined,
    });
    if (res.ok) {
      setLogs(res.data.items);
      setTotal(res.data.total);
    }
  };

  useEffect(() => {
    void loadLogs();
  }, [identity, toolFilter, decisionFilter, statusFilter]);

  const selected = useMemo(() => {
    if (logs.length === 0) return null;
    return logs.find((l) => l.audit_id === selectedId) ?? logs[0];
  }, [logs, selectedId]);

  const summary = useMemo(() => {
    const allowed = logs.filter((l) => l.policy_decision.startsWith("ALLOW")).length;
    const denied = logs.filter((l) => l.policy_decision === "DENY").length;
    const gated = logs.filter((l) => l.policy_decision.startsWith("REQUIRE")).length;
    return { allowed, denied, gated };
  }, [logs]);

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      notify("success", `已复制 ${label}`);
    } catch {
      notify("error", "复制失败");
    }
  };

  return (
    <div>
      {/* Page Header — Consistent Figma Style */}
      <div className="page-header">
        <div>
          <h2>审计轨迹</h2>
          <p>不可篡改全链路 Trace / Operation 追溯 · 策略命中记录与 PII 参数自动脱敏留痕</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-sm" onClick={() => void loadLogs()}>
            <IconRefresh size={13} />
            刷新轨迹
          </button>
        </div>
      </div>

      {/* 4 KPI Cards — Consistent Figma Style */}
      <div className="grid-4">
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">审计记录总数</span>
            <span className="kpi-dot blue" />
          </div>
          <div className="kpi-value">{total}</div>
          <div className="kpi-meta">租户 {identity.tenantId} · 追加写保护</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">放行调用 (ALLOW)</span>
            <span className="kpi-dot green" />
          </div>
          <div className="kpi-value">{summary.allowed}</div>
          <div className="kpi-meta">当前筛选视图统计</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">越权拦截 (DENY)</span>
            <span className="kpi-dot red" />
          </div>
          <div className="kpi-value">{summary.denied}</div>
          <div className="kpi-meta">Zero-Trust 实时阻断</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">高风险门控挂起</span>
            <span className="kpi-dot amber" />
          </div>
          <div className="kpi-value">{summary.gated}</div>
          <div className="kpi-meta">REQUIRE_CONFIRM / APPROVAL</div>
        </div>
      </div>

      {/* Filter Bar — Matching Figma Frame 4 */}
      <div className="row-between" style={{ marginBottom: 16 }}>
        <div className="row" style={{ gap: 8 }}>
          <div className="search-box">
            <IconSearch size={14} />
            <input
              placeholder="按工具名搜索 (如 order.create_refund)"
              value={toolFilter}
              onChange={(e) => setToolFilter(e.target.value)}
            />
          </div>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">全部执行状态</option>
            <option value="succeeded">succeeded</option>
            <option value="pending">pending</option>
            <option value="failed">failed</option>
            <option value="unknown">unknown</option>
          </select>
          <div className="pill-bar">
            {DECISION_PILLS.map((p) => (
              <button
                key={p.value || "all"}
                className={`filter-pill ${decisionFilter === p.value ? "active" : ""}`}
                onClick={() => setDecisionFilter(p.value)}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
        <span className="badge badge-primary tabular">显示 {logs.length} 条</span>
      </div>

      {/* Master-Detail Split: Audit Table + Inline Forensic Inspector (Matching Frame 4) */}
      {logs.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <div className="empty-icon">
              <IconScrollText size={18} />
            </div>
            <strong>暂无匹配的审计记录</strong>
            <span className="muted">在「执行工作台」发起任意工具调用后将自动写入不可篡改审计轨迹</span>
          </div>
        </div>
      ) : (
        <div className="grid-table-inspector">
          {/* Left Forensic Table */}
          <div className="card card-flush" style={{ marginBottom: 0 }}>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>时间 / Operation</th>
                    <th>工具与风险</th>
                    <th>调用方</th>
                    <th>决策与状态</th>
                    <th>耗时</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((item) => {
                    const isSelected = selected?.audit_id === item.audit_id;
                    return (
                      <tr
                        key={item.audit_id}
                        className={`clickable ${isSelected ? "selected-row" : ""}`}
                        onClick={() => setSelectedId(item.audit_id)}
                      >
                        <td>
                          <div className="tabular" style={{ fontWeight: 500 }}>
                            {new Date(item.created_at).toLocaleTimeString()}
                          </div>
                          <div className="muted mono" style={{ fontSize: 11 }}>
                            {item.operation_id.slice(0, 14)}
                          </div>
                        </td>
                        <td>
                          <div className="row" style={{ gap: 6 }}>
                            <strong className="mono" style={{ fontSize: 12.5 }}>
                              {item.tool_name}
                            </strong>
                            <span className={`badge badge-${item.risk_level}`}>
                              {item.risk_level}
                            </span>
                          </div>
                        </td>
                        <td>
                          <div style={{ fontWeight: 500, fontSize: 12.5 }}>{item.user_id}</div>
                          <div className="muted" style={{ fontSize: 11.5 }}>
                            {item.roles.join(", ")}
                          </div>
                        </td>
                        <td>
                          <div className="row" style={{ gap: 5 }}>
                            <span
                              className={`badge ${
                                item.policy_decision === "DENY"
                                  ? "badge-err"
                                  : item.policy_decision.startsWith("REQUIRE")
                                    ? "badge-warn"
                                    : "badge-ok"
                              }`}
                            >
                              {item.policy_decision}
                            </span>
                            <span
                              className={`badge ${
                                item.result_status === "succeeded"
                                  ? "badge-ok"
                                  : item.result_status === "pending"
                                    ? "badge-warn"
                                    : "badge-err"
                              }`}
                            >
                              {item.result_status}
                            </span>
                          </div>
                        </td>
                        <td className="tabular muted">{item.latency_ms} ms</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Right Inline Forensic Inspector Card */}
          {selected && (
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="row-between" style={{ marginBottom: 10 }}>
                <div className="row" style={{ gap: 6 }}>
                  <span className={`badge badge-${selected.risk_level}`}>{selected.risk_level}</span>
                  <span
                    className={`badge ${
                      selected.policy_decision === "DENY"
                        ? "badge-err"
                        : selected.policy_decision.startsWith("REQUIRE")
                          ? "badge-warn"
                          : "badge-ok"
                    }`}
                  >
                    {selected.policy_decision}
                  </span>
                </div>
                <span className="badge badge-muted tabular">{selected.latency_ms} ms</span>
              </div>

              <h3 className="mono" style={{ margin: "0 0 3px", fontSize: 15.5 }}>
                {selected.tool_name}
              </h3>
              <p className="muted tabular" style={{ margin: 0 }}>
                {new Date(selected.created_at).toLocaleString()} · v{selected.tool_version}
              </p>

              {selected.error_code && (
                <div className="callout callout-red" style={{ marginTop: 12, marginBottom: 4 }}>
                  <strong>{selected.error_code}</strong>
                  {selected.error_message && (
                    <div style={{ fontSize: 12, marginTop: 2 }}>{selected.error_message}</div>
                  )}
                </div>
              )}

              <div className="inspector-kv-list">
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">Audit ID</span>
                  <span className="inspector-kv-val mono">{selected.audit_id}</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">Trace ID</span>
                  <span className="inspector-kv-val mono">{selected.trace_id}</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">Operation ID</span>
                  <span className="inspector-kv-val mono">{selected.operation_id}</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">调用方身份</span>
                  <span className="inspector-kv-val mono">
                    {selected.user_id} ({selected.roles.join(", ")})
                  </span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">参数哈希 (SHA)</span>
                  <span className="inspector-kv-val mono">{selected.args_hash.slice(0, 18)}…</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">命中策略</span>
                  <span className="inspector-kv-val mono">
                    {selected.matched_policy_ids.length > 0
                      ? selected.matched_policy_ids.join(", ")
                      : "Default Deny / Risk Gate"}
                  </span>
                </div>
              </div>

              {/* Dark Navy PII-Masked JSON Payload */}
              <div style={{ marginBottom: 14 }}>
                <div className="field-label" style={{ marginBottom: 6 }}>
                  <span>脱敏参数摘要 (PII-Masked)</span>
                  <button
                    className="link-btn"
                    onClick={() =>
                      void copyText(JSON.stringify(selected.args_summary, null, 2), "脱敏参数")
                    }
                  >
                    <IconCopy size={12} />
                    复制
                  </button>
                </div>
                <pre className="code-block" style={{ maxHeight: 210 }}>
                  {JSON.stringify(selected.args_summary, null, 2)}
                </pre>
              </div>

              <button
                className="btn"
                style={{ width: "100%" }}
                onClick={() => void copyText(JSON.stringify(selected, null, 2), "完整审计记录")}
              >
                <IconCopy size={14} />
                复制完整审计 JSON
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
