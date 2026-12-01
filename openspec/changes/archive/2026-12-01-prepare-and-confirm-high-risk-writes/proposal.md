## Why

对于订单退款（`order.create_refund`）、发送外部邮件（`mail.send_external_email`）、提交业务审批（`approval.submit_request`）和 P0 工单升级（`ticket.escalate_p0`）等 L2/L3 高风险写操作，直接由模型触发提交存在极高的误操作与资损风险；同时即使引入了人工确认，如果缺乏参数哈希绑定机制，仍可能出现模型或中间链路在确认后、提交前篡改参数（TOCTOU 攻击）的严重安全漏洞。

## What Changes

本 Change 对应项目切片 **C4**：**终端用户可以在高风险写操作（小额退款/发外部邮件/提审批）正式提交前预览影响摘要并完成二次确认，防止参数被篡改**。

核心交付内容：
- 在 `ToolOperation` 账本中扩展三阶段状态字段（`confirm_token_hash`、`impact_summary`、`token_expires_at`、`confirmed_at`、`confirmed_by`、`token_consumed_at`），支持 `prepared -> confirmed -> succeeded / failed` 状态流转。
- 在 `POST /v1/tools/execute` 中实现高风险写操作的 **`phase: "prepare"` 预检阶段**：执行业务预检、生成人类可读 `impact_summary`、计算 `args_hash` 锁定参数、签发一次性短时效 `confirm_token`（数据库仅存 SHA-256 哈希）。
- 新增 **终端用户二次确认接口** `POST /v1/confirmations/{confirm_token}/confirm`：校验租户与发起用户一致性、Token 有效期与一次性消费语义，确认后将操作流转至 `confirmed`。
- 在 `POST /v1/tools/execute` 中实现高风险写操作的 **`phase: "commit"` 提交阶段**：强校验 `operation_id` + `confirm_token`（已确认、未过期、未消费）+ `idempotency_key` + **`args_hash` 防篡改一致性（不一致返回 `403 ARGS_TAMPERED`）**，通过后执行对应业务写操作并落盘审计。
- 内置 **4 个高风险写操作 Mock 适配器**（含业务预检、正向执行与差异化补偿语义：如 `mail.send_external_email` 严格不可补偿 `compensation_handle: null`，`order.create_refund` / `approval.submit_request` / `ticket.escalate_p0` 支持补偿）。

## Capabilities

### New Capabilities
- `three-phase-writes`: 高风险写操作 `prepare -> confirm -> commit` 三阶段协议、一次性短时效 `confirm_token` 生命周期管理及 `args_hash` 防 TOCTOU 参数篡改机制。

### Modified Capabilities
- 无（C3 中已将高风险写操作在 `phase: "auto"` 模式下拦截返回 `400 HIGH_RISK_WRITE_REQUIRES_PREPARE`，本 Change 在此基础上开放 `prepare` 和 `commit` 阶段）。

## Impact

- 扩展 `models/operation.py`、`schemas/execution.py`、`services/gateway_service.py`、`services/operation_service.py`。
- 新增 `adapters/mock_high_risk_writes.py`、`schemas/confirmation.py`、`api/v1/confirmations.py` 及 `tests/test_three_phase_writes.py`。
- **不在本 Change 范围内（Out of Scope）**：基于参数阈值的异步审批人路由（`approval_id`）与 Agent Checkpoint 挂起恢复（留待 C5）。
