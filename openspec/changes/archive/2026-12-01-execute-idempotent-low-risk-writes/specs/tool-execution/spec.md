# Spec Delta

## MODIFIED Requirements

### Requirement: Validate tool arguments and guard write operations
网关 MUST 使用 Tool Registry 中注册的 `input_schema` 严格校验请求 `arguments`，并对 `L2/L3` 高风险写操作（或声明 `supports_prepare: true` 的写操作）强制拦截直接 `auto` 自动执行。

#### Scenario: Reject invalid arguments against JSON Schema
- **WHEN** 调用 `order.get_detail` 时缺少必填字段 `order_id` 或传入非法字段类型
- **THEN** 系统 SHALL 返回 `422 Unprocessable Entity`，包含 `error_code: "INVALID_ARGUMENTS"` 与具体字段校验错误说明，且不调用下游

#### Scenario: Guard non-read-only write tools from direct auto execution
- **WHEN** 调用方对 `L2/L3` 高风险写操作工具（如 `order.create_refund` 或 `mail.send_external_email`）发起 `phase: "auto"` 直接执行请求
- **THEN** 系统 SHALL 拒绝直接自动执行，返回 `400 Bad Request` 及 `error_code: "HIGH_RISK_WRITE_REQUIRES_PREPARE"`
