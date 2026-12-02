import { useEffect, useMemo, useState } from "react";
import type { NotifyFn, TabId } from "../App";
import { apiClient } from "../api/client";
import type { AuditLogItem, IdentityContext, PlatformMetrics, ToolDefinition } from "../types";
import { IconArrowRight, IconChevronRight, IconRefresh } from "./Icons";

interface Props {
  identity: IdentityContext;
  pendingApprovalCount: number;
  onNavigate: (tab: TabId) => void;
  notify: NotifyFn;
}

export function OverviewView({ identity, pendingApprovalCount, onNavigate, notify }: Props) {
  const [metrics, setMetrics] = useState<PlatformMetrics | null>(null);
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [tools, setTools] = useState<ToolDefinition[]>([]);
  const [loading, setLoading] = useState(false);

  const loadData = async () => {
    setLoading(true);
    try {
      const [mRes, lRes, tRes] = await Promise.all([
        apiClient.getPlatformMetrics(identity),
        apiClient.listAuditLogs(identity),
        apiClient.listTools(identity),
      ]);
      if (mRes.ok) setMetrics(mRes.data);
      if (lRes.ok) setLogs(lRes.data.items);
      if (tRes.ok) setTools(tRes.data);
    } catch (e) {
      notify("error", "总览数据加载失败", String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, [identity]);

  const riskDistribution = useMemo(() => {
    const counts = { L0: 0, L1: 0, L2: 0, L3: 0 };
    if (logs.length > 0) {
      for (const item of logs) {
        if (item.risk_level === "L0") counts.L0 += 1;
        else if (item.risk_level === "L1") counts.L1 += 1;
        else if (item.risk_level === "L2") counts.L2 += 1;
        else if (item.risk_level === "L3") counts.L3 += 1;
      }
    } else {
      for (const t of tools) {
        counts[t.risk_level] += 1;
      }
    }
    const maxVal = Math.max(1, counts.L0, counts.L1, counts.L2, counts.L3);
    return [
      { key: "L0", label: "L0 · 只读查询", cls: "l0", count: counts.L0, pct: (counts.L0 / maxVal) * 100 },
      { key: "L1", label: "L1 · 幂等写入", cls: "l1", count: counts.L1, pct: (counts.L1 / maxVal) * 100 },
      { key: "L2", label: "L2 · 需审批写", cls: "l2", count: counts.L2, pct: (counts.L2 / maxVal) * 100 },
      { key: "L3", label: "L3 · 高危不可逆", cls: "l3", count: counts.L3, pct: (counts.L3 / maxVal) * 100 },
    ];
  }, [logs, tools]);

  const recentEvents = useMemo(() => {
    const highRisk = logs.filter(
      (l) => l.risk_level === "L2" || l.risk_level === "L3" || l.policy_decision === "DENY"
    );
    return (highRisk.length > 0 ? highRisk : logs).slice(0, 6);
  }, [logs]);

  const totalCalls = metrics?.total_calls ?? logs.length;
  const successRate =
    metrics && metrics.total_calls > 0
      ? `${(metrics.tool_success_rate * 100).toFixed(2)}%`
      : "100.0%";
  const deniedCount = metrics?.policy_denied_count ?? logs.filter((l) => l.policy_decision === "DENY").length;

  return (
    <div>
      {/* Page Header — Figma Frame 1 */}
      <div className="page-header">
        <div>
          <h2>Agent 工具治理总览</h2>
          <p>实时监控企业级 Agent 工具调用、L0–L3 风险分级分布与审批阻断状态</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-sm" onClick={() => void loadData()} disabled={loading}>
            <IconRefresh size={14} />
            {loading ? "刷新中..." : "刷新数据"}
          </button>
        </div>
      </div>

      {/* 4 KPI Cards — Figma Frame 1 */}
      <div className="grid-4">
        <div className="kpi-card">
          <div className="kpi-label">总调用量</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{totalCalls.toLocaleString()}</span>
            <span className="badge badge-ok">实时监控</span>
          </div>
          <div className="kpi-meta">当前租户 {identity.tenantId}</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">执行成功率</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{successRate}</span>
            <span className="badge badge-ok">SLA 达标</span>
          </div>
          <div className="kpi-meta">P95 延迟 {metrics?.p95_latency_ms ?? 0} ms</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">待审批队列</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{pendingApprovalCount}</span>
            <span className="badge badge-warn">{pendingApprovalCount > 0 ? "待处理" : "已清空"}</span>
          </div>
          <div className="kpi-meta">L2 / L3 人机协同审批门控</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">策略拦截</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{deniedCount}</span>
            <span className="badge badge-err">Zero-Trust</span>
          </div>
          <div className="kpi-meta">Default Deny &amp; Explicit DENY</div>
        </div>
      </div>

      {/* Middle 2-Column: Risk Distribution + Quick Entries */}
      <div className="grid-overview-mid">
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <h3 className="card-title">风险分级分布</h3>
            <span className="muted">
              {logs.length > 0 ? `基于最近 ${logs.length} 条调用轨迹` : `已注册 ${tools.length} 个工具`}
            </span>
          </div>
          <div className="risk-bar-list">
            {riskDistribution.map((item) => (
              <div key={item.key} className="risk-bar-row">
                <div className="risk-bar-label">
                  <span className={`badge badge-${item.key}`}>{item.key}</span>
                  <span>{item.label.split(" · ")[1]}</span>
                </div>
                <div className="risk-bar-track">
                  <div
                    className={`risk-bar-fill ${item.cls}`}
                    style={{ width: `${Math.max(item.count > 0 ? 6 : 0, item.pct)}%` }}
                  />
                </div>
                <div className="risk-bar-count">{item.count}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <h3 className="card-title">快捷入口</h3>
          </div>
          <div className="quick-entry-list">
            <button className="quick-entry-card amber" onClick={() => onNavigate("approvals")}>
              <div>
                <div className="quick-entry-title">
                  处理待审批队列 ({pendingApprovalCount})
                </div>
                <div className="quick-entry-sub">核验 L2/L3 影响摘要与防自审隔离</div>
              </div>
              <IconChevronRight size={16} />
            </button>

            <button className="quick-entry-card rose" onClick={() => onNavigate("audit")}>
              <div>
                <div className="quick-entry-title">查看拦截与高危轨迹</div>
                <div className="quick-entry-sub">追踪策略 DENY 与脱敏参数留痕</div>
              </div>
              <IconChevronRight size={16} />
            </button>

            <button className="quick-entry-card emerald" onClick={() => onNavigate("playground")}>
              <div>
                <div className="quick-entry-title">进入执行工作台调试</div>
                <div className="quick-entry-sub">OpenAI / MCP 双协议与 3-Phase 事务</div>
              </div>
              <IconChevronRight size={16} />
            </button>
          </div>
        </div>
      </div>

      {/* Bottom Full-Width Table: Recent High-Risk Events */}
      <div className="card card-flush">
        <div className="card-header card-header-padded">
          <h3 className="card-title">最近高风险与治理事件</h3>
          <button className="link-btn" onClick={() => onNavigate("audit")}>
            查看全部轨迹
            <IconArrowRight size={13} />
          </button>
        </div>

        {recentEvents.length === 0 ? (
          <div className="empty-state">
            <strong>暂无调用事件记录</strong>
            <span className="muted">前往「执行工作台」发起一次工具调用后，这里将实时展示治理轨迹</span>
            <button className="btn btn-primary btn-sm" onClick={() => onNavigate("playground")}>
              前往执行工作台
            </button>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>时间</th>
                  <th>工具与风险</th>
                  <th>租户 / 操作人</th>
                  <th>策略决策</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {recentEvents.map((ev) => (
                  <tr key={ev.audit_id} className="clickable" onClick={() => onNavigate("audit")}>
                    <td className="tabular muted">
                      {new Date(ev.created_at).toLocaleTimeString()}
                    </td>
                    <td>
                      <div className="row" style={{ gap: 7 }}>
                        <strong className="mono" style={{ fontSize: 12.5 }}>
                          {ev.tool_name}
                        </strong>
                        <span className={`badge badge-${ev.risk_level}`}>{ev.risk_level}</span>
                      </div>
                    </td>
                    <td>
                      <span className="mono" style={{ fontSize: 12 }}>
                        {ev.user_id}
                      </span>
                      <span className="muted" style={{ marginLeft: 6 }}>
                        ({ev.roles.join(", ")})
                      </span>
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          ev.policy_decision === "DENY"
                            ? "badge-err"
                            : ev.policy_decision.startsWith("REQUIRE")
                              ? "badge-warn"
                              : "badge-ok"
                        }`}
                      >
                        {ev.policy_decision}
                      </span>
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          ev.result_status === "succeeded"
                            ? "badge-ok"
                            : ev.result_status === "pending"
                              ? "badge-warn"
                              : "badge-err"
                        }`}
                      >
                        {ev.result_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
