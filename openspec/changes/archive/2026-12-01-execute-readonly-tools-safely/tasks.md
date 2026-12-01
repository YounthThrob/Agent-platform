## 1. 数据模型与工具基础能力

- [x] 1.1 实现 `backend/app/models/audit.py`（`AuditLog` ORM 模型，覆盖全链路审计字段）并在 `database.py` 的 `init_db()` 中注册模型
- [x] 1.2 实现 `backend/app/services/pii_masker.py`（递归 PII 脱敏引擎 + 规范化 JSON `compute_args_hash` SHA-256 工具函数）
- [x] 1.3 扩展 `backend/app/services/policy_service.py`，新增 `evaluate_execution()` 返回 `PolicyEvaluationResult(decision, matched_policy_ids, reason)`

## 2. 执行契约、Mock 只读适配器与审计服务

- [x] 2.1 实现 `backend/app/schemas/execution.py` 与 `backend/app/schemas/audit.py`（`ToolExecuteRequest`、`ToolExecutionResult`、`AuditLogResponse`、`AuditLogListResponse`）
- [x] 2.2 实现 `backend/app/adapters/mock_readonly.py`，内置 `kb.search_docs`、`order.get_detail`、`crm.get_customer_profile`、`approval.get_instance` 四个只读示范工具的仿真数据与查询逻辑
- [x] 2.3 实现 `backend/app/services/audit_service.py`（审计记录写入 + 强制租户隔离的多条件筛选分页查询）

## 3. Tool Gateway 统一执行管线与 API 路由

- [x] 3.1 实现 `backend/app/services/gateway_service.py`（工具归一化解析、Policy 校验、写操作守卫、JSON Schema 校验、适配器调用、L1/PII 响应脱敏、结构化结果封装与全场景审计落盘）
- [x] 3.2 实现 `backend/app/api/v1/execution.py`（`POST /v1/tools/execute`）与 `backend/app/api/v1/audit.py`（`GET /v1/audit/logs`），并在 `backend/app/main.py` 中挂载路由

## 4. 自动化测试与端到端验收

- [x] 4.1 编写 `backend/tests/test_tool_execution.py`（覆盖 4 个只读工具成功执行、OpenAI 名称归一化、越权拦截 403、缺失身份头 401、Schema 参数校验失败 422、写操作拦截 400、L1 响应 PII 脱敏）
- [x] 4.2 编写 `backend/tests/test_audit_logging.py`（覆盖成功/越权/参数错误全量落审计、审计 `args_summary` PII 脱敏、多维度筛选查询、跨租户严格隔离）
- [x] 4.3 运行 `backend/.venv/Scripts/pytest.exe -v`，确认 C1 + C2 全部测试用例通过且无回归
