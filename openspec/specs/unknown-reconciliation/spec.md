# unknown-reconciliation Specification

## Purpose

Defines unknown-state persistence and reconciliation for timed-out write operations, enabling status convergence via downstream status queries or explicit human handoff for irreversible actions.

## Requirements

### Requirement: Persist unknown write operations and mark irreversible actions for handoff
当写操作在下游执行期间发生超时进入 `unknown` 状态时，系统 MUST 将 `status: "unknown"` 持久化至 `tool_operations` 账本（绑定 `idempotency_key` 防止后续重复提交），且对不可逆写操作（`is_compensatable: false`）MUST 在响应中设置 `handoff_required: true`。

#### Scenario: Irreversible email timeout returns unknown with handoff_required
- **WHEN** `mail.send_external_email` 在 `commit` 阶段发生下游超时
- **THEN** 网关 SHALL 返回 `status: "unknown"`、`handoff_required: true`、`retryable: false`，并在 `tool_operations` 中持久化 `unknown` 状态

### Requirement: Reconcile unknown operations via downstream status lookup
系统 SHALL 提供 `POST /v1/operations/{operation_id}/reconcile` 接口（强制按 `X-Tenant-Id` 租户隔离），允许调用方对处于 `unknown` 状态的操作触发下游查单对账并收敛最终状态。

#### Scenario: Reconcile unknown refund converges to succeeded or failed
- **WHEN** 对处于 `unknown` 状态的 `order.create_refund` 或 `ticket.create_issue` 调用 `POST /v1/operations/{operation_id}/reconcile`
- **THEN** 若下游查单确认已执行，系统 SHALL 将操作状态收敛为 `"succeeded"` 并补齐 `business_id` 与 `compensation_handle`；若确认未执行则收敛为 `"failed"`

#### Scenario: Reconcile unsupported irreversible operation retains unknown and requests handoff
- **WHEN** 对无下游查单能力的 `mail.send_external_email` 调用 `POST /v1/operations/{operation_id}/reconcile`
- **THEN** 系统 SHALL 保持操作状态为 `"unknown"`，返回 `handoff_required: true` 引导人工核对
