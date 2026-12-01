## Why

后端 C1–C7 已经完整落地了工具注册、策略引擎、统一执行网关、幂等补偿、三阶段确认、异步人审、Checkpoint 恢复、韧性治理与 MCP Server 双协议能力，但目前仅能通过 API / pytest 验证。为了便于架构评审演示、安全管理员日常治理、审批人处理待办以及开发者端到端调试，需要一套直观、高颜值的 React + TypeScript 治理管理台与在线 Playground。

## What Changes

本 Change 对应项目切片 **C8**：**平台管理员与审批人可以在 Web 管理台中管理工具与策略、处理高风险审批单、检索审计轨迹并在 Playground 端到端调试**。

核心交付内容：
- 在 FastAPI 后端开启 CORS 中间件，支持前端开发与构建产物跨域调用。
- 初始化 `frontend/`（Vite + React + TypeScript）工程，构建现代化企业级治理控制台 UI：
  - **全局身份上下文切换栏**：一键切换 `support_agent`、`sales_rep`、`manager`、`admin` 与租户，实时透传 `X-Tenant-Id` / `X-User-Id` / `X-User-Roles`；
  - **工具中心（Tool Registry）**：按域/风险等级浏览工具、查看 JSON Schema、切换工具状态；
  - **在线 Playground**：支持 Function Calling / MCP 双协议调用，完整可视化演示 `prepare -> confirm / approval -> commit -> compensate` 全闭环与 TOCTOU/越权拦截效果；
  - **审批工作台（Approval Workbench）**：查看待审批/已审批记录，展示影响摘要与脱敏参数，支持一键批准/驳回；
  - **策略中心（Policy Engine）**：查看并新增租户角色 `ALLOW`/`DENY` 规则；
  - **审计轨迹中心（Audit Logs）**：多条件筛选查看脱敏参数摘要、策略决策、耗时与重试次数。

## Capabilities

### New Capabilities
- `governance-console`: 基于 React + TypeScript 的企业级 Agent 工具治理控制台，涵盖工具中心、在线双协议 Playground、审批工作台、策略配置与审计轨迹检索。

### Modified Capabilities
- 无（后端新增 CORS 支持，不改变任何 API 契约）。

## Impact

- 后端修改 `backend/app/main.py` 启用 `CORSMiddleware`。
- 新增 `frontend/` 目录（Vite + React + TypeScript），通过 `npm run build` 验证 TypeScript 严格类型检查与生产构建零报错。
- **不在本 Change 范围内（Out of Scope）**：V2 Evaluation 离线回放评测大盘（留待 C9）。
