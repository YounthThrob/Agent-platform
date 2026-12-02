import { useEffect, useMemo, useState } from "react";
import type { NotifyFn } from "../App";
import { apiClient } from "../api/client";
import type { IdentityContext, PolicyRule, ToolDefinition, ToolStatus } from "../types";
import {
  IconArrowRight,
  IconBoxes,
  IconCopy,
  IconLock,
  IconRefresh,
  IconSearch,
} from "./Icons";

interface Props {
  identity: IdentityContext;
  onDebugInPlayground: (toolName: string) => void;
  onNavigatePolicies: () => void;
  notify: NotifyFn;
}

const DOMAIN_OPTIONS = [
  { value: "", label: "全部业务域" },
  { value: "kb", label: "知识库 (kb)" },
  { value: "order", label: "订单 (order)" },
  { value: "crm", label: "CRM (crm)" },
  { value: "ticket", label: "工单 (ticket)" },
  { value: "mail", label: "邮件 (mail)" },
  { value: "approval", label: "审批 (approval)" },
];

const RISK_CHIPS = [
  { value: "", label: "全部" },
  { value: "L0", label: "L0" },
  { value: "L1", label: "L1" },
  { value: "L2", label: "L2" },
  { value: "L3", label: "L3" },
];

function matchPattern(pattern: string, toolName: string): boolean {
  if (pattern === "*" || pattern === toolName) return true;
  if (pattern.endsWith(".*")) {
    return toolName.startsWith(pattern.slice(0, -1));
  }
  return false;
}

