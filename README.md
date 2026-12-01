# Agent Tool Execution Platform（企业级 Agent 工具执行平台）

统一接入**订单、CRM、工单、知识库、邮件、审批** 6 大业务域工具的企业级 Agent 工具治理与安全执行平台，支持 **OpenAI Function Calling** 与 **MCP Server（Streamable HTTP / SSE）** 双协议，内置零信任策略引擎、写操作幂等账本与补偿句柄、`prepare / confirm / commit` 防 TOCTOU 篡改协议、异步人工审批与 Agent Checkpoint 恢复、限流熔断与 `unknown` 查单收敛、不可篡改脱敏审计日志以及 React/TypeScript 治理控制台。

## 快速启动

### 1. 启动后端（FastAPI）
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
API 文档：`http://127.0.0.1:8000/docs`；运行全量自动化测试：
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

### 2. 启动前端治理控制台（React + TypeScript）
```powershell
cd frontend
npm run dev
```
浏览器访问：`http://127.0.0.1:5173`

## 文档与规范索引

- [docs/PRD.md](docs/PRD.md) — 完整产品需求与架构设计文档
- [docs/INTERVIEW_PITCH_15MIN.md](docs/INTERVIEW_PITCH_15MIN.md) — 15 分钟架构讲解脚本、3 分钟 Demo 路径与高频面试追问速答
- `openspec/specs/` — OpenSpec 主规范（已同步 C1–C9 全部能力契约）
