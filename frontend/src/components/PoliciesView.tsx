import { FormEvent, useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { IdentityContext, PolicyRule } from "../types";

interface Props {
  identity: IdentityContext;
}

export function PoliciesView({ identity }: Props) {
  const [policies, setPolicies] = useState<PolicyRule[]>([]);
  const [role, setRole] = useState("support_agent");
  const [toolPattern, setToolPattern] = useState("mail.send_external_email");
  const [effect, setEffect] = useState<"ALLOW" | "DENY">("DENY");
  const [description, setDescription] = useState("控制台新增策略规则");
  const [msg, setMsg] = useState<string | null>(null);

  const loadPolicies = async () => {
    const res = await apiClient.listPolicies(identity);
    if (res.ok) setPolicies(res.data);
  };

  useEffect(() => {
    void loadPolicies();
  }, [identity]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    const res = await apiClient.createPolicy(identity, {
      tenant_id: identity.tenantId,
      role,
      tool_pattern: toolPattern,
      effect,
      description,
    });
    if (res.ok) {
      setMsg(`已新增策略：${role} ${effect} ${toolPattern}`);
      await loadPolicies();
    }
  };

  return (
    <div>
      <div className="card">
        <h2>新增策略规则 (Default Deny · Explicit DENY 优先)</h2>
        {msg && <div className="alert alert-info">{msg}</div>}
        <form onSubmit={(e) => void handleSubmit(e)} className="row">
          <input value={role} onChange={(e) => setRole(e.target.value)} placeholder="角色 (如 support_agent)" />
          <input
            value={toolPattern}
            onChange={(e) => setToolPattern(e.target.value)}
            placeholder="工具模式 (如 order.*)"
          />
          <select value={effect} onChange={(e) => setEffect(e.target.value as "ALLOW" | "DENY")}>
            <option value="ALLOW">ALLOW</option>
            <option value="DENY">DENY</option>
          </select>
          <input
            style={{ flex: 1 }}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="规则说明"
          />
          <button type="submit" className="btn btn-primary">
            添加策略
          </button>
        </form>
      </div>

      <div className="card">
        <h3>当前租户策略列表 ({identity.tenantId})</h3>
        <table>
          <thead>
            <tr>
              <th>角色</th>
              <th>工具匹配模式</th>
              <th>决策效果</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            {policies.map((rule) => (
              <tr key={rule.id}>
                <td>
                  <code>{rule.role}</code>
                </td>
                <td>
                  <code>{rule.tool_pattern}</code>
                </td>
                <td>
                  <span className={`badge ${rule.effect === "ALLOW" ? "badge-ok" : "badge-err"}`}>
                    {rule.effect}
                  </span>
                </td>
                <td className="muted">{rule.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
