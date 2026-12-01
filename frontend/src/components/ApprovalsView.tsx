import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { ApprovalRecord, IdentityContext } from "../types";

interface Props {
  identity: IdentityContext;
  onReturnPlayground: () => void;
}

export function ApprovalsView({ identity, onReturnPlayground }: Props) {
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [feedback, setFeedback] = useState<{ type: "info" | "err"; text: string } | null>(null);

  const loadApprovals = async () => {
    try {
      const res = await apiClient.listApprovals(identity, statusFilter || undefined);
      if (res.ok) setApprovals(res.data);
    } catch (e) {
      setFeedback({ type: "err", text: `加载审批单失败: ${String(e)}` });
    }
  };

  useEffect(() => {
    void loadApprovals();
  }, [identity, statusFilter]);

  const handleDecision = async (approvalId: string, decision: "APPROVE" | "REJECT") => {
    setFeedback(null);
    const res = await apiClient.decideApproval(
      identity,
      approvalId,
      decision,
      decision === "APPROVE" ? "控制台审批通过" : "控制台审批驳回"
    );
    if (res.ok) {
      setFeedback({
        type: "info",
        text: `审批单 ${approvalId} 已${decision === "APPROVE" ? "批准" : "驳回"}，可返回 Playground 继续 Commit。`,
      });
      await loadApprovals();
    } else {
      const detail = (res.data as { detail?: { error_code?: string; message?: string } }).detail;
      setFeedback({
        type: "err",
        text: `操作被拦截 (HTTP ${res.status}): ${detail?.error_code ?? ""} ${detail?.message ?? ""}`,
      });
    }
  };

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <div>
          <h2 style={{ marginBottom: 4 }}>高风险审批工作台 (Approval Service)</h2>
          <span className="muted">
            请切换顶部角色为 <code>manager</code> 或 <code>admin</code> 执行审批（普通发起人禁止自审）
          </span>
        </div>
        <div className="row">
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">全部状态</option>
            <option value="PENDING">待审批 (PENDING)</option>
            <option value="APPROVED">已批准 (APPROVED)</option>
            <option value="REJECTED">已驳回 (REJECTED)</option>
            <option value="EXPIRED">已过期 (EXPIRED)</option>
          </select>
          <button className="btn" onClick={() => void loadApprovals()}>
            刷新
          </button>
          <button className="btn btn-primary" onClick={onReturnPlayground}>
            返回 Playground
          </button>
        </div>
      </div>

      {feedback && <div className={`alert alert-${feedback.type}`}>{feedback.text}</div>}

      {approvals.length === 0 ? (
        <p className="muted">当前租户暂无审批单。可在 Playground 对 order.create_refund（金额 &gt; 200）执行 Prepare 生成审批单。</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>审批单 / 工具</th>
              <th>发起人 &amp; 要求角色</th>
              <th>影响摘要与脱敏参数</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {approvals.map((item) => (
              <tr key={item.approval_id}>
                <td>
                  <strong>{item.tool_name}</strong>
                  <div className="muted">
                    <code>{item.approval_id}</code>
                  </div>
                </td>
                <td>
                  <div>发起人：{item.requester_id}</div>
                  <div className="muted">要求：{item.required_roles.join(", ")}</div>
                </td>
                <td>
                  <div>{item.impact_summary}</div>
                  <pre style={{ maxWidth: 360 }}>{JSON.stringify(item.arguments_summary, null, 2)}</pre>
                </td>
                <td style={{ whiteSpace: "nowrap" }}>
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
                  {item.approver_id && <div className="muted">审批人：{item.approver_id}</div>}
                </td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {item.status === "PENDING" ? (
                    <div className="row" style={{ gap: 6 }}>
                      <button
                        className="btn btn-success"
                        onClick={() => void handleDecision(item.approval_id, "APPROVE")}
                      >
                        批准
                      </button>
                      <button
                        className="btn btn-danger"
                        onClick={() => void handleDecision(item.approval_id, "REJECT")}
                      >
                        驳回
                      </button>
                    </div>
                  ) : (
                    <span className="muted">{item.decision_comment || "已完结"}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
