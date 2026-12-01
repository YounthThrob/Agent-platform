# audit-logging Specification

## Purpose

Defines immutable audit logging for every tool invocation through the gateway (including masked parameter summaries, policy decisions, and execution outcomes) and tenant-isolated audit log retrieval for security administrators.

## Requirements

### Requirement: Record immutable audit log for every gateway invocation
系统 MUST 为每一次进入 Tool Gateway 权限评估阶段的工具调用写入一条不可篡改的审计记录（包含 `audit_id`、`trace_id`、`operation_id`、`tenant_id`、`user_id`、`roles`、`tool_name`、`tool_version`、`risk_level`、`args_summary`、`args_hash`、`policy_decision`、`matched_policy_ids`、`result_status`、`business_id`、`error_code`、`latency_ms`、`created_at`）。

#### Scenario: Audit log recorded on successful read-only execution
- **WHEN** 授权用户成功执行 `order.get_detail`
- **THEN** 系统 SHALL 持久化一条审计日志，其 `policy_decision` 为 `"ALLOW"`、`result_status` 为 `"succeeded"`、`args_hash` 为规范化参数的 SHA-256 摘要，且 `latency_ms >= 0`

#### Scenario: Audit log recorded on policy denial and argument validation failure
- **WHEN** 工具调用因越权被 Policy Engine 拦截（`POLICY_DENIED`）或因参数不合法被拒绝（`INVALID_ARGUMENTS`）
- **THEN** 系统 SHALL 同样落盘对应的审计日志，记录 `result_status: "failed"` 及准确的 `error_code` 与 `policy_decision`

#### Scenario: Mask PII inside stored audit args_summary
- **WHEN** 工具调用的输入参数包含手机号、邮箱或身份证号等 PII 文本
- **THEN** 落盘的 `args_summary` MUST 自动完成脱敏掩码，不得明文存储敏感隐私信息

### Requirement: Query audit logs with strict tenant isolation
系统 SHALL 提供 `GET /v1/audit/logs` 接口，允许安全管理员检索当前租户下的审计日志，支持按 `tool_name`、`user_id`、`operation_id`、`trace_id`、`policy_decision`、`result_status` 过滤与分页，且 MUST 强制按 `X-Tenant-Id` 进行租户隔离。

#### Scenario: Filter audit logs by tool name and policy decision
- **WHEN** `tenant_demo` 的管理员调用 `GET /v1/audit/logs?tool_name=order.get_detail&policy_decision=DENY`
- **THEN** 系统 SHALL 仅返回 `tenant_demo` 下匹配条件的审计记录，并按 `created_at` 倒序排列

#### Scenario: Prevent cross-tenant audit log leakage
- **WHEN** `tenant_other` 调用 `GET /v1/audit/logs`
- **THEN** 系统 SHALL NOT 返回任何属于 `tenant_demo` 的审计日志记录
