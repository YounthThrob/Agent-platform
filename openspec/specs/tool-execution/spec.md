# tool-execution Specification

## Purpose

Defines the unified Tool Gateway execution pipeline for safely executing authorized read-only tools with runtime policy enforcement, JSON Schema argument validation, PII masking, and structured execution responses.

## Requirements

### Requirement: Execute authorized read-only tools via unified gateway
系统 MUST 提供 `POST /v1/tools/execute` 统一工具执行入口。对状态为 `ACTIVE` 且 `is_read_only` 为 `true` 的工具，经 Policy Engine 运行时校验通过且输入参数通过 JSON Schema 校验后，网关 SHALL 自动执行该工具并返回统一结构化响应（包含 `operation_id`、`status`、`business_id`、`compensation_handle`、`is_compensatable`、`policy_decision`、`data`、`observation_summary`、`latency_ms`、`trace_id`）。

#### Scenario: Successfully execute an authorized read-only tool
- **WHEN** `tenant_demo` 下的 `support_agent` 携带合法可信身份头调用 `POST /v1/tools/execute` 执行 `kb.search_docs` 或 `order.get_detail`
- **THEN** 系统 SHALL 返回 `200 OK`，响应中 `status` 为 `"succeeded"`、`policy_decision` 为 `"ALLOW"`、包含非空 `operation_id` 与业务数据 `data`

#### Scenario: Normalize OpenAI function name format during execution
- **WHEN** 调用方在 `tool_name` 中传入 `order__get_detail`（OpenAI 双下划线格式）
- **THEN** 网关 SHALL 自动归一化解析为 `order.get_detail` 并正常完成策略校验与执行

### Requirement: Enforce runtime policy check and reject unauthorized invocations
Tool Gateway MUST 在调用任何下游工具之前请求 Policy Engine 进行运行时校验；对于未命中 `ALLOW` 或命中显式 `DENY` 的调用，系统 MUST 拦截执行并绝不触发下游调用。

#### Scenario: Block unauthorized tool invocation
- **WHEN** `tenant_demo` 下的 `sales_rep` 调用未授权的 `ticket.create_issue` 或被显式拒绝的工具，或者跨租户用户调用未授权工具
- **THEN** 系统 SHALL 返回 `403 Forbidden`，响应包含结构化失败状态 `status: "failed"`、`error_code: "POLICY_DENIED"`、`policy_decision: "DENY"`，且不执行下游适配器

#### Scenario: Reject execution request missing trusted identity headers
- **WHEN** 调用 `POST /v1/tools/execute` 缺少 `X-Tenant-Id` 或 `X-User-Roles` 请求头
- **THEN** 系统 SHALL 返回 `401 Unauthorized`

### Requirement: Validate tool arguments and guard write operations
网关 MUST 使用 Tool Registry 中注册的 `input_schema` 严格校验请求 `arguments`，并对 `L2/L3` 高风险写操作（或声明 `supports_prepare: true` 的写操作）强制拦截直接 `auto` 自动执行。

#### Scenario: Reject invalid arguments against JSON Schema
- **WHEN** 调用 `order.get_detail` 时缺少必填字段 `order_id` 或传入非法字段类型
- **THEN** 系统 SHALL 返回 `422 Unprocessable Entity`，包含 `error_code: "INVALID_ARGUMENTS"` 与具体字段校验错误说明，且不调用下游

#### Scenario: Guard non-read-only write tools from direct auto execution
- **WHEN** 调用方对 `L2/L3` 高风险写操作工具（如 `order.create_refund` 或 `mail.send_external_email`）发起 `phase: "auto"` 直接执行请求
- **THEN** 系统 SHALL 拒绝直接自动执行，返回 `400 Bad Request` 及 `error_code: "HIGH_RISK_WRITE_REQUIRES_PREPARE"`

### Requirement: Mask PII fields in sensitive read-only responses
对于风险等级为 `L1` 或带有 `pii` 标签的只读工具，网关 MUST 在返回给 AI 应用之前对客户手机号、邮箱、身份证号等 PII 字段执行自动掩码脱敏。

#### Scenario: Mask customer PII in order and CRM responses
- **WHEN** 授权用户调用 `order.get_detail` 或 `crm.get_customer_profile` 查询真实模拟记录
- **THEN** 响应 `data` 中的手机号 MUST 被脱敏为类似 `138****5678`、邮箱被脱敏为 `l***@example.com`、身份证号被脱敏为仅保留首尾位
