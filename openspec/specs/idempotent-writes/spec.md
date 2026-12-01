# idempotent-writes Specification

## Purpose

Defines the State Store operation ledger for idempotent low-risk write tool execution (deduplication and conflict detection by tenant and idempotency key), operation state lookup, and explicit compensation using opaque compensation handles.

## Requirements

### Requirement: Execute L1 low-risk write tools with mandatory idempotency key
对于 `is_read_only: false` 且 `risk_level: "L1"` 且 `supports_prepare: false` 的低风险写操作工具（如 `ticket.create_issue`、`crm.update_opportunity_stage`、`mail.draft_email`），Tool Gateway MUST 要求请求携带非空 `idempotency_key`，并在策略与 Schema 校验通过后执行下游写操作、持久化至 `tool_operations` 账本且返回结构化结果。

#### Scenario: Successfully execute a low-risk write tool and receive compensation handle
- **WHEN** 授权用户携带 `idempotency_key` 调用 `POST /v1/tools/execute` 执行 `ticket.create_issue`
- **THEN** 系统 SHALL 返回 `200 OK`，`status` 为 `"succeeded"`，包含非空 `operation_id`、`business_id`、`is_compensatable: true` 以及非空 `compensation_handle`，并写入审计日志

#### Scenario: Reject low-risk write tool missing idempotency key
- **WHEN** 授权用户调用 `ticket.create_issue` 时未提供 `idempotency_key`（或为空白字符串）
- **THEN** 系统 SHALL 返回 `400 Bad Request` 及 `error_code: "MISSING_IDEMPOTENCY_KEY"`，且不调用下游适配器

### Requirement: Deduplicate retries and detect idempotency key conflicts
State Store MUST 以 `(tenant_id, idempotency_key)` 为唯一约束管理写操作幂等性：同键同参重放直接返回历史结果，同键异参直接拒绝。

#### Scenario: Replay same idempotency key with identical arguments returns cached result
- **WHEN** 同一租户使用相同的 `idempotency_key` 和完全一致的参数再次调用 `ticket.create_issue`
- **THEN** 网关 SHALL NOT 重复调用下游创建第二张工单，而是直接返回首次执行缓存的 `operation_id`、`business_id` 与 `compensation_handle`

#### Scenario: Reject same idempotency key with different arguments
- **WHEN** 同一租户复用已存在的 `idempotency_key`，但修改了工具名或任意参数值
- **THEN** 系统 SHALL 返回 `409 Conflict` 及 `error_code: "IDEMPOTENCY_CONFLICT"`，且不执行下游操作

### Requirement: Compensate executed compensatable operations via handle
系统 SHALL 提供 `POST /v1/operations/{operation_id}/compensate` 与 `GET /v1/operations/{operation_id}` 接口（强制按 `X-Tenant-Id` 租户隔离），允许调用方凭合法的 `compensation_handle` 撤销已成功执行的可补偿写操作。

#### Scenario: Successfully compensate a created ticket or updated opportunity
- **WHEN** 同租户授权用户携带正确的 `compensation_handle` 调用 `POST /v1/operations/{operation_id}/compensate`
- **THEN** 系统 SHALL 执行对应逆向补偿动作（如取消工单、恢复商机原阶段或删除草稿），将操作状态更新为 `"compensated"`，写入补偿审计日志并返回 `200 OK`

#### Scenario: Reject duplicate compensation or invalid compensation handle
- **WHEN** 对已处于 `"compensated"` 状态的操作再次发起补偿，或传入错误的 `compensation_handle`
- **THEN** 重复补偿 SHALL 返回 `409 Conflict`（`ALREADY_COMPENSATED`），错误句柄 SHALL 返回 `400 Bad Request`（`INVALID_COMPENSATION_HANDLE`）

#### Scenario: Prevent cross-tenant operation lookup or compensation
- **WHEN** 其他租户尝试调用 `GET /v1/operations/{operation_id}` 或 `POST /v1/operations/{operation_id}/compensate`
- **THEN** 系统 SHALL 返回 `404 Not Found` 防止跨租户越权访问
