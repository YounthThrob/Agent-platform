## Context

C4 在 C3 的 `ToolOperation` 账本与 `args_hash` 基础上，为所有 L2/L3 高风险写操作构建 `prepare -> confirm -> commit` 三阶段安全护栏，确保每次高风险写动作在落库前都经过人类可读预览确认，且任何参数篡改都会在提交前被零容忍拦截。

## Goals / Non-Goals

### Goals
- 扩展 `ToolOperation` 表字段以承载三阶段确认元数据（无需拆表，保持单操作账本视图一致）：
  - `confirm_token_hash: str | None`（仅存 SHA-256 哈希，不落明文 Token）
  - `impact_summary: str | None`
  - `token_expires_at: datetime | None`
  - `confirmed_at: datetime | None`
  - `confirmed_by: str | None`
  - `token_consumed_at: datetime | None`
- 在 `ToolExecutionResult` 中补充可选三阶段返回字段：`confirm_token`、`impact_summary`、`token_expires_at`（仅在 `prepare` 返回时填充）。
- 实现 `adapters/mock_high_risk_writes.py`，覆盖 4 个高风险工具的业务预检（`precheck_high_risk_write`）与正式提交（`execute_high_risk_write_mock`），并与 `mock_writes.py` 的补偿体系打通（其中 `mail.send_external_email` 严格不可补偿）。
- 实现 `POST /v1/confirmations/{confirm_token}/confirm` 确认端点与防篡改、防重放、防跨用户确认校验。

### Non-Goals
- 不实现异步审批人路由（`approval_id`）与 `agent_checkpoints` 挂起恢复（留待 C5）。

## Decisions

### 1. Token 安全存储与过期校验
- `confirm_token` 格式为 `ctok_<32位高熵随机十六进制>`，仅在 `prepare` 响应中返回一次，服务端持久化 `SHA-256(confirm_token)` 并建立索引。
- 默认有效期为 `15 分钟`（可通过 `Settings.confirm_token_ttl_seconds` 配置，测试中可直接构造过期时间验证 `410 CONFIRM_TOKEN_EXPIRED`）。

### 2. `commit` 阶段校验顺序（安全优先 + 幂等友好）
1. **Policy 运行时校验**（即使在 `prepare` 时有权限，若确认期间权限被收回，`commit` 仍会被 `403 POLICY_DENIED` 拦住）。
2. **必填凭证检查**：`operation_id`、`confirm_token`、`idempotency_key` 均不可为空（缺失返回 `400`）。
3. **幂等重放检查**：先按 `(tenant_id, idempotency_key)` 查询已完成的 `ToolOperation`——若已成功提交且工具名和 `args_hash` 完全一致，直接返回缓存的 `ToolExecutionResult`（避免网络重试因 Token 已消费而误报 `409`！）；若同键异参返回 `409 IDEMPOTENCY_CONFLICT`。
4. **Operation 与 Token 强校验**：按 `(tenant_id, operation_id)` 查找操作记录 → 校验 `confirm_token` 哈希匹配 → 校验未消费（`token_consumed_at is None`）→ 校验未过期 → 校验状态为 `confirmed`（否则 `403 CONFIRMATION_REQUIRED`）。
5. **防篡改校验（TOCTOU）**：比对 `tool.name == op.tool_name` 且 `hmac.compare_digest(args_hash, op.args_hash)`，不匹配返回 `403 ARGS_TAMPERED` 并落高危审计日志。
6. **执行与原子状态更新**：执行高风险写适配器，标记 `token_consumed_at = now`、绑定 `idempotency_key`、更新 `status` / `business_id` / `compensation_handle` / `result_payload`，并写入审计日志。

### 3. `mail.send_external_email` 不可逆语义
- 在 `demo_data.py` 中 `mail.send_external_email` 已声明 `is_compensatable: False`，`commit` 成功后返回 `compensation_handle: null`、`is_compensatable: false`；若有人尝试调用 `/v1/operations/{id}/compensate` 会被 C3 的 `COMPENSATION_NOT_SUPPORTED` 拒绝。
