import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { AuditLogItem, IdentityContext } from "../types";

interface Props {
  identity: IdentityContext;
}

export function AuditView({ identity }: Props) {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [toolFilter, setToolFilter] = useState("");
  const [decisionFilter, setDecisionFilter] = useState("");

  const loadLogs = async () => {
    const res = await apiClient.listAuditLogs(identity, {
      tool_name: toolFilter || undefined,
      policy_decision: decisionFilter || undefined,
    });
    if (res.ok) {
      setLogs(res.data.items);
      setTotal(res.data.total);
    }
  };

  useEffect(() => {
    void loadLogs();
  }, [identity, toolFilter, decisionFilter]);

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <div>
          <h2 style={{ marginBottom: 4 }}>审计轨迹中心 (Audit Log)</h2>
          <span className="muted">
            租户 <code>{identity.tenantId}</code> 共 {total} 条不可篡改审计记录（所有 PII 已自动脱敏）
          </span>
        </div>
        <div className="row">
          <input
            placeholder="按工具名筛选 (如 order.get_detail)"
            value={toolFilter}
            onChange={(e) => setToolFilter(e.target.value)}
          />
          <select value={decisionFilter} onChange={(e) => setDecisionFilter(e.target.value)}>
            <option value="">全部策略决策</option>
            <option value="ALLOW">ALLOW</option>
            <option value="DENY">DENY</option>
            <option value="REQUIRE_CONFIRM">REQUIRE_CONFIRM</option>
            <option value="REQUIRE_APPROVAL">REQUIRE_APPROVAL</option>
            <option value="ALLOW_WITH_CONFIRM">ALLOW_WITH_CONFIRM</option>
            <option value="ALLOW_WITH_APPROVAL">ALLOW_WITH_APPROVAL</option>
          </select>
          <button className="btn" onClick={() => void loadLogs()}>
            刷新
          </button>
        </div>
      </div>

      <table>
        <thead>
          <tr>
            <th>时间 / 操作 ID</th>
            <th>调用方</th>
            <th>工具与风险</th>
            <th>策略决策 &amp; 状态</th>
            <th>脱敏参数摘要 (args_summary)</th>
            <th>耗时 / 重试</th>
          </tr>
        </thead>
        <tbody>
          {logs.map((item) => (
            <tr key={item.audit_id}>
              <td>
                <div>{new Date(item.created_at).toLocaleString()}</div>
                <div className="muted">
                  <code>{item.operation_id}</code>
                </div>
              </td>
              <td>
                <div>{item.user_id}</div>
                <div className="muted">{item.roles.join(", ")}</div>
              </td>
              <td>
                <strong>{item.tool_name}</strong>
                <div>
                  <span className={`badge badge-${item.risk_level}`}>{item.risk_level}</span>
                </div>
              </td>
              <td>
                <div className="row" style={{ gap: 4 }}>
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
                  <span className={`badge ${item.result_status === "succeeded" ? "badge-ok" : "badge-muted"}`}>
                    {item.result_status}
                  </span>
                </div>
                {item.error_code && (
                  <div className="muted" style={{ color: "#fca5a5" }}>
                    {item.error_code}
                  </div>
                )}
              </td>
              <td>
                <pre style={{ margin: 0, maxWidth: 340 }}>
                  {JSON.stringify(item.args_summary, null, 2)}
                </pre>
              </td>
              <td>
                <div>{item.latency_ms} ms</div>
                <div className="muted">retry: {item.retry_count}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
