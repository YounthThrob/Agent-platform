import { useEffect, useMemo, useState } from "react";
import type { NotifyFn } from "../App";
import { apiClient } from "../api/client";
import type { ApprovalRecord, IdentityContext } from "../types";
import {
  IconAlertTriangle,
  IconArrowRight,
  IconCheck,
  IconCheckCircle,
  IconRefresh,
  IconUser,
  IconX,
} from "./Icons";

interface Props {
  identity: IdentityContext;
  onReturnPlayground: () => void;
  onSwitchRole: (role: string) => void;
  onApprovalsChanged: () => void;
  notify: NotifyFn;
}

const STATUS_TABS = [
  { value: "", label: "全部" },
  { value: "PENDING", label: "待审批" },
  { value: "APPROVED", label: "已通过" },
  { value: "REJECTED", label: "已驳回" },
];

export function ApprovalsView({
  identity,
  onReturnPlayground,
  onSwitchRole,
  onApprovalsChanged,
  notify,
}: Props) {
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [lastApprovedId, setLastApprovedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isApproverRole = identity.roles.includes("manager") || identity.roles.includes("admin");

  const loadApprovals = async () => {
    setError(null);
    try {
      const res = await apiClient.listApprovals(identity);
      if (res.ok) {
        setApprovals(res.data);
      } else {
        setError(`加载审批单失败 (HTTP ${res.status})`);
      }
    } catch (e) {
      setError(`加载审批单失败: ${String(e)}`);
    }
  };

  useEffect(() => {
    void loadApprovals();
  }, [identity]);

  const filtered = useMemo(() => {
    if (!statusFilter) return approvals;
    return approvals.filter((a) => a.status === statusFilter);
  }, [approvals, statusFilter]);

  const selected = useMemo(() => {
    if (filtered.length === 0) return null;
    return filtered.find((a) => a.approval_id === selectedId) ?? filtered[0];
  }, [filtered, selectedId]);

  const counts = useMemo(() => {
    const pending = approvals.filter((a) => a.status === "PENDING").length;
    const approved = approvals.filter((a) => a.status === "APPROVED").length;
    const rejected = approvals.filter((a) => a.status === "REJECTED").length;
    return { pending, approved, rejected, total: approvals.length };
  }, [approvals]);

  const handleDecision = async (approvalId: string, decision: "APPROVE" | "REJECT") => {
    setError(null);
    const customComment =
      comments[approvalId]?.trim() ||
      (decision === "APPROVE" ? "控制台核验通过，同意执行" : "控制台核验驳回");

    const res = await apiClient.decideApproval(identity, approvalId, decision, customComment);
    if (res.ok) {
      notify(
        decision === "APPROVE" ? "success" : "warning",
        `审批单已${decision === "APPROVE" ? "批准" : "驳回"}`,
        approvalId
      );
      if (decision === "APPROVE") {
        setLastApprovedId(approvalId);
      }
      await loadApprovals();
      onApprovalsChanged();
    } else {
      const detail = (res.data as { detail?: { error_code?: string; message?: string } }).detail;
      const msg = `${detail?.error_code ?? ""} ${detail?.message ?? `HTTP ${res.status}`}`.trim();
      setError(`审批操作被拦截: ${msg}`);
      notify("error", "审批操作被拦截", msg);
    }
  };

  return (
    <div>
      {/* Page Header — Figma Frame 3 */}
      <div className="page-header">
        <div>
          <h2>审批工作台</h2>
          <p>人机协同高风险审批队列 · 防自审隔离与 TOCTOU 摘要核验</p>
        </div>
        <div className="page-header-actions">
          <span className="badge badge-warn tabular" style={{ padding: "5px 11px" }}>
            {counts.pending} 条待审批
          </span>
          <button className="btn btn-sm" onClick={() => void loadApprovals()}>
            <IconRefresh size={13} />
            刷新
          </button>
        </div>
      </div>

      {/* Role Guard Banner */}
      {!isApproverRole && (
        <div className="callout callout-amber">
          <div className="row-between">
            <div className="row" style={{ gap: 10 }}>
              <IconAlertTriangle size={16} />
              <div>
                <strong>当前身份 ({identity.roles}) 不具备审批权限</strong>
                <div style={{ fontSize: 12, opacity: 0.85 }}>
                  系统强制实施职责分离（防自审），请切换为 manager 或 admin 执行审批。
                </div>
              </div>
            </div>
            <button className="btn btn-warn-soft btn-sm" onClick={() => onSwitchRole("manager")}>
              <IconUser size={13} />
              一键切为 Manager
            </button>
          </div>
        </div>
      )}

      {/* Post-Approval Quick Continuation */}
      {lastApprovedId && (
        <div className="callout callout-green">
          <div className="row-between">
            <div className="row" style={{ gap: 10 }}>
              <IconCheckCircle size={16} />
              <div>
                <strong>审批单 {lastApprovedId} 已批准</strong>
                <div style={{ fontSize: 12, opacity: 0.85 }}>
                  可切回原发起人 (support_agent) 并返回执行工作台点击 Commit 完成最终提交。
                </div>
              </div>
            </div>
            <button
              className="btn btn-success-soft btn-sm"
              onClick={() => {
                onSwitchRole("support_agent");
                onReturnPlayground();
              }}
            >
              切回 Support 并返回 Commit
              <IconArrowRight size={13} />
            </button>
          </div>
        </div>
      )}

      {error && <div className="callout callout-red">{error}</div>}

      {/* 4 Compact KPI Cards with Status Dots — Figma Frame 3 */}
      <div className="grid-4">
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">待审批</span>
            <span className="kpi-dot amber" />
          </div>
          <div className="kpi-value">{counts.pending}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">已批准通过</span>
            <span className="kpi-dot green" />
          </div>
          <div className="kpi-value">{counts.approved}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">审批单总数</span>
            <span className="kpi-dot blue" />
          </div>
          <div className="kpi-value">{counts.total}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">已驳回</span>
            <span className="kpi-dot red" />
          </div>
          <div className="kpi-value">{counts.rejected}</div>
        </div>
      </div>

      {/* Master-Detail Split — Figma Frame 3 */}
      {filtered.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <div className="empty-icon">
              <IconCheckCircle size={20} />
            </div>
            <strong>当前暂无匹配的审批单</strong>
            <span className="muted">
              可在「执行工作台」载入「L2 大额退款审批流」并点击 Prepare 预检生成审批单
            </span>
            <button className="btn btn-primary btn-sm" onClick={onReturnPlayground}>
              前往执行工作台发起测试
            </button>
          </div>
        </div>
      ) : (
        <div className="grid-master-detail">
          {/* Left Queue Card */}
          <div className="card" style={{ marginBottom: 0 }}>
            <div className="card-header" style={{ marginBottom: 12 }}>
              <h3 className="card-title">审批队列</h3>
              <span className="muted tabular">{filtered.length} 条</span>
            </div>

            <div className="pill-bar" style={{ marginBottom: 14 }}>
              {STATUS_TABS.map((tab) => (
                <button
                  key={tab.value || "all"}
                  className={`filter-pill ${statusFilter === tab.value ? "active" : ""}`}
                  onClick={() => setStatusFilter(tab.value)}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="queue-list">
              {filtered.map((item) => {
                const isSelected = selected?.approval_id === item.approval_id;
                return (
                  <button
                    key={item.approval_id}
                    className={`queue-item ${isSelected ? "selected" : ""}`}
                    onClick={() => setSelectedId(item.approval_id)}
                  >
                    <div className="row-between" style={{ marginBottom: 5 }}>
                      <strong className="mono" style={{ fontSize: 13 }}>
                        {item.tool_name}
                      </strong>
                      <span className={`badge badge-${item.risk_level}`}>{item.risk_level}</span>
                    </div>
                    <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                      {item.impact_summary}
                    </div>
                    <div className="row-between" style={{ fontSize: 11.5 }}>
                      <span className="muted mono">{item.requester_id}</span>
                      <span
                        className={`badge ${
                          item.status === "APPROVED"
                            ? "badge-ok"
                            : item.status === "PENDING"
                              ? "badge-warn"
                              : "badge-err"
                        }`}
                      >
                        {item.status}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right Approval Detail Card — Figma Frame 3 */}
          {selected && (
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="card-header">
                <div>
                  <h3 className="card-title">审批详情 · {selected.approval_id}</h3>
                  <p className="card-subtitle mono">
                    {selected.tool_name} · v{selected.tool_version} · op: {selected.operation_id}
                  </p>
                </div>
                <span
                  className={`badge ${
                    selected.status === "APPROVED"
                      ? "badge-ok"
                      : selected.status === "PENDING"
                        ? "badge-warn"
                        : "badge-err"
                  }`}
                >
                  {selected.status}
                </span>
              </div>

              {/* Warm Amber Risk & Impact Callout — Figma Frame 3 */}
              <div className="callout callout-amber">
                <div style={{ fontSize: 11.5, fontWeight: 700, color: "#b45309", marginBottom: 4 }}>
                  高风险影响摘要 (Impact Summary · {selected.risk_level})
                </div>
                <div style={{ fontSize: 14, fontWeight: 700, color: "#0f172a", marginBottom: 4 }}>
                  {selected.impact_summary}
                </div>
                <div style={{ fontSize: 12, color: "#92400e" }}>
                  Commit 阶段将重新核验参数哈希（TOCTOU 防篡改），审批通过后仅对当前参数快照生效。
                </div>
              </div>

              {/* 3-Column Metadata Strip — Figma Frame 3 */}
              <div className="meta-strip-3">
                <div className="meta-box">
                  <div className="meta-box-label">申请人</div>
                  <div className="meta-box-val mono">{selected.requester_id}</div>
                </div>
                <div className="meta-box">
                  <div className="meta-box-label">要求审批角色</div>
                  <div className="meta-box-val mono">{selected.required_roles.join(", ")}</div>
                </div>
                <div className="meta-box">
                  <div className="meta-box-label">过期时间</div>
                  <div className="meta-box-val tabular">
                    {new Date(selected.expires_at).toLocaleString()}
                  </div>
                </div>
              </div>

              {/* Parameter Verification Table — Figma Frame 3 */}
              <div style={{ marginBottom: 16 }}>
                <div className="field-label" style={{ marginBottom: 8 }}>
                  <span>脱敏参数核验 (PII-Masked Arguments)</span>
                </div>
                <div
                  style={{
                    border: "1px solid var(--border)",
                    borderRadius: 10,
                    overflow: "hidden",
                  }}
                >
                  <table>
                    <tbody>
                      {Object.entries(selected.arguments_summary).map(([k, v]) => {
                        const isMoney = k.includes("amount") || k.includes("price");
                        return (
                          <tr key={k}>
                            <td className="muted mono" style={{ width: "32%" }}>
                              {k}
                            </td>
                            <td className="mono" style={{ fontWeight: 600 }}>
                              {typeof v === "object" ? JSON.stringify(v) : String(v)}
                            </td>
                            <td style={{ textAlign: "right", width: 92 }}>
                              <span className={`badge ${isMoney ? "badge-warn" : "badge-ok"}`}>
                                {isMoney ? "高风险项" : "已核验"}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Comment & Decision Bar — Figma Frame 3 */}
              {selected.status === "PENDING" ? (
                <>
                  <div className="field" style={{ marginBottom: 14 }}>
                    <label className="field-label">审批备注</label>
                    <textarea
                      rows={2}
                      style={{ background: "var(--surface-subtle)" }}
                      placeholder="填写审批核验意见（选填）..."
                      value={comments[selected.approval_id] ?? ""}
                      onChange={(e) =>
                        setComments((prev) => ({
                          ...prev,
                          [selected.approval_id]: e.target.value,
                        }))
                      }
                    />
                  </div>

                  <div
                    className="row-between"
                    style={{ paddingTop: 12, borderTop: "1px solid var(--border)" }}
                  >
                    <span className="muted">
                      当前审批人：<code>{identity.userId}</code>
                    </span>
                    <div className="row" style={{ gap: 8 }}>
                      <button
                        className="btn btn-danger-soft"
                        onClick={() => void handleDecision(selected.approval_id, "REJECT")}
                      >
                        <IconX size={14} />
                        拒绝
                      </button>
                      <button
                        className="btn btn-primary"
                        onClick={() => void handleDecision(selected.approval_id, "APPROVE")}
                      >
                        <IconCheck size={14} />
                        批准并签发凭证
                      </button>
                    </div>
                  </div>
                </>
              ) : (
                <div
                  className="row-between muted"
                  style={{ paddingTop: 12, borderTop: "1px solid var(--border)" }}
                >
                  <span>
                    审批人：<code>{selected.approver_id || "-"}</code> · 备注：
                    {selected.decision_comment || "已完结"}
                  </span>
                  {selected.decided_at && (
                    <span className="tabular">{new Date(selected.decided_at).toLocaleString()}</span>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
