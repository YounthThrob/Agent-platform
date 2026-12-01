# three-phase-writes Specification

## Purpose

Defines the three-phase write protocol (prepare, confirm, commit) for L2/L3 high-risk write tools, including impact summary preview, single-use expiring confirmation tokens, and strict args_hash anti-tampering validation.

## Requirements

### Requirement: Prepare high-risk write operations with impact preview and confirm token
对于 `L2/L3`（或 `supports_prepare: true`）的高风险写操作工具，当调用方通过 `POST /v1/tools/execute` 传入 `phase: "prepare"` 时，网关 MUST 先完成 Policy 校验、JSON Schema 校验与业务预检，随后锁定规范化参数哈希 `args_hash`，生成人类可读的 `impact_summary` 与一次性短时效 `confirm_token`（仅持久化其哈希），并返回 `status: "pending"`。

#### Scenario: Prepare refund or external email returns impact summary and confirm token
- **WHEN** 授权用户以 `phase: "prepare"` 调用 `order.create_refund`（合法订单与金额）或 `mail.send_external_email`
- **THEN** 系统 SHALL 返回 `200 OK`，`status` 为 `"pending"`、`policy_decision` 为 `"REQUIRE_CONFIRM"`，包含非空 `operation_id`、`confirm_token`、`impact_summary` 与 `token_expires_at`，且不执行实际写操作

#### Scenario: Reject prepare when business precheck fails
- **WHEN** 以 `phase: "prepare"` 调用 `order.create_refund` 时传入不存在的订单号或退款金额超过订单总额
- **THEN** 系统 SHALL 返回 `200 OK`（业务失败 `status: "failed"`，如 `PRECHECK_FAILED`）且不签发 `confirm_token`

### Requirement: Confirm prepared operation via single-use token
系统 SHALL 提供 `POST /v1/confirmations/{confirm_token}/confirm` 接口，允许同租户同发起用户在 Token 有效期内完成二次确认，将操作状态从 `prepared` 流转至 `confirmed`。

#### Scenario: Successfully confirm a prepared operation
- **WHEN** 发起用户在有效期内调用 `POST /v1/confirmations/{confirm_token}/confirm`
- **THEN** 系统 SHALL 返回 `200 OK`，`status` 更新为 `"confirmed"` 并记录确认时间与确认人

#### Scenario: Reject invalid, expired, cross-user, or reused confirm token
- **WHEN** 使用不存在的 Token、已过期的 Token、其他租户/用户的身份或已确认/已消费的 Token 调用确认接口
- **THEN** 系统 SHALL 分别返回 `404`（`INVALID_CONFIRM_TOKEN`）、`410`（`CONFIRM_TOKEN_EXPIRED`）、`403`（`CONFIRMATION_FORBIDDEN`）或 `409`（`CONFIRM_TOKEN_ALREADY_USED`）

### Requirement: Commit confirmed high-risk write with anti-tampering and idempotency checks
当调用方以 `phase: "commit"` 提交高风险写操作时，网关 MUST 强制校验 `operation_id`、`confirm_token`（已确认、未过期、未消费）、`idempotency_key` 以及本次请求参数哈希与 `prepare` 阶段 `args_hash` 的完全一致性；校验通过后原子消费 Token 并执行写操作。

#### Scenario: Commit succeeds after user confirmation
- **WHEN** 用户确认后，调用方携带匹配的 `operation_id`、`confirm_token`、`idempotency_key` 与完全一致的 `arguments` 发起 `phase: "commit"`
- **THEN** 系统 SHALL 执行写操作并返回 `200 OK`、`status: "succeeded"` 与 `business_id`；其中可补偿工具（如 `order.create_refund`）返回 `compensation_handle`，不可逆工具（如 `mail.send_external_email`）返回 `is_compensatable: false` 与 `compensation_handle: null`

#### Scenario: Block commit when arguments are tampered after prepare (TOCTOU defense)
- **WHEN** `prepare` 与 `confirm` 针对退款金额 `100` 元完成确认后，调用方在 `commit` 时将 `refund_amount` 篡改为 `1000` 元
- **THEN** 网关 SHALL 立即拦截并返回 `403 Forbidden`（`error_code: "ARGS_TAMPERED"`），写入审计日志且绝不执行下游写操作

#### Scenario: Block unconfirmed commit or direct commit without prepare
- **WHEN** 未经 `confirm` 阶段直接对 `prepared` 操作发起 `commit`，或缺失 `operation_id`/`confirm_token`/`idempotency_key`
- **THEN** 未确认 SHALL 返回 `403 Forbidden`（`CONFIRMATION_REQUIRED`），缺失必需凭证 SHALL 返回 `400 Bad Request`
