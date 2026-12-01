# governance-console Specification

## Purpose

Defines the React + TypeScript Governance Console web interface enabling administrators, approvers, and developers to manage tools and policies, process high-risk approvals, inspect masked audit logs, and test Function Calling or MCP executions end-to-end in a live Playground.

## Requirements

### Requirement: Switch active tenant and role context across console views
控制台 MUST 提供全局租户与角色切换器（预设 `support_agent`、`sales_rep`、`manager`、`admin`），所有发往后端的请求 SHALL 自动携带当前选中身份的 `X-Tenant-Id`、`X-User-Id` 与 `X-User-Roles` 请求头。

#### Scenario: Switching role updates authorized tool list immediately
- **WHEN** 用户在顶部身份切换器中从 `support_agent` 切换为 `sales_rep`
- **THEN** Playground 中可选的授权工具列表 SHALL 实时刷新并自动隐藏被显式拒绝的 `order.create_refund`

### Requirement: Provide interactive Playground supporting Function Calling, MCP, and three-phase workflows
控制台 SHALL 提供在线调试 Playground，支持切换 Function Calling（`/v1/tools/execute`）与 MCP（`/mcp`）协议，并支持完整执行 `auto` / `prepare` / `confirm` / `commit` / `compensate` 流程以及结构化结果与错误码展示。

#### Scenario: Run end-to-end large refund workflow via Playground and Approval Workbench
- **WHEN** `support_agent` 在 Playground 中对 `order.create_refund`（金额 1200）执行 `prepare`，切换为 `manager` 在审批工作台点击“批准”，再切回 `support_agent` 执行 `commit`
- **THEN** 系统 SHALL 依次呈现 `REQUIRE_APPROVAL` 摘要、审批批准状态与最终 `succeeded` 退款单号及可补偿句柄

### Requirement: Manage tools, policies, approvals, and audit trails in dedicated views
控制台 SHALL 提供工具中心、策略中心、审批工作台与审计轨迹四个治理视图，支持启停工具状态、新增策略规则、批准/驳回审批单以及按条件检索脱敏审计日志。

#### Scenario: Inspect masked audit logs after tool executions
- **WHEN** 管理员打开审计轨迹视图并按 `policy_decision` 或 `tool_name` 筛选
- **THEN** 页面 SHALL 展示包含 `operation_id`、脱敏 `args_summary`、`policy_decision`、`result_status`、`latency_ms` 与 `retry_count` 的审计记录表格
