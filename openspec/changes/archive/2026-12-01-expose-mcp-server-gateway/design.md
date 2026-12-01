## Context

C7 在不破坏既有 Function Calling REST API 的前提下，将整个平台的 7 大核心治理能力通过标准 MCP（Model Context Protocol）协议统一暴露，完整兑现 PRD 第 3.3 节“一份注册定义，双协议动态投影，统一网关执行”的架构目标。

## Goals / Non-Goals

### Goals
- 实现标准 JSON-RPC 2.0 协议模型（`schemas/mcp.py`），兼容 MCP 2025-03-26 Streamable HTTP 规范。
- 实现 `services/mcp_service.py` 处理 `initialize`、`ping`、`tools/list`、`tools/call`，并在未知方法时返回 `-32601 Method not found`。
- `tools/list` 复用 `registry_service` + `policy_service`；`tools/call` 直接构造 `ToolExecuteRequest` 委托给 `gateway_service.execute_tool()`，实现零逻辑重复与零权限绕过。
- 提供 `GET /mcp/sse` 轻量级 SSE 端点信息响应，便于兼容传统 SSE 客户端探测。

### Non-Goals
- 不引入重型外部 MCP SDK 依赖冲突，直接使用 FastAPI + Pydantic 实现轻量、高可控、100% 符合规范的 JSON-RPC 2.0 Streamable HTTP 处理器。

## Decisions

### 1. MCP `tools/call` 透传三阶段与幂等元数据
标准 MCP `tools/call` 的 `params` 格式为：
```json
{
  "name": "order.create_refund",
  "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 100.0, "reason": "赔付"},
  "_meta": {
    "phase": "prepare",
    "idempotency_key": "idem_mcp_01",
    "operation_id": "...",
    "confirm_token": "...",
    "approval_id": "...",
    "session_id": "sess_mcp_01"
  }
}
```
通过标准 MCP 协议保留字段 `params._meta` 透传平台治理凭证（`phase` / `idempotency_key` / `operation_id` / `confirm_token` / `approval_id`），既不污染业务工具的 `inputSchema`，又能无缝支持三阶段确认与异步审批！

### 2. 风险 Annotations 映射
- `readOnlyHint = tool.is_read_only`
- `destructiveHint = (not tool.is_read_only) and (tool.risk_level in ("L2", "L3"))`
- `idempotentHint = tool.is_read_only`
- `riskLevel = tool.risk_level`
