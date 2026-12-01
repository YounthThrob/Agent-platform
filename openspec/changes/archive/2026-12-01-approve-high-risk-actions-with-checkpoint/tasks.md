## 1. 数据模型与配置扩展

- [x] 1.1 在 `backend/app/core/config.py` 中新增 `approval_ttl_seconds: int = 7200` 配置
- [x] 1.2 实现 `backend/app/models/approval.py`（`ApprovalRecord`）与 `backend/app/models/checkpoint.py`（`AgentCheckpoint`），并在 `database.py` 与 `tests/conftest.py` 中注册
- [x] 1.3 扩展 `backend/app/models/operation.py`（增加 `requires_approval`、`approval_id`）及 `backend/app/schemas/execution.py`（`ToolExecutionResult` 增加可选 `approval_id`）
- [x] 1.4 创建 `backend/app/schemas/approval.py` 与 `backend/app/schemas/checkpoint.py`

## 2. 审批路由规则、Approval Service 与 Checkpoint Service

- [x] 2.1 在 `backend/app/services/policy_service.py` 中新增参数级风控路由 `evaluate_approval_requirement()`（`order.create_refund` 金额 > 200、`ticket.escalate_p0` 触发 `REQUIRE_APPROVAL`），并在 `seed/demo_data.py` 补充 `manager` 角色策略
- [x] 2.2 实现 `backend/app/services/approval_service.py`（创建审批单、租户隔离查询、审批人角色/防自审/过期/防重决策校验、同步更新操作状态并记录审计日志）
- [x] 2.3 实现 `backend/app/services/checkpoint_service.py`（保存 Checkpoint、查询就绪态与审批状态、审批通过后恢复与驳回失败标记）

## 3. Tool Gateway 审批集成与 API 路由

- [x] 3.1 更新 `backend/app/services/gateway_service.py`：`prepare` 命中风控规则时自动创建审批单返回 `REQUIRE_APPROVAL` + `approval_id`；`commit` 强校验 `approval_id` 批准状态 + `confirm_token` + `idempotency_key` + `args_hash`
- [x] 3.2 实现 `backend/app/api/v1/approvals.py` 与 `backend/app/api/v1/checkpoints.py`，并在 `backend/app/main.py` 中挂载路由

## 4. 自动化测试与全量验收

- [x] 4.1 编写 `backend/tests/test_approval_and_checkpoint.py`（覆盖大额退款 >200 触发 `REQUIRE_APPROVAL`、保存 Checkpoint → 未审批禁止恢复/提交 → 防自审/无权限拦截 → `manager` 批准 → Checkpoint 恢复 → 携带三元组 `commit` 成功、驳回后 Checkpoint 标记 `FAILED` 且 `commit` 被 `403 APPROVAL_REJECTED` 拦截、过期返回 `410`）
- [x] 4.2 运行 `backend/.venv/Scripts/pytest.exe -v`，确认 C1–C5 全部测试通过无回归
