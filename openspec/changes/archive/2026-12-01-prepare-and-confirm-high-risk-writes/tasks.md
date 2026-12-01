## 1. 数据模型与配置扩展

- [x] 1.1 在 `backend/app/core/config.py` 中新增 `confirm_token_ttl_seconds: int = 900` 配置
- [x] 1.2 扩展 `backend/app/models/operation.py`（增加 `confirm_token_hash`、`impact_summary`、`token_expires_at`、`confirmed_at`、`confirmed_by`、`token_consumed_at` 字段）及 `backend/app/schemas/execution.py`（`ToolExecutionResult` 增加可选 `confirm_token`、`impact_summary`、`token_expires_at`）
- [x] 1.3 创建 `backend/app/schemas/confirmation.py`（`ConfirmationResponse`）

## 2. 高风险写操作预检、执行适配器与确认服务

- [x] 2.1 实现 `backend/app/adapters/mock_high_risk_writes.py`，覆盖 `order.create_refund`、`mail.send_external_email`、`approval.submit_request`、`ticket.escalate_p0` 的业务预检（含 `impact_summary`）、正式执行、可补偿动作补偿及测试状态重置函数（并在 `tests/conftest.py` 与 `adapters/mock_writes.py` 中衔接）
- [x] 2.2 扩展 `backend/app/services/operation_service.py`，实现 `create_prepared_operation`、`confirm_by_token`（校验租户/用户/过期/重复使用并记录审计）及 `commit_prepared_operation` 账本更新逻辑

## 3. Tool Gateway 三阶段执行与 Confirmations API

- [x] 3.1 扩展 `backend/app/services/gateway_service.py`，在高风险写操作分支支持 `phase: "prepare"`（预检 + 签发一次性 Token）与 `phase: "commit"`（幂等重放 + 凭证校验 + `args_hash` 防篡改 `403 ARGS_TAMPERED` + 执行落盘）
- [x] 3.2 实现 `backend/app/api/v1/confirmations.py`（`POST /v1/confirmations/{confirm_token}/confirm`）并挂载到 `backend/app/main.py`

## 4. 自动化测试与全量验收

- [x] 4.1 编写 `backend/tests/test_three_phase_writes.py`（覆盖 `prepare -> confirm -> commit` 完整闭环、退款预检失败、L3 邮件不可补偿、TOCTOU 篡改金额/收件人触发 `403 ARGS_TAMPERED`、未确认提交 `403 CONFIRMATION_REQUIRED`、Token 过期 `410` / 重复确认 `409` / 跨用户确认 `403` / 幂等重放 `200`）
- [x] 4.2 运行 `backend/.venv/Scripts/pytest.exe -v`，确认 C1–C4 全部测试通过无回归
