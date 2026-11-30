## 1. 后端工程初始化与基础设施

- [x] 1.1 创建 `backend/pyproject.toml`（声明 `fastapi`, `uvicorn`, `sqlalchemy`, `pydantic`, `pydantic-settings`, `jsonschema`, `pytest`, `httpx` 依赖）并配置本地虚拟环境/安装依赖
- [x] 1.2 实现 `backend/app/core/config.py` 与 `backend/app/core/database.py`（SQLAlchemy Base、SessionLocal、数据库表自动建表与 FastAPI Dependency）
- [x] 1.3 实现 `backend/app/core/context.py`，解析可信身份请求头（`X-Tenant-Id`, `X-User-Id`, `X-User-Roles`），缺失必需头时返回 `401 Unauthorized`

## 2. Tool Registry 数据模型与管理接口

- [x] 2.1 实现 `backend/app/models/tool.py`（`ToolDefinition` ORM 模型，含 `(name, version)` 唯一约束、风险等级、读写/补偿属性与状态字段）
- [x] 2.2 实现 `backend/app/schemas/tool.py`（Pydantic 请求/响应模型、名称/版本正则校验、`jsonschema` 合法性校验及读写与风险等级一致性校验）
- [x] 2.3 实现 `backend/app/services/registry_service.py`（注册工具、按条件查询工具、更新状态、最新版本选择逻辑）
- [x] 2.4 实现 `backend/app/api/v1/tools.py` 中的工具管理路由（`POST /v1/tools`、`GET /v1/tools`、`GET /v1/tools/{tool_id}`、`PATCH /v1/tools/{tool_id}/status`）

## 3. Policy Engine 基础可见性与 Function Calling 工具发现

- [x] 3.1 实现 `backend/app/models/policy.py` 与 `backend/app/schemas/policy.py`（`PolicyRule` 模型，支持 `tenant_id`, `role`, `tool_pattern`, `effect`, `max_risk_level`）
- [x] 3.2 实现 `backend/app/services/policy_service.py`（Default Deny + Explicit DENY 优先 + 通配符匹配 + 多租户隔离）
- [x] 3.3 实现 `backend/app/api/v1/policies.py`（`POST /v1/policies`、`GET /v1/policies` 策略管理接口）
- [x] 3.4 在 `backend/app/api/v1/tools.py` 中实现 `GET /v1/tools/schemas`（按身份上下文裁剪 `ACTIVE` 工具，按最新语义化版本去重，投影为 OpenAI Function Calling `tools` 数组格式，支持 `name_format=canonical|openai`）

## 4. 示范工具种子数据与应用装配

- [x] 4.1 实现 `backend/app/seed/demo_data.py`，内置 6 大业务域 11 个示范工具（覆盖 L0–L3）及 `tenant_demo` 下 `support_agent` / `sales_rep` / `admin` 示范策略，确保幂等可执行
- [x] 4.2 实现 `backend/app/main.py`，挂载 v1 路由、健康检查 `/health` 与启动初始化钩子

## 5. 自动化测试与端到端验收

- [x] 5.1 编写 `backend/tests/conftest.py`（内存 SQLite 数据库隔离 + FastAPI `TestClient`）
- [x] 5.2 编写 `backend/tests/test_tool_registry.py`（覆盖合法注册、重复版本 409、非法 Schema/风险冲突 422、筛选查询、状态流转与幂等种子初始化）
- [x] 5.3 编写 `backend/tests/test_tool_discovery.py`（覆盖角色裁剪、Explicit DENY 覆盖 ALLOW、多租户隔离、缺失身份头 401、多版本自动取最新 ACTIVE、OpenAI Function Calling 格式校验）
- [x] 5.4 运行 `pytest` 验证全部测试通过，并验证 FastAPI 启动与接口联调无报错
