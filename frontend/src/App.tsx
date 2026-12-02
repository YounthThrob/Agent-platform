import { useCallback, useEffect, useState } from "react";
import { apiClient } from "./api/client";
import { ApprovalsView } from "./components/ApprovalsView";
import { AuditView } from "./components/AuditView";
import { EvaluationView } from "./components/EvaluationView";
import {
  IconActivity,
  IconBoxes,
  IconCheckCircle,
  IconLayoutDashboard,
  IconLock,
  IconScrollText,
  IconShield,
  IconTerminal,
  IconUser,
} from "./components/Icons";
import { OverviewView } from "./components/OverviewView";
import { PlaygroundView } from "./components/PlaygroundView";
import { PoliciesView } from "./components/PoliciesView";
import { ToastContainer, type ToastItem } from "./components/Toast";
import { ToolsView } from "./components/ToolsView";
import type { IdentityContext, PendingFlowState } from "./types";

export type TabId =
  | "overview"
  | "playground"
  | "approvals"
  | "tools"
  | "policies"
  | "audit"
  | "evaluation";

export type NotifyFn = (type: ToastItem["type"], title: string, detail?: string) => void;

const PRESET_IDENTITIES: IdentityContext[] = [
  {
    tenantId: "tenant_demo",
    userId: "u_support_01",
    roles: "support_agent",
    label: "客服坐席 · support_agent",
  },
  {
    tenantId: "tenant_demo",
    userId: "u_sales_01",
    roles: "sales_rep",
    label: "销售代表 · sales_rep",
  },
  {
    tenantId: "tenant_demo",
    userId: "u_manager_01",
    roles: "manager",
    label: "业务主管 · manager",
  },
  {
    tenantId: "tenant_demo",
    userId: "u_admin_01",
    roles: "admin",
    label: "平台管理员 · admin",
  },
  {
    tenantId: "tenant_other",
    userId: "u_other_01",
    roles: "admin",
    label: "外部租户 · tenant_other",
  },
];

const BREADCRUMB_MAP: Record<TabId, string> = {
  overview: "治理总览",
  playground: "执行工作台",
  approvals: "审批工作台",
  tools: "工具与策略",
  policies: "策略中心",
  audit: "审计轨迹",
  evaluation: "评测与发布门禁",
};

