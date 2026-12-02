import { type FormEvent, useEffect, useMemo, useState } from "react";
import type { NotifyFn } from "../App";
import { apiClient } from "../api/client";
import type { IdentityContext, PolicyRule, RiskLevel } from "../types";
import { IconLock, IconPlus, IconRefresh, IconShield } from "./Icons";

interface Props {
  identity: IdentityContext;
  notify: NotifyFn;
}

const PATTERN_PRESETS = ["order.*", "crm.*", "ticket.*", "mail.send_external_email", "*"];

export function PoliciesView({ identity, notify }: Props) {
  const [policies, setPolicies] = useState<PolicyRule[]>([]);
  const [role, setRole] = useState("support_agent");
  const [toolPattern, setToolPattern] = useState("mail.send_external_email");
  const [effect, setEffect] = useState<"ALLOW" | "DENY">("DENY");
  const [maxRiskLevel, setMaxRiskLevel] = useState<string>("");
  const [description, setDescription] = useState("控制台新增策略规则");
  const [effectFilter, setEffectFilter] = useState<"" | "ALLOW" | "DENY">("");
  const [submitting, setSubmitting] = useState(false);

  const loadPolicies = async () => {
    const res = await apiClient.listPolicies(identity);
    if (res.ok) setPolicies(res.data);
  };

  useEffect(() => {
    void loadPolicies();
  }, [identity]);

  const filteredPolicies = useMemo(() => {
    if (!effectFilter) return policies;
    return policies.filter((p) => p.effect === effectFilter);
  }, [policies, effectFilter]);

  const counts = useMemo(
    () => ({
      total: policies.length,
      allow: policies.filter((p) => p.effect === "ALLOW").length,
      deny: policies.filter((p) => p.effect === "DENY").length,
      riskBounded: policies.filter((p) => p.max_risk_level !== null).length,
    }),
    [policies]
  );

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!role.trim() || !toolPattern.trim()) {
      notify("warning", "请填写完整规则", "角色与工具匹配模式不能为空");
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiClient.createPolicy(identity, {
        tenant_id: identity.tenantId,
        role: role.trim(),
        tool_pattern: toolPattern.trim(),
        effect,
        max_risk_level: (maxRiskLevel || null) as RiskLevel | null,
        description: description.trim() || "控制台新增策略规则",
      });
      if (res.ok) {
        notify("success", "策略规则已生效", `${role} · ${effect} · ${toolPattern}`);
        await loadPolicies();
      } else {
        notify("error", "创建策略失败", `HTTP ${res.status}`);
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      {/* Page Header — Figma Style */}
      <div className="page-header">
        <div>
          <h2>策略中心</h2>
          <p>Zero-Trust 零信任权限控制 · Default Deny 默认拒绝与 Explicit DENY 最高优先</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-sm" onClick={() => void loadPolicies()}>
            <IconRefresh size={13} />
            刷新策略
          </button>
        </div>
      </div>

      {/* 4 Compact KPI Cards */}
      <div className="grid-4">
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">生效规则总数</span>
            <span className="kpi-dot blue" />
          </div>
          <div className="kpi-value">{counts.total}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">ALLOW 允许规则</span>
            <span className="kpi-dot green" />
          </div>
          <div className="kpi-value">{counts.allow}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">DENY 显式拒绝</span>
            <span className="kpi-dot red" />
          </div>
          <div className="kpi-value">{counts.deny}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-label">含风险上限约束</span>
            <span className="kpi-dot amber" />
          </div>
          <div className="kpi-value">{counts.riskBounded}</div>
        </div>
      </div>

      {/* Zero-Trust Evaluation Order Callout */}
      <div className="callout callout-indigo">
        <div className="row-between">
          <div className="row" style={{ gap: 8 }}>
            <IconShield size={16} />
            <strong>决策链路优先级：</strong>
            <span className="mono" style={{ fontSize: 12 }}>
              1. Default Deny → 2. Explicit DENY → 3. ALLOW 匹配 → 4. L2/L3 审批闸门
            </span>
          </div>
          <span className="badge badge-primary">租户：{identity.tenantId}</span>
        </div>
      </div>

      {/* Rule Builder Card */}
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">新增策略规则</h3>
            <p className="card-subtitle">实时写入当前租户策略表，立即作用于工具发现裁剪与执行拦截</p>
          </div>
          <div className="segmented">
            <button
              type="button"
              className={`segmented-item ${effect === "ALLOW" ? "active" : ""}`}
              onClick={() => setEffect("ALLOW")}
            >
              ALLOW 允许
            </button>
            <button
              type="button"
              className={`segmented-item ${effect === "DENY" ? "active" : ""}`}
              onClick={() => setEffect("DENY")}
            >
              DENY 显式拒绝
            </button>
          </div>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="stack">
          <div className="row" style={{ alignItems: "flex-end" }}>
            <div className="field" style={{ width: 180 }}>
              <label className="field-label">目标角色 (Role)</label>
              <input
                value={role}
                onChange={(e) => setRole(e.target.value)}
                placeholder="如 support_agent"
                list="role-presets"
              />
              <datalist id="role-presets">
                <option value="support_agent" />
                <option value="sales_rep" />
                <option value="manager" />
                <option value="admin" />
              </datalist>
            </div>

            <div className="field" style={{ width: 230 }}>
              <label className="field-label">工具匹配模式 (Pattern)</label>
              <input
                className="mono"
                value={toolPattern}
                onChange={(e) => setToolPattern(e.target.value)}
                placeholder="如 order.* 或 *"
              />
            </div>

            <div className="field" style={{ width: 140 }}>
              <label className="field-label">最高风险上限</label>
              <select value={maxRiskLevel} onChange={(e) => setMaxRiskLevel(e.target.value)}>
                <option value="">不限制</option>
                <option value="L0">L0</option>
                <option value="L1">L1</option>
                <option value="L2">L2</option>
                <option value="L3">L3</option>
              </select>
            </div>

            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label className="field-label">规则说明</label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="输入策略业务依据..."
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={submitting}>
              <IconPlus size={14} />
              添加策略
            </button>
          </div>

          <div className="row" style={{ gap: 6 }}>
            <span className="muted">常用模式快填：</span>
            {PATTERN_PRESETS.map((pat) => (
              <button
                key={pat}
                type="button"
                className="filter-pill mono"
                onClick={() => setToolPattern(pat)}
              >
                {pat}
              </button>
            ))}
          </div>
        </form>
      </div>

      {/* Policy Table Card */}
      <div className="card card-flush">
        <div className="card-header card-header-padded">
          <div>
            <h3 className="card-title">当前租户策略列表 ({identity.tenantId})</h3>
            <p className="card-subtitle tabular">
              共 {counts.total} 条规则 · ALLOW {counts.allow} · DENY {counts.deny}
            </p>
          </div>
          <div className="pill-bar">
            <button
              className={`filter-pill ${effectFilter === "" ? "active" : ""}`}
              onClick={() => setEffectFilter("")}
            >
              全部 ({counts.total})
            </button>
            <button
              className={`filter-pill ${effectFilter === "ALLOW" ? "active" : ""}`}
              onClick={() => setEffectFilter("ALLOW")}
            >
              ALLOW ({counts.allow})
            </button>
            <button
              className={`filter-pill ${effectFilter === "DENY" ? "active" : ""}`}
              onClick={() => setEffectFilter("DENY")}
            >
              DENY ({counts.deny})
            </button>
          </div>
        </div>

        {filteredPolicies.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <IconLock size={18} />
            </div>
            <strong>暂无匹配的策略规则</strong>
            <span className="muted">默认执行 Default Deny，所有未显式授权的工具将被拦截</span>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>角色 (Role)</th>
                  <th>工具匹配模式</th>
                  <th>决策效果</th>
                  <th>风险上限</th>
                  <th>规则说明</th>
                </tr>
              </thead>
              <tbody>
                {filteredPolicies.map((rule) => (
                  <tr key={rule.id}>
                    <td>
                      <code>{rule.role}</code>
                    </td>
                    <td>
                      <code style={{ fontWeight: 600 }}>{rule.tool_pattern}</code>
                    </td>
                    <td>
                      <span className={`badge ${rule.effect === "ALLOW" ? "badge-ok" : "badge-err"}`}>
                        {rule.effect}
                      </span>
                    </td>
                    <td>
                      {rule.max_risk_level ? (
                        <span className={`badge badge-${rule.max_risk_level}`}>
                          ≤ {rule.max_risk_level}
                        </span>
                      ) : (
                        <span className="muted">不限</span>
                      )}
                    </td>
                    <td className="muted">{rule.description}</td>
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
