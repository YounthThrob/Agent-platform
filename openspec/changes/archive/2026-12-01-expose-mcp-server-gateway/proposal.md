## Why

现代 AI 应用与 IDE Agent 客户端越来越多地采用标准 MCP（Model Context Protocol）协议接入外部工具。如果为 MCP 单独搭建一套工具服务，极易造成工具定义割裂、权限绕过和审计盲区。通过在同一平台内提供标准 MCP Server Gateway 端点，将 Tool Registry 动态投影为 MCP 工具列表，并将所有 `tools/call` 强制路由至统一的 Tool Gateway，即可实现 Function Calling 与 MCP 双协议共享一套零信任权限、三阶段确认、审批、幂等、熔断与审计护栏。

## What Changes

本 Change 对应项目切片 **C7**：**兼容 MCP 的 AI 客户端可以通过统一 MCP Server 端点发现并安全调用平台纳管的工具，复用同一套权限、审批与审计护栏**。

核心交付内容：
- 新增 **MCP Server Gateway**（Streamable HTTP JSON-RPC 2.0 端点 `POST /mcp` 及 SSE 能力端点 `GET /mcp/sse`），强制复用可信身份头鉴权（缺失返回 `401`）。
- 实现标准 MCP JSON-RPC 方法：
  - `initialize` / `ping`（协议握手与探活）；
  - `tools/list`（复用 Tool Registry + Policy Engine 动态裁剪当前用户可见的 `ACTIVE` 最新版本工具，输出标准 `inputSchema` 与 `annotations` 风险标注 `readOnlyHint` / `destructiveHint` / `idempotentHint`）；
  - `tools/call`（透传至 `gateway_service.execute_tool()`，完整复用运行时鉴权、PII 脱敏、幂等、三阶段 `prepare/confirm/commit`、审批校验、限流熔断与审计留痕，并以 MCP `content` + `structuredContent` + `isError` 格式返回）。

## Capabilities

### New Capabilities
- `mcp-gateway`: 基于 Streamable HTTP（JSON-RPC 2.0）与 SSE 的统一 MCP Server 协议适配层，完整复用平台权限、三阶段安全执行与审计体系。

### Modified Capabilities
- 无（Function Calling REST API 与 C1–C6 行为完全兼容）。

## Impact

- 新增 `backend/app/schemas/mcp.py`、`backend/app/services/mcp_service.py`、`backend/app/api/v1/mcp.py`、`backend/tests/test_mcp_gateway.py`，并在 `backend/app/main.py` 中挂载 `/mcp` 路由。
- **不在本 Change 范围内（Out of Scope）**：作为 MCP Client 反向代理外部第三方 MCP Server 的 HTTP 出站客户端（预留 `ToolProtocol.MCP_STREAMABLE_HTTP` 扩展点）、React 前端治理台（C8）。
