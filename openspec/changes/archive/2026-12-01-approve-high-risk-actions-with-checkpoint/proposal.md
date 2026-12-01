## Why

在 C4 实现了终端用户二次确认后，企业真实风控场景中仍有大量超阈值高风险动作（如退款金额超过 ¥200、P0 级事故升级等）不能仅由发起人自己确认，而必须路由至主管/财务进行异步人工审批。由于人工审批可能耗时数分钟甚至数小时，AI 应用需要通过 Checkpoint 机制挂起当前会话上下文，并在审批通过后携带 `approval_id + confirm_token + idempotency_key` 无损恢复并完成提交。

## What Changes

本 Change 对应项目切片 **C5**：**业务审批人可以审批触发风控阈值的高风险动作（大额退款/P0 工单升级），AI 应用可以在审批通过后从 Checkpoint 恢复并完成提交**。

核心交付内容：
- 增强 **Policy Engine 参数级风控条件规则**：支持在策略中配置参数阈值条件（如 `order.create_refund` 且 `refund_amount > 200`、`ticket.escalate_p0`），自动将高风险 `prepare` 路由至 `REQUIRE_APPROVAL`（小额退款 ≤200 保持 C4 二次确认向后兼容）。
- 实现 **Approval Service（审批中心）**：
  - 新增 `approvals` 持久化表，在 `prepare` 触发 `REQUIRE_APPROVAL` 时自动创建审批单并签发 `approval_id`；
  - 新增 `GET /v1/approvals`（审批工作台列表）与 `POST /v1/approvals/{approval_id}/decision`（批准/驳回、角色权限与防自审校验、超时检测、审批日志审计）；
  - 增强 `phase: "commit"` 强校验三元组（`approval_id` + `confirm_token` + `idempotency_key` + `args_hash` 防篡改）。
- 实现 **State Store Agent Checkpoint（挂起与恢复）**：
  - 新增 `agent_checkpoints` 持久化表；
  - 新增 `POST /v1/checkpoints`、`GET /v1/checkpoints/{checkpoint_id}`、`POST /v1/checkpoints/{checkpoint_id}/resume`，支持 Agent 挂起保存上下文快照、查询审批就绪状态并在审批通过后无损恢复。

## Capabilities

### New Capabilities
- `approval-workflow`: 参数级风控阈值触发异步人工审批、审批单查询与批准/驳回/超时流转，以及 `commit` 阶段 `approval_id` 强校验。
- `agent-checkpoints`: Agent 执行上下文 Checkpoint 的持久化保存、租户隔离查询与基于审批结果的挂起恢复（Human-in-the-loop Resume）。

### Modified Capabilities
- 无（C4 小额退款二次确认与防篡改行为完全保持向后兼容）。

## Impact

- 新增 `models/approval.py`、`models/checkpoint.py`、`schemas/approval.py`、`schemas/checkpoint.py`、`services/approval_service.py`、`services/checkpoint_service.py`、`api/v1/approvals.py`、`api/v1/checkpoints.py`。
- 扩展 `models/operation.py`、`schemas/execution.py`、`services/policy_service.py`、`services/gateway_service.py`、`seed/demo_data.py`、`main.py`。
- **不在本 Change 范围内（Out of Scope）**：企微/飞书外部 Webhook 推送、熔断限流与 `unknown` 对账（留待 C6）。
