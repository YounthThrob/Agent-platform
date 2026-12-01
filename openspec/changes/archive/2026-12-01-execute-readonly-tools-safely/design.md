## Context

本 Change 是企业级 Agent 工具执行平台（ATEP）的第二个垂直切片（C2），在 C1 建立的 Tool Registry 与 Policy 可见性基础上，构建统一工具执行网关（Tool Gateway）、PII 脱敏器、4 个只读业务 Mock 适配器与不可篡改审计日志中心（Audit Log）。

## Goals / Non-Goals

### Goals
- 实现 `POST /v1/tools/execute` 统一执行管线，严格遵循“工具解析 → Policy Engine 运行时评估 → 只读边界守卫 → JSON Schema 参数校验 → 下游执行 → PII 脱敏 → 结构化封装 → Audit 落盘”顺序。
- 统一 `ToolExecutionResult` 结构化返回契约，直接对齐 PRD 第 6.2 节，为 C3–C7 铺平道路。
- 实现可复用的 `pii_masker.py`（支持递归遍历 dict/list/str 对手机号、邮箱、身份证号及敏感字段名脱敏）与规范化 `compute_args_hash(arguments)`（供 C3 幂等冲突检测与 C4 防参数篡改复用）。
- 实现 4 个只读业务 Mock 适配器（`kb.search_docs`、`order.get_detail`、`crm.get_customer_profile`、`approval.get_instance`），支持可预测的示范数据供端到端演示与测试。
- 实现 `audit_logs` 持久化表与多租户隔离的 `GET /v1/audit/logs` 检索接口。

### Non-Goals
- 不开放 `is_read_only == False` 写操作执行（留待 C3/C4/C5，C2 明确拒绝并记录审计）。
- 不实现真实外部 HTTP/MCP 远程调用客户端及超时/重试/熔断/限流（留待 C6/C7）。
- 不实现异步 Kafka 审计队列（C2 同步事务写 SQLite/PostgreSQL，保证审计不丢失且本地零依赖）。

## Decisions

### 1. 新增模块布局
```text
backend/app/
├── models/
│   └── audit.py                 # AuditLog ORM 模型 (append-only)
├── schemas/
│   ├── execution.py             # ToolExecuteRequest / ToolExecutionResult / ExecutionMeta
│   └── audit.py                 # AuditLogResponse / AuditLogListResponse
├── adapters/
│   └── mock_readonly.py         # 4 个只读示范工具 Mock 执行器 (kb/order/crm/approval)
├── services/
│   ├── pii_masker.py            # PII 递归脱敏 + 规范化 args_hash (SHA-256)
│   ├── policy_service.py        # 扩展 evaluate_execution() 返回决策与 matched_policy_ids
│   ├── audit_service.py         # AuditLog 写入与多租户分页检索
│   └── gateway_service.py       # Tool Gateway 统一执行编排管线
└── api/v1/
    ├── execution.py             # POST /v1/tools/execute
    └── audit.py                 # GET /v1/audit/logs
```

### 2. HTTP 状态码与结构化响应体统一
为同时满足 REST 语义和 Agent 编排层消费结构化 `Observation` 的需求，网关在业务拦截或校验失败时返回语义化 HTTP 状态码，同时响应体统一携带结构化 `ToolExecutionResult`：
- **成功执行**：`200 OK`，`status: "succeeded"`
- **下游业务未找到记录（如不存在的订单号）**：`200 OK`，`status: "failed"`、`error_code: "RESOURCE_NOT_FOUND"`（工具本身被合法调用，属于业务 Observation）
- **越权拦截**：`403 Forbidden`，`status: "failed"`、`error_code: "POLICY_DENIED"`、`policy_decision: "DENY"`
- **参数不合法**：`422 Unprocessable Entity`，`status: "failed"`、`error_code: "INVALID_ARGUMENTS"`
- **写操作误走自动执行**：`400 Bad Request`，`status: "failed"`、`error_code: "WRITE_OPERATION_NOT_ALLOWED_IN_AUTO"`
- **工具不存在或未激活**：`404 Not Found`

### 3. PII 脱敏策略
`pii_masker.py` 采用“字段名规则 + 文本正则规则”双层脱敏：
- 字段名命中 `phone` / `mobile` / `tel` / `id_card` / `email` / `address` / `bank_card` 时，按类型掩码（如 `13812345678 -> 138****5678`，`zhangsan@example.com -> z***@example.com`，`110101199001011234 -> 1101**********1234`，地址保留前 6 字符后掩码）。
- 任意字符串值中内嵌的手机号、邮箱、18 位身份证号也会被正则自动掩码，防止模型把 PII 塞进 `query` 或 `reason` 文本中导致审计明文泄露。

### 4. 审计日志权限与租户隔离
`GET /v1/audit/logs` 复用 `get_execution_context` 提取可信 `X-Tenant-Id`，查询 SQL 强制拼接 `AuditLog.tenant_id == ctx.tenant_id`，从根源杜绝跨租户审计日志泄露。

## Risks / Trade-offs

- **同步写审计日志的延迟**：C2 在单次请求内同步写入 `audit_logs`，对 SQLite/PostgreSQL 而言额外开销 < 3ms，且能保证高合规场景下审计 100% 不丢失；未来高并发演进时可在 `audit_service.record_audit()` 内部无缝切换为异步队列。
- **Mock 适配器与真实 HTTP 解耦**：通过统一的 `ToolAdapter` 函数签名 `(tool, arguments, ctx) -> AdapterOutcome`，后续 C3 扩展写操作 Mock 或 C6/C7 接入真实 HTTP/MCP Adapter 时无需改动网关核心管线。
