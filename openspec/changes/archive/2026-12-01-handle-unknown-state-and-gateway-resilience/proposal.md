## Why

在真实企业生产环境中，下游订单、CRM、工单、邮件等系统不可避免地会出现网络抖动、响应超时或服务雪崩。如果没有多维限流与熔断机制，Agent 的高频重试可能瞬间拖垮核心业务系统；更严重的是，写操作发生网络超时时无法判断下游是否已落库——盲目重试会导致重复退款或重复发邮件，必须严格区分只读安全重试与写操作 `unknown` 查单对账/转人工接管。

## What Changes

本 Change 对应项目切片 **C6**：**平台运维与 AI 应用可以在下游超时或故障时通过熔断限流保护系统，并对 `unknown` 状态执行查单收敛或转人工接管而不重复执行**。

核心交付内容：
- 实现 **Tool Gateway 稳定性治理组件**（`services/resilience.py`）：
  - **多维限流器**：按 `(tenant_id, tool_name)` 维度限流，超频返回 `429 RATE_LIMITED` 并记录审计；
  - **熔断器（Circuit Breaker）**：下游连续故障达到阈值自动熔断（`OPEN`），快速失败返回 `503 CIRCUIT_OPEN` 与 `handoff_required: true`，冷却后 `HALF_OPEN` 探活恢复；
  - **只读安全重试**：仅对 `is_read_only: true` 的工具在瞬时超时/故障时执行最多 2 次自动重试，并记录 `retry_count` 至审计日志；
  - **写操作超时转 `unknown`（严禁重试）**：写操作发生超时绝不自动重试，持久化 `status: "unknown"` 至 `tool_operations` 并返回结构化 `ToolExecutionResult`（不可逆动作置 `handoff_required: true`）。
- 新增 **`unknown` 状态查单收敛接口** `POST /v1/operations/{operation_id}/reconcile`：
  - 对支持下游状态查单的工具（如 `order.create_refund`、`ticket.create_issue`）凭 `idempotency_key` 查证并收敛至 `succeeded` 或 `failed`；
  - 对无查单能力的不可逆工具（如 `mail.send_external_email`）保持 `unknown` 并明确返回 `handoff_required: true` 转人工接管。

## Capabilities

### New Capabilities
- `gateway-resilience`: Tool Gateway 的多维限流（429）、熔断降级（503）及只读安全重试（严禁写操作自动重试）机制。
- `unknown-reconciliation`: 写操作超时进入 `unknown` 状态后的持久化账本记录、下游查单对账收敛（`succeeded` / `failed`）与不可逆动作转人工接管标记。

### Modified Capabilities
- 无（正常链路下 C1–C5 行为完全兼容）。

## Impact

- 新增 `services/resilience.py`、`schemas/reconcile.py` 及 `tests/test_resilience_and_unknown.py`。
- 扩展 `models/audit.py`（增加 `retry_count` 字段）、`services/gateway_service.py`、`services/operation_service.py`、`api/v1/operations.py`。
- **不在本 Change 范围内（Out of Scope）**：Redis 分布式限流集群同步、MCP Server 端点（C7）、前端治理台（C8）。
