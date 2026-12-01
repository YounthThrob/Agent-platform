import { useState } from "react";
import { ApprovalsView } from "./components/ApprovalsView";
import { AuditView } from "./components/AuditView";
import { EvaluationView } from "./components/EvaluationView";
import { PlaygroundView } from "./components/PlaygroundView";
import { PoliciesView } from "./components/PoliciesView";
import { ToolsView } from "./components/ToolsView";
import type { IdentityContext, PendingFlowState } from "./types";

type TabId = "playground" | "tools" | "approvals" | "policies" | "audit" | "evaluation";

const PRESET_IDENTITIES: IdentityContext[] = [
  {
    tenantId: "tenant_demo",
    userId: "u_support_01",
    roles: "support_agent",
    label: "客服坐席 (support_agent)",
  },
  {
    tenantId: "tenant_demo",
    userId: "u_sales_01",
    roles: "sales_rep",
    label: "销售代表 (sales_rep)",
  },
  {
    tenantId: "tenant_demo",
    userId: "u_manager_01",
    roles: "manager",
    label: "业务主管 (manager)",
  },
  {
    tenantId: "tenant_demo",
    userId: "u_admin_01",
    roles: "admin",
    label: "平台管理员 (admin)",
  },
  {
    tenantId: "tenant_other",
    userId: "u_other_01",
    roles: "admin",
    label: "外部租户 (tenant_other)",
  },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>("playground");
  const [identityIdx, setIdentityIdx] = useState<number>(0);
  const [pendingFlow, setPendingFlow] = useState<PendingFlowState | null>(null);

  const identity = PRESET_IDENTITIES[identityIdx];

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <h1>ATEP Console</h1>
          <p>Agent 工具执行与治理平台</p>
        </div>

        <button
          className={`nav-btn ${activeTab === "playground" ? "active" : ""}`}
          onClick={() => setActiveTab("playground")}
        >
          <span>在线 Playground</span>
          {pendingFlow && <span className="badge badge-warn">待提交</span>}
        </button>
        <button
          className={`nav-btn ${activeTab === "tools" ? "active" : ""}`}
          onClick={() => setActiveTab("tools")}
        >
          <span>工具中心 Registry</span>
        </button>
        <button
          className={`nav-btn ${activeTab === "approvals" ? "active" : ""}`}
          onClick={() => setActiveTab("approvals")}
        >
          <span>审批工作台 Approvals</span>
        </button>
        <button
          className={`nav-btn ${activeTab === "policies" ? "active" : ""}`}
          onClick={() => setActiveTab("policies")}
        >
          <span>策略中心 Policy</span>
        </button>
        <button
          className={`nav-btn ${activeTab === "audit" ? "active" : ""}`}
          onClick={() => setActiveTab("audit")}
        >
          <span>审计轨迹 Audit</span>
        </button>
        <button
          className={`nav-btn ${activeTab === "evaluation" ? "active" : ""}`}
          onClick={() => setActiveTab("evaluation")}
        >
          <span>评测与 KPI Eval</span>
        </button>
      </aside>

      <div className="main">
        <header className="topbar">
          <div>
            <strong>当前身份上下文</strong>
            <span className="muted" style={{ marginLeft: 10 }}>
              X-Tenant-Id: <code>{identity.tenantId}</code> · X-User-Id: <code>{identity.userId}</code> · X-User-Roles:{" "}
              <code>{identity.roles}</code>
            </span>
          </div>
          <div className="identity-bar">
            <label htmlFor="identity-select" className="muted">
              切换演示角色：
            </label>
            <select
              id="identity-select"
              value={identityIdx}
              onChange={(e) => setIdentityIdx(Number(e.target.value))}
            >
              {PRESET_IDENTITIES.map((item, idx) => (
                <option key={`${item.tenantId}-${item.userId}`} value={idx}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
        </header>

        <main className="content">
          {activeTab === "playground" && (
            <PlaygroundView
              identity={identity}
              pendingFlow={pendingFlow}
              setPendingFlow={setPendingFlow}
              onNavigateApprovals={() => setActiveTab("approvals")}
            />
          )}
          {activeTab === "tools" && <ToolsView identity={identity} />}
          {activeTab === "approvals" && (
            <ApprovalsView
              identity={identity}
              onReturnPlayground={() => setActiveTab("playground")}
            />
          )}
          {activeTab === "policies" && <PoliciesView identity={identity} />}
          {activeTab === "audit" && <AuditView identity={identity} />}
          {activeTab === "evaluation" && <EvaluationView identity={identity} />}
        </main>
      </div>
    </div>
  );
}
