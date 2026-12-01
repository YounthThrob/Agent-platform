## 1. MCP 协议模型与服务层

- [x] 1.1 创建 `backend/app/schemas/mcp.py`（JSON-RPC 2.0 `JsonRpcRequest`、`JsonRpcResponse`、`JsonRpcError`）
- [x] 1.2 实现 `backend/app/services/mcp_service.py`（`initialize`、`ping`、`tools/list` 权限裁剪与风险注解、`tools/call` 委托 `gateway_service.execute_tool` 并包装为 `content` + `structuredContent` + `isError`）

## 2. MCP Server HTTP / SSE 路由挂载

- [x] 2.1 实现 `backend/app/api/v1/mcp.py`（`POST /mcp` Streamable HTTP 与 `GET /mcp/sse` SSE 能力探测），并在 `backend/app/main.py` 中挂载

## 3. 自动化测试与全量验收

- [x] 3.1 编写 `backend/tests/test_mcp_gateway.py`（覆盖缺失身份头 `401`、`initialize`/`ping`、`tools/list` 按角色裁剪与风险注解、`tools/call` 只读执行与 PII 脱敏+审计、越权拦截 `isError: true + POLICY_DENIED`、高风险写操作经 `_meta` 走通 `prepare -> confirm -> commit`、未知方法 `-32601`）
- [x] 3.2 运行 `backend/.venv/Scripts/pytest.exe -v`，确认 C1–C7 全部测试通过无回归
