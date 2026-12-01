## 1. State Store 操作账本与数据契约

- [x] 1.1 实现 `backend/app/models/operation.py`（`ToolOperation` ORM 模型及 `(tenant_id, idempotency_key)` 唯一约束）并在 `database.py` 与 `tests/conftest.py` 中注册
- [x] 1.2 实现 `backend/app/schemas/operation.py`（`OperationResponse`、`CompensateRequest`、`CompensateResponse`）

## 2. 低风险写操作 Mock 适配器与操作服务

- [x] 2.1 实现 `backend/app/adapters/mock_writes.py`，支持 `ticket.create_issue`、`crm.update_opportunity_stage`、`mail.draft_email` 的正向执行、状态查询与逆向补偿（含测试重置函数）
- [x] 2.2 实现 `backend/app/services/operation_service.py`（幂等查重/冲突检测、操作账本落盘、按租户查询操作、校验 `compensation_handle` 执行逆向补偿并记录审计）

## 3. Tool Gateway 演进与 Operations API

- [x] 3.1 更新 `backend/app/services/gateway_service.py`，放行 L1 低风险写操作（强制 `idempotency_key`、幂等重放缓存、同键异参 `409`），并将 L2/L3 高风险写操作拦截返回 `400 HIGH_RISK_WRITE_REQUIRES_PREPARE`
- [x] 3.2 实现 `backend/app/api/v1/operations.py`（`GET /v1/operations/{operation_id}` 与 `POST /v1/operations/{operation_id}/compensate`）并挂载至 `backend/app/main.py`

## 4. 自动化测试与全量验收

- [x] 4.1 更新 `backend/tests/test_tool_execution.py` 适配 L2/L3 守卫错误码（使用 `order.create_refund` 验证 `HIGH_RISK_WRITE_REQUIRES_PREPARE`）
- [x] 4.2 编写 `backend/tests/test_idempotent_writes.py`（覆盖 3 个 L1 写操作成功执行、缺失幂等键 `400`、同键同参重放不重复落库、同键异参 `409`、补偿成功与状态真实回退、重复补偿 `409`、错误句柄 `400` 及跨租户隔离 `404`）
- [x] 4.3 运行 `backend/.venv/Scripts/pytest.exe -v`，确认 C1 + C2 + C3 全部测试通过