export function ToolsView({ identity, onDebugInPlayground, onNavigatePolicies, notify }: Props) {
  const [tools, setTools] = useState<ToolDefinition[]>([]);
  const [policies, setPolicies] = useState<PolicyRule[]>([]);
  const [domain, setDomain] = useState("");
  const [riskLevel, setRiskLevel] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    setError(null);
    try {
      const [tRes, pRes] = await Promise.all([
        apiClient.listTools(identity, {
          domain: domain || undefined,
          risk_level: riskLevel || undefined,
        }),
        apiClient.listPolicies(identity),
      ]);
      if (tRes.ok) setTools(tRes.data);
      else setError(`加载工具列表失败 (HTTP ${tRes.status})`);
      if (pRes.ok) setPolicies(pRes.data);
    } catch (e) {
      setError(`无法连接后端服务: ${String(e)}`);
    }
  };

  useEffect(() => {
    void loadAll();
  }, [identity, domain, riskLevel]);

  const filteredTools = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tools.filter((t) => {
      if (statusFilter && t.status !== statusFilter) return false;
      if (!q) return true;
      return (
        t.name.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q) ||
        t.domain.toLowerCase().includes(q)
      );
    });
  }, [tools, search, statusFilter]);

  const selected = useMemo(() => {
    if (filteredTools.length === 0) return null;
    return filteredTools.find((t) => t.id === selectedId) ?? filteredTools[0];
  }, [filteredTools, selectedId]);

  const matchedPolicies = useMemo(() => {
    if (!selected) return [];
    return policies.filter((p) => matchPattern(p.tool_pattern, selected.name));
  }, [policies, selected]);

  const toggleStatus = async (tool: ToolDefinition) => {
    const next: ToolStatus = tool.status === "ACTIVE" ? "DISABLED" : "ACTIVE";
    const res = await apiClient.updateToolStatus(identity, tool.id, next);
    if (res.ok) {
      notify(
        next === "ACTIVE" ? "success" : "warning",
        `工具已${next === "ACTIVE" ? "启用" : "禁用"}`,
        `${tool.name} → ${next}`
      );
      await loadAll();
    } else {
      notify("error", "更新工具状态失败", `HTTP ${res.status}`);
    }
  };

  const copySchema = async (tool: ToolDefinition) => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(tool.input_schema, null, 2));
      notify("success", "已复制 JSON Schema", tool.name);
    } catch {
      notify("error", "复制失败");
    }
  };

  return (
    <div>
      {/* Page Header — Figma Frame 4 */}
      <div className="page-header">
        <div>
          <h2>工具与策略</h2>
          <p>统一纳管企业核心业务域工具契约、L0–L3 风险分级与关联策略规则</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-sm" onClick={() => void loadAll()}>
            <IconRefresh size={13} />
            刷新
          </button>
          <button className="btn btn-primary btn-sm" onClick={onNavigatePolicies}>
            <IconLock size={13} />
            管理策略规则
          </button>
        </div>
      </div>

      {/* Filter Bar — Figma Frame 4 */}
      <div className="stack" style={{ gap: 10, marginBottom: 16 }}>
        <div className="row" style={{ gap: 10 }}>
          <select value={domain} onChange={(e) => setDomain(e.target.value)}>
            {DOMAIN_OPTIONS.map((opt) => (
              <option key={opt.value || "all"} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">全部状态</option>
            <option value="ACTIVE">已启用 (ACTIVE)</option>
            <option value="DISABLED">已禁用 (DISABLED)</option>
          </select>
        </div>

        <div className="row-between">
          <div className="row" style={{ gap: 8 }}>
            <div className="search-box">
              <IconSearch size={14} />
              <input
                placeholder="搜索工具名称、描述或域..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div className="pill-bar">
              {RISK_CHIPS.map((opt) => (
                <button
                  key={opt.value || "all"}
                  className={`filter-pill ${riskLevel === opt.value ? "active" : ""}`}
                  onClick={() => setRiskLevel(opt.value)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
          <span className="badge badge-primary tabular">共 {filteredTools.length} 个工具</span>
        </div>
      </div>

      {error && <div className="callout callout-red">{error}</div>}

      {/* Master-Detail Table + Inline Inspector — Figma Frame 4 */}
      {filteredTools.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <div className="empty-icon">
              <IconBoxes size={18} />
            </div>
            <strong>未找到匹配的工具</strong>
            <span className="muted">请尝试调整业务域、风险等级或搜索关键词</span>
          </div>
        </div>
      ) : (
        <div className="grid-table-inspector">
          {/* Left Table Card */}
          <div className="card card-flush" style={{ marginBottom: 0 }}>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>工具名称</th>
                    <th>业务域</th>
                    <th>风险</th>
                    <th>属性</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTools.map((tool) => {
                    const isSelected = selected?.id === tool.id;
                    return (
                      <tr
                        key={tool.id}
                        className={`clickable ${isSelected ? "selected-row" : ""}`}
                        onClick={() => setSelectedId(tool.id)}
                      >
                        <td>
                          <div className="mono" style={{ fontWeight: 700, fontSize: 13 }}>
                            {tool.name}
                          </div>
                          <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>
                            {tool.description}
                          </div>
                        </td>
                        <td>
                          <span className="badge badge-muted">{tool.domain}</span>
                        </td>
                        <td>
                          <span className={`badge badge-${tool.risk_level}`}>{tool.risk_level}</span>
                        </td>
                        <td className="muted" style={{ fontSize: 12 }}>
                          {tool.supports_prepare ? "3-Phase" : tool.is_read_only ? "只读" : "幂等写"}
                        </td>
                        <td>
                          <span
                            className={`badge ${
                              tool.status === "ACTIVE" ? "badge-ok" : "badge-muted"
                            }`}
                          >
                            {tool.status === "ACTIVE" ? "已启用" : "已禁用"}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Right Inline Tool Inspector — Figma Frame 4 */}
          {selected && (
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="row-between" style={{ marginBottom: 10 }}>
                <span className={`badge badge-${selected.risk_level}`}>
                  {selected.risk_level} ·{" "}
                  {selected.risk_level === "L0"
                    ? "只读安全"
                    : selected.risk_level === "L1"
                      ? "幂等写入"
                      : selected.risk_level === "L2"
                        ? "需审批写"
                        : "高危不可逆"}
                </span>
                <div className="row" style={{ gap: 8 }}>
                  <span className="muted" style={{ fontSize: 12 }}>
                    {selected.status === "ACTIVE" ? "已启用" : "已禁用"}
                  </span>
                  <button
                    type="button"
                    className={`switch ${selected.status === "ACTIVE" ? "on" : ""}`}
                    onClick={() => void toggleStatus(selected)}
                    aria-label={`切换 ${selected.name} 状态`}
                  >
                    <span className="switch-thumb" />
                  </button>
                </div>
              </div>

              <h3 className="mono" style={{ margin: "0 0 4px", fontSize: 16 }}>
                {selected.name}
              </h3>
              <p className="muted" style={{ margin: 0 }}>
                {selected.description}
              </p>

              <div className="inspector-kv-list">
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">业务域</span>
                  <span className="inspector-kv-val">{selected.domain}</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">版本</span>
                  <span className="inspector-kv-val mono">v{selected.version}</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">默认超时</span>
                  <span className="inspector-kv-val tabular">{selected.default_timeout_ms} ms</span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">事务与补偿</span>
                  <span className="inspector-kv-val">
                    {selected.supports_prepare ? "3-Phase 预检" : "单阶段"} ·{" "}
                    {selected.is_read_only
                      ? "无副作用"
                      : selected.is_compensatable
                        ? "可逆向补偿"
                        : "不可逆"}
                  </span>
                </div>
                <div className="inspector-kv-row">
                  <span className="inspector-kv-key">负责团队</span>
                  <span className="inspector-kv-val">{selected.owner_team || "-"}</span>
                </div>
              </div>

              {/* Dark Navy Schema JSON Block — Figma Frame 4 */}
              <div style={{ marginBottom: 16 }}>
                <div className="field-label" style={{ marginBottom: 6 }}>
                  <span>输入参数 Schema</span>
                  <button className="link-btn" onClick={() => void copySchema(selected)}>
                    <IconCopy size={12} />
                    复制
                  </button>
                </div>
                <pre className="code-block" style={{ maxHeight: 190 }}>
                  {JSON.stringify(selected.input_schema, null, 2)}
                </pre>
              </div>

              {/* Linked Policy Rules — Figma Frame 4 */}
              <div style={{ marginBottom: 16 }}>
                <div className="field-label" style={{ marginBottom: 8 }}>
                  <span>关联策略规则 ({matchedPolicies.length})</span>
                  <button className="link-btn" onClick={onNavigatePolicies}>
                    配置策略
                  </button>
                </div>
                {matchedPolicies.length === 0 ? (
                  <div className="muted" style={{ fontSize: 12 }}>
                    无显式匹配规则，默认执行 Default Deny
                  </div>
                ) : (
                  <div className="stack" style={{ gap: 7 }}>
                    {matchedPolicies.slice(0, 5).map((rule) => (
                      <div key={rule.id} className="row-between" style={{ fontSize: 12.5 }}>
                        <span className="mono" style={{ fontWeight: 600 }}>
                          {rule.role}
                        </span>
                        <div className="row" style={{ gap: 5 }}>
                          {rule.max_risk_level && (
                            <span className={`badge badge-${rule.max_risk_level}`}>
                              ≤ {rule.max_risk_level}
                            </span>
                          )}
                          <span
                            className={`badge ${
                              rule.effect === "ALLOW" ? "badge-ok" : "badge-err"
                            }`}
                          >
                            {rule.effect}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <button
                className="btn btn-primary"
                style={{ width: "100%" }}
                onClick={() => onDebugInPlayground(selected.name)}
              >
                在执行工作台调试此工具
                <IconArrowRight size={14} />
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
