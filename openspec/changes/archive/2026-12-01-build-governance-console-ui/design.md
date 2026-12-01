## Context

C8 构建面向面试演示、架构评审与日常治理的 React + TypeScript Web 控制台（`frontend/`），通过标准 REST 与 `/mcp` 端点对接 FastAPI 后端（默认 `http://127.0.0.1:8000`，支持 `VITE_API_BASE_URL` 环境变量覆盖）。

## Goals / Non-Goals

### Goals
- 使用 Vite + React 18 + TypeScript 构建轻量、零冗余依赖、响应迅速的深色科技感企业控制台（原生现代 CSS 变量设计，不引入笨重 UI 库）。
- 封装类型安全的 `src/api/client.ts`，统一注入 `X-Tenant-Id` / `X-User-Id` / `X-User-Roles`。
- 拆分为清晰的页面组件：`ToolsView.tsx`、`PlaygroundView.tsx`、`ApprovalsView.tsx`、`PoliciesView.tsx`、`AuditView.tsx`。
- Playground 内置各示范工具的默认 JSON 参数模板，实现“零手写 JSON 一键演示”。

### Non-Goals
- 不实现前端登录鉴权页面（通过全局身份上下文切换器模拟企业 SSO 网关注入，便于多角色审批闭环演示）。

## Decisions

### 1. 后端 CORS 配置
- 在 `backend/app/main.py` 中添加 FastAPI `CORSMiddleware`，默认允许本地前端地址（`http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`）携带自定义 `X-Tenant-Id` / `X-User-Id` / `X-User-Roles` / `X-App-Id` 请求头。

### 2. 跨视图状态串联（Playground ↔ Approvals）
- 在顶层 `App.tsx` 中维护当前的 `pendingFlow`（`operation_id`、`confirm_token`、`approval_id`、`tool_name`、`arguments`），使得用户在 Playground 发起大额退款后，切到“审批工作台”切换为 `manager` 批准，再切回 Playground 时三元组凭证依然完整保留，一键即可点击 `Commit`！
