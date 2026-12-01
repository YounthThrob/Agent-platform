# mcp-gateway Specification

## Purpose

Defines the unified MCP Server Gateway (Streamable HTTP JSON-RPC 2.0 and SSE) that projects authorized tools from Tool Registry with risk annotations and routes every MCP tool invocation through Tool Gateway governance guardrails.

## Requirements

### Requirement: Support MCP protocol handshake and authorized tool discovery
系统 MUST 提供 `POST /mcp`（JSON-RPC 2.0 Streamable HTTP）端点（强制校验 `X-Tenant-Id` 与 `X-User-Roles` 可信身份头），支持 `initialize`、`ping` 与 `tools/list` 方法；`tools/list` MUST 复用 Policy Engine 仅返回当前租户与角色有权访问的最新 `ACTIVE` 工具，并包含标准 `inputSchema` 与风险 `annotations`。

#### Scenario: MCP initialize and tools/list return role-filtered tools with annotations
- **WHEN** `tenant_demo` 下的 `sales_rep` 调用 `POST /mcp` 发送 `initialize` 与 `tools/list` 请求
- **THEN** `initialize` SHALL 返回协议版本与服务端 `capabilities`；`tools/list` SHALL 仅返回 `sales_rep` 被授权的工具（不含显式拒绝的 `order.create_refund`），且每项包含 `readOnlyHint`、`destructiveHint`、`idempotentHint` 标注

#### Scenario: Reject MCP requests missing trusted identity headers
- **WHEN** 未携带 `X-Tenant-Id` 或 `X-User-Roles` 请求头调用 `POST /mcp`
- **THEN** 系统 SHALL 返回 `401 Unauthorized` 防止匿名绕过

### Requirement: Route MCP tools/call through unified Tool Gateway guardrails
MCP `tools/call` 请求 MUST 100% 路由至 `Tool Gateway` 执行管线，完整复用运行时策略校验、PII 脱敏、写操作幂等、高风险三阶段 `prepare/confirm/commit`、审批校验、限流熔断与不可篡改审计日志，绝不允许绕过管控直连下游。

#### Scenario: MCP tools/call executes authorized read-only tool with PII masking and audit
- **WHEN** `support_agent` 通过 `POST /mcp` 发送 `tools/call` 调用 `order.get_detail`
- **THEN** 响应 SHALL 为合法 JSON-RPC 2.0 结果，包含 `isError: false`、`content` 文本摘要与 `structuredContent`（含脱敏后的手机号与 `operation_id`），并写入 `audit_logs`

#### Scenario: MCP tools/call blocks unauthorized invocation and enforces high-risk prepare flow
- **WHEN** `sales_rep` 通过 `tools/call` 越权调用 `order.create_refund`，或 `support_agent` 不走 `prepare` 直接调用高风险写工具
- **THEN** 响应 SHALL 返回 `isError: true`，并在 `structuredContent` 中携带对应 `error_code`（`POLICY_DENIED` 或 `HIGH_RISK_WRITE_REQUIRES_PREPARE`）且写入审计日志

#### Scenario: MCP tools/call supports high-risk prepare and commit via _meta
- **WHEN** `support_agent` 通过 `tools/call` 的 `_meta` 传入 `phase: "prepare"` 预检 `order.create_refund`，用户确认后再通过 `_meta` 传入 `phase: "commit"`、`operation_id`、`confirm_token`、`idempotency_key` 提交
- **THEN** 系统 SHALL 完整走通三阶段确认并成功执行退款，返回 `isError: false` 与 `business_id`
