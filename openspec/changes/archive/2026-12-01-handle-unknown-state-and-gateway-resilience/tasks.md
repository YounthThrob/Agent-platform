## 1. 韧性组件与审计字段扩展

- [x] 1.1 在 `backend/app/models/audit.py`、`backend/app/schemas/audit.py`、`backend/app/services/audit_service.py` 中新增 `retry_count` 字段
- [x] 1.2 实现 `backend/app/services/resilience.py`（多维滑动窗口限流器、熔断器、异常类型 `DownstreamTimeoutError`/`DownstreamTransientError`、故障注入器与状态重置函数），并在 `tests/conftest.py` 中注册重置

## 2. Tool Gateway 集成限流、熔断、安全重试与写超时 `unknown`

- [x] 2.1 更新 `backend/app/services/gateway_service.py`：接入限流（`429 RATE_LIMITED`）、熔断（`503 CIRCUIT_OPEN`）、只读工具最多 2 次安全重试（记录 `retry_count`）以及写操作超时严禁重试直接落盘 `unknown`（不可逆动作设 `handoff_required=True`）

## 3. `unknown` 状态查单收敛接口

- [x] 3.1 新增 `backend/app/schemas/operation.py` 中的 `ReconcileResponse`，并在 `backend/app/services/operation_service.py` 与 `backend/app/api/v1/operations.py` 中实现 `POST /v1/operations/{operation_id}/reconcile`（支持查单收敛至 `succeeded`/`failed` 以及不可逆工具保持 `unknown` + `handoff_required=True`）

## 4. 自动化测试与全量验收

- [x] 4.1 编写 `backend/tests/test_resilience_and_unknown.py`（覆盖只读瞬时超时自动重试成功且 `retry_count=1`、写操作超时严禁重试进入 `unknown`、查单收敛至 `succeeded` 与 `failed`、不可逆邮件超时与查单均返回 `unknown` + `handoff_required=True`、超频返回 `429 RATE_LIMITED`、连续失败触发 `503 CIRCUIT_OPEN` 及冷却后恢复）
- [x] 4.2 运行 `backend/.venv/Scripts/pytest.exe -v`，确认 C1–C6 全部测试通过无回归
