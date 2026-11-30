## Why

企业内部多个 AI 应用（智能客服、销售助手、运维 Copilot 等）需要统一接入订单、CRM、工单、知识库、邮件、审批等业务工具。在执行任何工具之前，平台必须先建立统一的工具注册中心（Tool Registry）和基于权限的工具发现入口（Function Calling Schema Discovery），解决工具定义碎片化、缺乏风险分级以及向模型过度暴露无权限工具的问题。

## What Changes

本 Change 对应项目切片 **C1**：**业务对接方可以注册带版本与风险等级的工具，AI 应用可以按当前用户角色拉取授权的 Function Calling 工具 Schema**。

核心交付内容：
- 初始化 FastAPI + SQLAlchemy（SQLite 本地零依赖开箱运行，兼容 PostgreSQL）后端工程骨架与配置体系。
- 实现 **Tool Registry** 管理接口：支持工具元数据注册、语义化版本、JSON Schema 校验、风险等级（`L0/L1/L2/L3`）、读写属性、补偿能力声明及生命周期管理（`DRAFT` / `ACTIVE` / `DEPRECATED` / `DISABLED`）。
- 实现 **Policy Engine（可见性基础版）**：支持配置基于 `(tenant_id, role, tool_name / risk_level)` 的工具可见性/允许策略，并在拉取工具列表时按当前用户上下文自动裁剪（最小权限原则）。
- 实现 **Function Calling 工具发现接口** `GET /v1/tools/schemas`：将当前租户/角色可见且处于 `ACTIVE` 状态的工具，动态投影为标准 OpenAI Function Calling `tools` JSON Schema 数组。
- 内置 **6 大业务域 11 个示范工具种子数据**（知识库、订单、CRM、工单、邮件、审批）及默认角色策略，支持启动或命令一键初始化，便于验收与后续 Change 复用。

## Capabilities

### New Capabilities
- `tool-registry`: 工具注册、版本管理、JSON Schema 校验、风险分级（L0–L3）与生命周期状态流转。
- `tool-discovery`: 基于多租户与角色的最小权限工具可见性裁剪，以及 OpenAI Function Calling JSON Schema 动态投影。

### Modified Capabilities
- 无（首个基础 Change）。

## Impact

- 新增 Python 后端项目目录（`backend/`）、依赖清单（`pyproject.toml` / `requirements.txt`）与自动化测试套件（`pytest`）。
- 为后续 C2（只读执行与审计）、C3–C6（幂等写/三阶段确认/人审/韧性）及 C7（MCP Server 共享同一份 Tool Registry）奠定数据模型与基础服务架构。
- **不在本 Change 范围内（Out of Scope）**：实际工具调用执行（`POST /v1/tools/execute`）、审批流、审计日志写盘、MCP Server 端点与前端管理台。
