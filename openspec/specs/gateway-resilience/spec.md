# gateway-resilience Specification

## Purpose

Defines Tool Gateway stability guardrails including per-tenant tool rate limiting, circuit breaking on consecutive downstream failures, and safe retries strictly restricted to read-only tools.

## Requirements

### Requirement: Enforce rate limiting per tenant and tool
Tool Gateway MUST 在调用下游工具前检查 `(tenant_id, tool_name)` 维度的限流配额；当请求频率超过阈值时，网关 SHALL 拒绝执行并返回 `429 Too Many Requests`（`error_code: "RATE_LIMITED"`、`retryable: true`）且写入审计日志。

#### Scenario: Block excess requests with 429 RATE_LIMITED
- **WHEN** 某租户在限流窗口内对同一工具发起超过配额上限的请求
- **THEN** 超出配额的请求 SHALL 立即返回 `429 Too Many Requests`、`error_code: "RATE_LIMITED"`、`retryable: true`，且不触发下游调用

### Requirement: Open circuit breaker on consecutive downstream failures
Tool Gateway MUST 按工具维度追踪下游故障与超时；当连续失败次数达到熔断阈值时，熔断器 SHALL 切换至 `OPEN` 状态，在冷却期内直接快速失败返回 `503 Service Unavailable`（`error_code: "CIRCUIT_OPEN"`、`handoff_required: true`）保护下游系统。

#### Scenario: Trip circuit breaker after threshold failures and recover after cooldown
- **WHEN** 某工具连续发生达到阈值的下游故障触发熔断后，后续请求在冷却期内到达
- **THEN** 网关 SHALL 直接返回 `503 Service Unavailable`、`error_code: "CIRCUIT_OPEN"` 且不调用下游；冷却期结束后探活成功 SHALL 自动闭合恢复

### Requirement: Safely retry read-only tools only and forbid automatic write retries
当发生下游瞬时超时或临时故障时，网关 SHALL 仅对 `is_read_only: true` 的只读工具执行有限次自动重试（最多 2 次）并将重试次数记录至审计日志；对于任何写操作工具（`is_read_only: false`），网关 MUST 严禁自动重试。

#### Scenario: Read-only tool succeeds after transient timeout retry
- **WHEN** 只读工具 `order.get_detail` 首次调用遭遇瞬时超时、第 2 次重试成功
- **THEN** 网关 SHALL 自动重试并返回 `200 OK`、`status: "succeeded"`，且审计日志记录 `retry_count: 1`

#### Scenario: Write tool timeout never retries and transitions to unknown
- **WHEN** 写操作工具（如 `order.create_refund` 或 `mail.send_external_email`）在执行时发生下游超时
- **THEN** 网关 SHALL 仅调用下游 1 次（严禁重试），直接返回 `status: "unknown"`、`retryable: false`、`error_code: "DOWNSTREAM_TIMEOUT_UNKNOWN"`