function getInitials(roles: string): string {
  if (roles.includes("admin")) return "AD";
  if (roles.includes("manager")) return "MG";
  if (roles.includes("sales")) return "SL";
  return "SP";
}

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [identityIdx, setIdentityIdx] = useState<number>(0);
  const [pendingFlow, setPendingFlow] = useState<PendingFlowState | null>(null);
  const [playgroundToolPreset, setPlaygroundToolPreset] = useState<string | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [pendingApprovalCount, setPendingApprovalCount] = useState<number>(0);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const identity = PRESET_IDENTITIES[identityIdx];
  const isExternalTenant = identity.tenantId !== "tenant_demo";

  const notify: NotifyFn = useCallback((type, title, detail) => {
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { id, type, title, detail }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 3600);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const refreshGlobalBadges = useCallback(async () => {
    try {
      const res = await apiClient.listApprovals(identity, "PENDING");
      if (res.ok) {
        setApiOnline(true);
        setPendingApprovalCount(res.data.length);
      } else {
        setApiOnline(true);
      }
    } catch {
      setApiOnline(false);
    }
  }, [identity]);

  useEffect(() => {
    void refreshGlobalBadges();
  }, [refreshGlobalBadges, activeTab, pendingFlow]);

  const switchIdentityByRole = useCallback(
    (targetRole: string, tenantId = "tenant_demo") => {
      const idx = PRESET_IDENTITIES.findIndex(
        (item) => item.roles === targetRole && item.tenantId === tenantId
      );
      if (idx >= 0) {
        setIdentityIdx(idx);
        notify("info", "已切换演示身份", `当前角色：${PRESET_IDENTITIES[idx].label}`);
      }
    },
    [notify]
  );

  const openToolInPlayground = useCallback((toolName: string) => {
    setPlaygroundToolPreset(toolName);
    setActiveTab("playground");
  }, []);

  return (
    <div className="layout">
      {/* Deep Navy Sidebar — Figma 1:1 */}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            <IconShield size={18} />
          </div>
          <div>
            <h1>ATEP Console</h1>
            <p>Agent 工具执行与治理平台</p>
          </div>
        </div>

        <div className="nav-scroll">
          <div className="nav-group">
            <div className="nav-group-label">治理与执行</div>
            <button
              className={`nav-btn ${activeTab === "overview" ? "active" : ""}`}
              onClick={() => setActiveTab("overview")}
            >
              <span className="nav-btn-left">
                <IconLayoutDashboard size={15} />
                <span>治理总览</span>
              </span>
            </button>
            <button
              className={`nav-btn ${activeTab === "playground" ? "active" : ""}`}
              onClick={() => setActiveTab("playground")}
            >
              <span className="nav-btn-left">
                <IconTerminal size={15} />
                <span>执行工作台</span>
              </span>
              {pendingFlow && <span className="nav-dot-badge">待提交</span>}
            </button>
            <button
              className={`nav-btn ${activeTab === "approvals" ? "active" : ""}`}
              onClick={() => setActiveTab("approvals")}
            >
              <span className="nav-btn-left">
                <IconCheckCircle size={15} />
                <span>审批工作台</span>
              </span>
              {pendingApprovalCount > 0 && (
                <span className="nav-count-badge tabular">{pendingApprovalCount}</span>
              )}
            </button>
            <button
              className={`nav-btn ${activeTab === "tools" ? "active" : ""}`}
              onClick={() => setActiveTab("tools")}
            >
              <span className="nav-btn-left">
                <IconBoxes size={15} />
                <span>工具与策略</span>
              </span>
            </button>
            <button
              className={`nav-btn ${activeTab === "policies" ? "active" : ""}`}
              onClick={() => setActiveTab("policies")}
            >
              <span className="nav-btn-left">
                <IconLock size={15} />
                <span>策略中心</span>
              </span>
            </button>
          </div>

          <div className="nav-group">
            <div className="nav-group-label">可观测与评测</div>
            <button
              className={`nav-btn ${activeTab === "audit" ? "active" : ""}`}
              onClick={() => setActiveTab("audit")}
            >
              <span className="nav-btn-left">
                <IconScrollText size={15} />
                <span>审计轨迹</span>
              </span>
            </button>
            <button
              className={`nav-btn ${activeTab === "evaluation" ? "active" : ""}`}
              onClick={() => setActiveTab("evaluation")}
            >
              <span className="nav-btn-left">
                <IconActivity size={15} />
                <span>评测与发布门禁</span>
              </span>
            </button>
          </div>
        </div>

        <div className="sidebar-footer">
          <div className="gateway-status">
            <span className={`status-dot ${apiOnline === false ? "offline" : ""}`} />
            <div>
              <div className="gateway-title">
                {apiOnline === null
                  ? "检测网关中..."
                  : apiOnline
                    ? "Gateway Online"
                    : "Gateway Offline"}
              </div>
              <div className="gateway-sub">127.0.0.1:8000</div>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="main">
        {/* Crisp White Topbar — Figma 1:1 */}
        <header className="topbar">
          <div className="topbar-breadcrumb">
            <span>ATEP Console</span>
            <span>/</span>
            <strong>{BREADCRUMB_MAP[activeTab]}</strong>
          </div>

          <div className="topbar-right">
            <span className={`tenant-pill ${isExternalTenant ? "external" : ""}`}>
              {identity.tenantId}
            </span>

            <div className="avatar-chip" title={identity.userId}>
              {getInitials(identity.roles)}
            </div>

            <div className="role-switcher-dark">
              <IconUser size={13} />
              <select
                id="identity-select"
                aria-label="切换演示角色"
                value={identityIdx}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  setIdentityIdx(next);
                  notify("info", "身份上下文已切换", PRESET_IDENTITIES[next].label);
                }}
              >
                {PRESET_IDENTITIES.map((item, idx) => (
                  <option key={`${item.tenantId}-${item.userId}`} value={idx}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </header>

        <main className="content">
          {activeTab === "overview" && (
            <OverviewView
              identity={identity}
              pendingApprovalCount={pendingApprovalCount}
              onNavigate={setActiveTab}
              notify={notify}
            />
          )}
          {activeTab === "playground" && (
            <PlaygroundView
              identity={identity}
              pendingFlow={pendingFlow}
              setPendingFlow={setPendingFlow}
              presetToolName={playgroundToolPreset}
              clearPresetToolName={() => setPlaygroundToolPreset(null)}
              onNavigateApprovals={() => setActiveTab("approvals")}
              onSwitchRole={switchIdentityByRole}
              notify={notify}
            />
          )}
          {activeTab === "approvals" && (
            <ApprovalsView
              identity={identity}
              onReturnPlayground={() => setActiveTab("playground")}
              onSwitchRole={switchIdentityByRole}
              onApprovalsChanged={() => void refreshGlobalBadges()}
              notify={notify}
            />
          )}
          {activeTab === "tools" && (
            <ToolsView
              identity={identity}
              onDebugInPlayground={openToolInPlayground}
              onNavigatePolicies={() => setActiveTab("policies")}
              notify={notify}
            />
          )}
          {activeTab === "policies" && <PoliciesView identity={identity} notify={notify} />}
          {activeTab === "audit" && <AuditView identity={identity} notify={notify} />}
          {activeTab === "evaluation" && <EvaluationView identity={identity} notify={notify} />}
        </main>
      </div>

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
