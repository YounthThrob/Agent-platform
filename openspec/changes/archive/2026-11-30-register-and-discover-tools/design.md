## Context

本 Change 是企业级 Agent 工具执行平台（ATEP）的首个垂直切片（C1），负责搭建 FastAPI 后端骨架、Tool Registry 持久化模型、基础 Policy Engine 可见性过滤与 OpenAI Function Calling Schema 发现能力。
后续 C2–C7 将直接复用本 Change 建立的数据表结构、可信身份上下文依赖（`ExecutionContext`）与策略评估器，因此需要保持模块边界清晰、无循环依赖且易于扩展。

## Goals / Non-Goals

### Goals
- 建立清晰的分层目录结构（`api/`、`core/`、`models/`、`schemas/`、`services/`、`seed/`、`tests/`）。
- 使用 SQLAlchemy 2.0 + Pydantic v2 构建 `ToolDefinition` 与 `PolicyRule` 数据模型，默认使用本地 SQLite 文件（测试使用内存 SQLite），通过 `DATABASE_URL` 无缝切换至 PostgreSQL。
- 实现可信身份上下文解析（从 `X-Tenant-Id` / `X-User-Id` / `X-User-Roles` Header 提取，模拟 API 网关注入，严禁信任 Body 中传来的用户角色）。
- 实现标准 OpenAI Function Calling JSON Schema 动态投影，支持按语义化版本自动去重选择最新 `ACTIVE` 版本。
- 内置 6 大业务域 11 个示范工具及默认租户（`tenant_demo`）下 `support_agent`、`sales_rep`、`admin` 三类角色的默认策略种子数据。

### Non-Goals
- 不实现工具实际执行（`POST /v1/tools/execute` 留待 C2）。
- 不实现 ABAC 参数级条件求值（如 `refund_amount > 200`，留待 C5）。
- 不实现 JWT 签名校验与外部 KMS 集成（C1 使用可信网关 Header 注入模拟，保留可扩展的 Auth Dependency 切点）。

## Decisions

### 1. 目录与分层结构
采用 `backend/app/` 作为 Python 包根目录：
```text
backend/
├── pyproject.toml
├── app/
│   ├── main.py                 # FastAPI 应用入口与生命周期
│   ├── core/
│   │   ├── config.py           # 环境变量配置 (DATABASE_URL 等)
│   │   ├── database.py         # SQLAlchemy Engine / Session 依赖
│   │   └── context.py          # ExecutionContext (Header 身份解析)
│   ├── models/
│   │   ├── tool.py             # ToolDefinition ORM 模型
│   │   └── policy.py           # PolicyRule ORM 模型
│   ├── schemas/
│   │   ├── tool.py             # Pydantic 请求/响应模型与 Schema 校验
│   │   └── policy.py           # 策略规则请求/响应模型
│   ├── services/
│   │   ├── registry_service.py # Tool Registry 业务逻辑
│   │   └── policy_service.py   # 基础可见性评估器 (Default Deny + DENY 优先)
│   ├── api/v1/
│   │   ├── tools.py            # /v1/tools & /v1/tools/schemas
│   │   └── policies.py         # /v1/policies
│   └── seed/
│       └── demo_data.py        # 6 大域 11 工具 + 示范角色策略幂等初始化
└── tests/
    ├── conftest.py             # 内存 SQLite + TestClient fixtures
    ├── test_tool_registry.py   # 工具注册/校验/版本/状态测试
    └── test_tool_discovery.py  # 策略过滤/多租户隔离/FC Schema 投影测试
```

### 2. 工具版本与 Schema 校验策略
- **唯一键约束**：`(name, version)` 全局唯一；`name` 强制正则 `^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$`；`version` 强制语义化版本 `^\d+\.\d+\.\d+$`。
- **JSON Schema 校验**：使用 `jsonschema.Draft7Validator.check_schema()` 校验 `input_schema` 合法性，并强制要求 `input_schema.get("type") == "object"`（符合 OpenAI Function Calling 要求）。
- **风险一致性校验**：若 `is_read_only=True`，则 `risk_level` 仅允许为 `L0` 或 `L1`；若 `risk_level` 为 `L2` 或 `L3`，则默认要求 `supports_prepare=True`。
- **最新版本选择**：当同一工具存在多个 `ACTIVE` 版本时，按 `(major, minor, patch)` 数值元组倒序取最新版本投影到 `/v1/tools/schemas`。

### 3. OpenAI Function Calling 命名适配
- OpenAI Function Calling 规范要求 `function.name` 匹配 `^[a-zA-Z0-9_-]+$`（部分客户端不接受点号 `.`），同时平台内部工具名规范为 `<domain>.<action>`（如 `order.get_detail`）。
- **折中方案**：在 `GET /v1/tools/schemas` 中默认返回平台规范名（或通过查询参数 `name_format=openai` 将 `.` 映射为 `__`，如 `order__get_detail`），并在扩展元信息中保留清晰说明，既贴合 PRD 命名又能兼容严格校验点号的 LLM 客户端。默认 `name_format=canonical` 返回 `order.get_detail`，并支持 `name_format=openai` 返回 `order__get_detail`。

### 4. Policy Engine 可见性判定算法
- 针对 `(tenant_id, user_roles)` 拉取所有 `enabled=True` 的策略规则；
- 对每个候选 `ACTIVE` 工具，按 `tool_pattern`（支持 `fnmatch` 通配符如 `order.*` 或 `*`）及可选 `max_risk_level` 进行匹配；
- 遵循 **Default Deny** 与 **Explicit DENY > ALLOW**：只要命中任意 `effect == "DENY"` 即不可见；否则至少命中一条 `effect == "ALLOW"` 才可见。

## Risks / Trade-offs

- **SQLite 与 PostgreSQL JSON 字段差异**：使用 SQLAlchemy `JSON` 通用类型，避免在 C1 阶段绑定 PostgreSQL 专属 `JSONB` 语法，保证本地一键运行与测试速度，同时生产可无缝切换 PostgreSQL。
- **Header 模拟身份**：C1 直接读取 `X-Tenant-Id` / `X-User-Roles` 便于开发和端到端演示，生产接入时只需在 `core/context.py` 替换为 JWT 验签中间件即可，不影响下游任何服务代码。
