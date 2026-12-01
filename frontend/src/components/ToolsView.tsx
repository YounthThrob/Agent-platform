import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { IdentityContext, ToolDefinition, ToolStatus } from "../types";

interface Props {
  identity: IdentityContext;
}

export function ToolsView({ identity }: Props) {
  const [tools, setTools] = useState<ToolDefinition[]>([]);
  const [domain, setDomain] = useState("");
  const [riskLevel, setRiskLevel] = useState("");
  const [selected, setSelected] = useState<ToolDefinition | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadTools = async () => {
    setError(null);
    try {
      const res = await apiClient.listTools(identity, {
        domain: domain || undefined,
        risk_level: riskLevel || undefined,
      });
      if (res.ok) {
        setTools(res.data);
      } else {
        setError(`加载工具列表失败 (HTTP ${res.status})`);
      }
    } catch (e) {
      setError(`无法连接后端服务: ${String(e)}`);
    }
  };

  useEffect(() => {
    void loadTools();
  }, [identity, domain, riskLevel]);

  const toggleStatus = async (tool: ToolDefinition) => {
    const next: ToolStatus = tool.status === "ACTIVE" ? "DISABLED" : "ACTIVE";
    await apiClient.updateToolStatus(identity, tool.id, next);
    await loadTools();
  };

  return (
    <div>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
          <div>
            <h2 style={{ marginBottom: 4 }}>工具注册中心 (Tool Registry)</h2>
            <span className="muted">统一纳管 6 大业务域工具元数据、JSON Schema、版本与 L0–L3 风险等级</span>
          </div>
          <div className="row">
            <select value={domain} onChange={(e) => setDomain(e.target.value)}>
              <option value="">全部业务域</option>
              <option value="kb">知识库 (kb)</option>
              <option value="order">订单 (order)</option>
              <option value="crm">CRM (crm)</option>
              <option value="ticket">工单 (ticket)</option>
              <option value="mail">邮件 (mail)</option>
              <option value="approval">审批 (approval)</option>
            </select>
            <select value={riskLevel} onChange={(e) => setRiskLevel(e.target.value)}>
              <option value="">全部风险等级</option>
              <option value="L0">L0 只读公开</option>
              <option value="L1">L1 只读敏感 / 低风险写</option>
              <option value="L2">L2 高风险可补偿写</option>
              <option value="L3">L3 高风险不可逆写</option>
            </select>
            <button className="btn" onClick={() => void loadTools()}>
              刷新
            </button>
          </div>
        </div>

        {error && <div className="alert alert-err">{error}</div>}

        <table>
          <thead>
            <tr>
              <th>工具名称</th>
              <th>版本</th>
              <th>风险等级</th>
              <th>类型与治理属性</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {tools.map((tool) => (
              <tr key={tool.id}>
                <td>
                  <strong>{tool.name}</strong>
                  <div className="muted">{tool.description}</div>
                </td>
                <td>
                  <code>v{tool.version}</code>
                </td>
                <td>
                  <span className={`badge badge-${tool.risk_level}`}>{tool.risk_level}</span>
                </td>
                <td>
                  <div className="row" style={{ gap: 6 }}>
                    <span className="badge badge-muted">{tool.is_read_only ? "只读" : "写操作"}</span>
                    {tool.supports_prepare && <span className="badge badge-warn">3-Phase</span>}
                    {!tool.is_read_only && (
                      <span className={`badge ${tool.is_compensatable ? "badge-ok" : "badge-err"}`}>
                        {tool.is_compensatable ? "可补偿" : "不可逆"}
                      </span>
                    )}
                  </div>
                </td>
                <td>
                  <span className={`badge ${tool.status === "ACTIVE" ? "badge-ok" : "badge-muted"}`}>
                    {tool.status}
                  </span>
                </td>
                <td>
                  <div className="row" style={{ gap: 6 }}>
                    <button className="btn" onClick={() => setSelected(tool)}>
                      Schema
                    </button>
                    <button
                      className={`btn ${tool.status === "ACTIVE" ? "btn-danger" : "btn-success"}`}
                      onClick={() => void toggleStatus(tool)}
                    >
                      {tool.status === "ACTIVE" ? "禁用" : "启用"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {selected && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3>
              Schema 详情：<code>{selected.name}</code> (v{selected.version})
            </h3>
            <button className="btn" onClick={() => setSelected(null)}>
              关闭
            </button>
          </div>
          <pre>{JSON.stringify(selected.input_schema, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
