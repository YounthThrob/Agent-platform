## Why

在 C1 完成工具注册与最小权限发现后，AI 应用仍无法真正通过平台调用工具，安全团队也无法追踪每次工具调用的参数、权限判定与执行结果。为了跑通“模型生成意图 → 策略校验 → 安全执行 → 脱敏返回 → 审计留痕”的首条完整执行闭环，必须先建立统一的工具执行网关（Tool Gateway）与审计日志中心（Audit Log），并优先安全放行只读工具。

## What Changes

本 Change 对应项目切片 **C2**：**AI 应用可以在策略校验通过后自动执行只读工具（知识库/订单/CRM/审批查询），安全管理员可以检索脱敏后的审计日志**。

核心交付内容：
- 实现 **Tool Gateway 统一执行入口** `POST /v1/tools/execute`：完成工具解析（支持 `canonical` 与 `openai` 双命名）、Policy Engine 运行时二次鉴权、JSON Schema 输入参数校验、只读安全边界保护、Mock 下游执行、PII 脱敏以及统一结构化响应封装（`operation_id`、`status`、`business_id`、`observation_summary`、`latency_ms`、`trace_id`）。
- 增强 **Policy Engine 运行时评估器**：除可见性过滤外，输出完整的判定结果（`ALLOW` / `DENY`）、命中的 `matched_policy_ids` 与原因，越权调用直接拦截返回 `403 Forbidden`（`POLICY_DENIED`）。
- 实现 **PII 脱敏处理器**：对 `args_summary`（审计参数摘要）及 L1 敏感只读工具返回数据中的手机号、邮箱、身份证号、收货地址等敏感信息自动掩码脱敏。
- 内置 **4 个只读示范工具 Mock 业务适配器**：`kb.search_docs`、`order.get_detail`、`crm.get_customer_profile`、`approval.get_instance`，支持真实业务语义查询与 `NOT_FOUND` 异常处理。
- 实现 **Audit Log 持久化与检索接口** `GET /v1/audit/logs`：记录每次工具调用（含成功、越权拦截、参数错误），支持按租户强制隔离及多维度筛选查询。

## Capabilities

### New Capabilities
- `tool-execution`: 统一工具执行网关管线，覆盖运行时策略校验、Schema 参数校验、只读工具自动执行、PII 响应脱敏与结构化执行结果返回。
- `audit-logging`: 不可篡改的工具调用审计记录落盘（含脱敏参数摘要、参数哈希、策略决策与耗时）及多租户隔离的审计日志检索接口。

### Modified Capabilities
- 无（C1 的 `tool-registry` 与 `tool-discovery` 行为契约保持向后兼容）。

## Impact

- 在 `backend/app/` 中新增 `models/audit.py`、`schemas/execution.py`、`schemas/audit.py`、`services/gateway_service.py`、`services/audit_service.py`、`services/pii_masker.py`、`adapters/mock_readonly.py`、`api/v1/audit.py` 以及执行路由。
- 为 C3（低风险幂等写与补偿）、C4（`prepare/confirm/commit`）及 C7（MCP `tools/call` 复用网关）提供统一的 `ToolGatewayService` 与 `ToolExecutionResult` 契约。
- **不在本 Change 范围内（Out of Scope）**：写操作执行与幂等账本（C3）、`prepare/confirm/commit` 与二次确认（C4）、人工审批与 Checkpoint（C5）、熔断限流与 `unknown` 查单收敛（C6）。
