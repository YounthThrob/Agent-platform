## 1. 后端 CORS 支持与前端工程初始化

- [x] 1.1 在 `backend/app/main.py` 中配置 `CORSMiddleware`，允许本地前端跨域访问并透传可信身份头
- [x] 1.2 初始化 `frontend/`（`package.json`、`tsconfig.json`、`vite.config.ts`、`index.html`）并安装 React / TypeScript / Vite 依赖

## 2. API 客户端与全局样式/布局

- [x] 2.1 实现 `frontend/src/types.ts` 与 `frontend/src/api/client.ts`（封装 Tools、Policies、Execute、Confirm、Approvals、Checkpoints、Operations、Audit 与 `/mcp` 接口）
- [x] 2.2 实现 `frontend/src/styles.css` 与 `frontend/src/App.tsx`（侧边导航 + 顶部租户/角色一键切换器 + 跨视图 `pendingFlow` 状态共享）

## 3. 五大治理视图实现

- [x] 3.1 实现 `frontend/src/components/ToolsView.tsx`（工具列表、风险等级筛选、状态启停、JSON Schema 预览）
- [x] 3.2 实现 `frontend/src/components/PlaygroundView.tsx`（Function Calling / MCP 双协议切换、内置示范参数模板、`auto / prepare / confirm / commit / compensate` 一键全流程演示）
- [x] 3.3 实现 `frontend/src/components/ApprovalsView.tsx`（审批列表、影响摘要预览、一键批准/驳回与错误提示）
- [x] 3.4 实现 `frontend/src/components/PoliciesView.tsx`（策略列表与新建 `ALLOW`/`DENY` 策略表单）
- [x] 3.5 实现 `frontend/src/components/AuditView.tsx`（审计日志多维筛选与脱敏参数详情查看）

## 4. 构建验证与后端回归验收

- [x] 4.1 运行 `npm run build` 验证 TypeScript 类型检查与 Vite 生产构建通过
- [x] 4.2 运行 `backend/.venv/Scripts/pytest.exe -v` 确认后端 30 项测试全部通过无回归
