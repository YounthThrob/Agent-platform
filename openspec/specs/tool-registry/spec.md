# tool-registry Specification

## Purpose

TBD - Update Purpose after archive.

## Requirements

### Requirement: Register tool with version, schema, and risk level
系统 MUST 支持业务系统对接方注册工具，且每条工具记录 MUST 包含 `name`（符合 `<domain>.<action>` 规范）、`domain`、`version`（语义化版本）、`description`、`input_schema`（合法的 JSON Schema `object`）、`risk_level`（`L0` / `L1` / `L2` / `L3`）、`is_read_only`、`supports_prepare`、`is_compensatable` 以及 `status`。

#### Scenario: Successfully register a valid tool
- **WHEN** 业务对接方提交合法的工具注册请求（如 `order.get_detail`，`version: "1.0.0"`，`risk_level: "L1"`，`is_read_only: true`）
- **THEN** 系统 SHALL 持久化该工具并返回 `201 Created` 及生成的 `tool_id`，初始状态默认为 `ACTIVE`（或按请求设为 `DRAFT`）

#### Scenario: Reject duplicate tool name and version
- **WHEN** 业务对接方提交已存在的 `(name, version)` 组合
- **THEN** 系统 SHALL 返回 `409 Conflict` 并附带明确错误码 `TOOL_VERSION_EXISTS`

#### Scenario: Reject invalid JSON Schema or risk configuration
- **WHEN** 提交的 `input_schema` 不是合法的 JSON Schema（或顶层 `type` 非 `object`），或者 `is_read_only: true` 却声明为 `L2/L3` 高风险写操作
- **THEN** 系统 SHALL 返回 `422 Unprocessable Entity` 拒绝注册

### Requirement: Manage tool versions and lifecycle status
系统 SHALL 支持对同一工具注册多个语义化版本，并允许将指定版本的状态在 `DRAFT`、`ACTIVE`、`DEPRECATED`、`DISABLED` 之间合法流转。

#### Scenario: Query tool list and filter by domain or risk level
- **WHEN** 管理员调用 `GET /v1/tools` 并传入 `domain=order` 或 `risk_level=L2`
- **THEN** 系统 SHALL 返回匹配的工具版本列表及其完整治理元数据

#### Scenario: Disable or deprecate a tool version
- **WHEN** 管理员调用 `PATCH /v1/tools/{tool_id}/status` 将某版本更新为 `DISABLED` 或 `DEPRECATED`
- **THEN** 系统 SHALL 更新该版本状态，且 `DISABLED` 版本后续 MUST NOT 出现在面向 AI 应用的可用工具发现列表中

### Requirement: Seed six business domains demonstration tools
系统 SHALL 提供幂等的种子数据初始化能力，内置 6 大业务域（知识库、订单、CRM、工单、邮件、审批）共 11 个示范工具（覆盖 `L0`–`L3` 风险等级）。

#### Scenario: Initialize seed tools idempotently
- **WHEN** 执行种子初始化脚本或启动初始化流程多次
- **THEN** 系统 SHALL 确保 11 个示范工具存在且不产生重复记录
