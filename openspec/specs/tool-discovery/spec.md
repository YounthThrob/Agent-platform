# tool-discovery Specification

## Purpose

TBD - Update Purpose after archive.

## Requirements

### Requirement: Manage tenant and role visibility policies
系统 MUST 支持按租户（`tenant_id`）和角色（`role`）配置工具访问策略（支持工具名精确匹配、通配符如 `kb.*` 或按风险等级约束，支持 `ALLOW` 与显式 `DENY`），且默认策略 MUST 为拒绝（Default Deny）。

#### Scenario: Explicit deny overrides allow policy
- **WHEN** 某角色同时命中一条允许 `order.*` 的规则和一条显式拒绝 `order.create_refund` 的规则
- **THEN** Policy Engine SHALL 判定 `order.create_refund` 对该角色不可见（`DENY` 优先于 `ALLOW`）

#### Scenario: Isolate policies across tenants
- **WHEN** 租户 A 配置了 `support_agent` 角色可访问 `order.get_detail`，而租户 B 未配置任何策略
- **THEN** 租户 B 的 `support_agent` SHALL 无法发现任何工具

### Requirement: Discover authorized tools in OpenAI Function Calling format
系统 SHALL 提供 `GET /v1/tools/schemas` 接口，根据请求上下文中的可信身份信息（`X-Tenant-Id`、`X-User-Id`、`X-User-Roles`）过滤出当前用户有权访问且状态为 `ACTIVE` 的工具，并以标准 OpenAI Function Calling `tools` 数组格式返回。

#### Scenario: Customer support agent discovers only authorized tools
- **WHEN** 租户 `tenant_demo` 下的 `support_agent` 角色调用 `GET /v1/tools/schemas`
- **THEN** 系统 SHALL 仅返回被授权的 `ACTIVE` 工具，每项 MUST 符合 `{"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}` 结构，且自动过滤 `DRAFT`、`DISABLED` 及未授权工具（如 `crm.update_opportunity_stage`）

#### Scenario: Reject discovery request missing trusted identity headers
- **WHEN** 调用 `GET /v1/tools/schemas` 时缺少 `X-Tenant-Id` 或 `X-User-Roles` 请求头
- **THEN** 系统 SHALL 返回 `401 Unauthorized` 拒绝返回任何工具定义

#### Scenario: Resolve latest active version by default
- **WHEN** 同一工具存在 `v1.0.0 (ACTIVE)` 和 `v1.1.0 (ACTIVE)` 两个版本，调用方未指定版本覆盖
- **THEN** 系统 SHALL 在 Function Calling Schema 列表中仅投影最新的语义化 `ACTIVE` 版本（`v1.1.0`），避免向大模型输出同名重复工具
