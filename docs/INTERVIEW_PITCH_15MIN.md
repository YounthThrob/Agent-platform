# 企业级 Agent 工具执行平台（ATEP）— 15 分钟架构讲解脚本

> **适用场景**：高级后端 / AI Infra / Agent 平台架构师面试系统设计展示、技术评审答辩、3 分钟现场 Demo 演示。
> **项目代码基线**：已完成 V1+V2 全部 9 个 OpenSpec 垂直切片（C1–C9），后端 33 项 `pytest` 自动化测试全绿，前端 React/TS 治理台与双协议 Playground 实测零 Bug 通过。

---

## 0. 15 分钟时间分配总览

| 时间段 | 主题 | 核心传达给面试官的信号 |
| :--- | :--- | :--- |
| **00:00 – 02:00（2 min）** | 业务痛点与平台定位 | 懂企业真实 AI 落地痛点，不把 Agent 当玩具，具备中台与安全视角 |
| **02:00 – 05:00（3 min）** | 总体架构与双协议统一（FC + MCP） | 清晰的 7 大核心模块边界，“一份注册、双协议投影、统一网关执行” |
| **05:00 – 09:00（4 min）** | 深水区设计（三阶段防篡改 / 幂等补偿 / 审批恢复 / `unknown` 收敛） | **最拉分环节**：分布式系统功底 + 零信任安全意识 + 不假定可回滚的工程现实感 |
| **09:00 – 12:00（3 min）** | 现场 / 口述端到端 Demo 演示（VIP 大额退款全闭环） | 架构不是 PPT，已落地可运行系统并有真实闭环验证 |
| **12:00 – 14:00（2 min）** | 4 大类 KPI 指标体系与 V2 离线回放门禁 | 数据驱动迭代、发布前用确定性回放把越权漏放挡在上线前 |
| **14:00 – 15:00（1 min）** | 演进路线与总结，引导高频追问 | 主动抛出高阶话题（分布式 Redis/Kafka、多租户 RLS、KMS），掌控问答节奏 |

---

## 1. 业务痛点与平台定位（00:00 – 02:00）

### 讲什么
“公司在同时推进智能客服、销售 Copilot、办公自动化等多个 AI 应用，都要调用订单、CRM、工单、知识库、邮件、审批 6 类内部系统。早期各团队直接让大模型调业务 API，很快暴露了 **5 个致命问题**：
1. **工具烟囱 & 协议割裂**：OpenAI Function Calling 和 MCP Server 并存，Schema 变更难以治理；
2. **权限越界**：API Key 是应用级的而非用户级，一次 Prompt Injection 就能导致跨租户查单或越权退款；
3. **写操作失控**：退款、发外部邮件一旦模型产生幻觉直接落库，会造成真实资损与客诉；
4. **分布式不确定性**：网络超时后盲目重试会导致重复退款；而且像‘发外部邮件’物理上不可回滚，不能套用传统数据库事务假设；
5. **黑盒不可审计**：出事难以定责，改了 Prompt 或策略也不敢上线。

因此我们设计了 **ATEP（Agent Tool Execution Platform）**：一个**零信任、双协议统一、全链路可观测可回放的企业级 Agent 工具执行中台**。”

### 亮点词（面试官最想听到的关键词）
- **四级风险分级（L0–L3）**：`L0` 只读公开、`L1` 只读敏感/低风险可逆写、`L2` 高风险可补偿写、`L3` 高风险不可逆写。
- **非目标边界清晰**：平台不做模型推理，也不假定下游所有写操作都能 2PC/Saga 自动回滚。

---

## 2. 总体架构与双协议统一（02:00 – 05:00）

### 7 大核心模块（对应代码位置）

```text
AI 应用 / Agent 编排层
   ├── OpenAI Function Calling (/v1/tools/schemas & /v1/tools/execute)
   └── MCP Server Gateway      (POST /mcp Streamable HTTP & GET /mcp/sse)
                 │
                 ▼  (统一归一化，绝不允许绕过网关)
        ┌─────────────────┐
        │   Tool Gateway  │ ──► 限流 (429) / 熔断 (503) / 只读安全重试 / PII 脱敏
        └────────┬────────┘
                 │
    ┌────────────┼────────────┬──────────────┬──────────────┐
    ▼            ▼            ▼              ▼              ▼
Tool Registry  Policy Engine  Approval Svc   State Store    Audit Log ──► Evaluation (V2)
(版本/Schema)  (RBAC+ABAC)    (人审/防自审)  (幂等/Ckpt)    (不可篡改)    (回放门禁/KPI)
```

### 讲什么
- **Tool Registry**（`backend/app/services/registry_service.py`）：统一纳管 6 大业务域 11 个工具，强校验 JSON Schema Draft-07 与读写/风险一致性（例如 `is_read_only=true` 绝不允许标 L2/L3），支持语义化版本并存与自动取最新 `ACTIVE` 版本。
- **双协议投影（零割裂、零绕过）**（`api/v1/tools.py` & `services/mcp_service.py`）：
  - **工具发现阶段**：无论是 `GET /v1/tools/schemas` 还是 MCP `tools/list`，都先过 Policy Engine 按当前租户与角色裁剪（最小权限原则，同时帮大模型省 Token），MCP 侧自动输出 `readOnlyHint / destructiveHint / idempotentHint` 注解；
  - **工具调用阶段**：MCP `tools/call` 100% 路由到 `gateway_service.execute_tool()`，并通过标准 MCP 保留字段 `params._meta` 透传 `phase / idempotency_key / confirm_token / approval_id`，**完全复用同一套安全护栏**。

---

## 3. 四大深水区设计（05:00 – 09:00 · 核心加分项）

### 深水区 ①：零信任身份 & `prepare / confirm / commit` 防 TOCTOU 篡改
- **身份绝不信任模型参数**：`tenant_id / user_id / roles` 强制从可信网关 Header（`X-Tenant-Id` 等，生产换 JWT）解析，**严禁采信 LLM 生成的 `arguments` 中的用户 ID**。
- **策略优先级**：**Default Deny + Explicit `DENY` > `ALLOW`**，并叠加参数级 ABAC 风控（如 `order.create_refund` 金额 ≤ ¥200 走用户二次确认，> ¥200 强制路由主管审批）。
- **防 TOCTOU（检查时到使用时篡改）**（`services/gateway_service.py`）：
  - `prepare` 阶段完成业务预检（如校验退款金额不超过订单总额）、生成人类可读 `impact_summary`、计算规范化参数摘要 `args_hash = SHA256(canonical_json(args))`，并签发短时效一次性 `confirm_token`（数据库仅存 SHA-256 哈希）；
  - `commit` 阶段重新计算参数哈希并与 `prepare` 锁定的 `args_hash` 做常量时间比对（`hmac.compare_digest`）。哪怕模型或中间链路把确认过的 100 元改成 1000 元，立刻 `403 ARGS_TAMPERED` 拦截并落高危审计！

### 深水区 ②：写操作幂等账本 & 显式补偿（不假定每个操作可回滚）
- **State Store 幂等账本**（`models/operation.py` & `services/operation_service.py`）：
  - 以 `(tenant_id, idempotency_key)` 建立唯一约束：
    - **同键同参重放**：直接返回首次缓存的 `operation_id / business_id`，不重复落库；
    - **同键异参冲突**：直接 `409 IDEMPOTENCY_CONFLICT` 拦截。
- **可补偿 vs 不可逆**：
  - `ticket.create_issue`、`crm.update_opportunity_stage`、`order.create_refund` 成功后签发不透明 `compensation_handle`，支持 `POST /v1/operations/{id}/compensate` 逆向撤销（恢复商机变更前快照、取消工单、撤回退款单）；
  - `mail.send_external_email`（L3 不可逆）明确返回 `is_compensatable: false`、`compensation_handle: null`，严禁假定能回滚。

### 深水区 ③：异步人审 + 防自审 + Agent Checkpoint 挂起恢复
- **职责分离（Separation of Duties）**（`services/approval_service.py`）：大额退款 / P0 升级生成 `approval_id`，普通用户即使同时拥有主管角色也禁止自审（`403 SELF_APPROVAL_FORBIDDEN`）。
- **长时等待不丢状态**（`services/checkpoint_service.py`）：审批可能等待数小时，网关无状态不占连接；编排层调用 `POST /v1/checkpoints` 持久化会话快照进入 `SUSPENDED`，待主管批准后调用 `POST /v1/checkpoints/{id}/resume` 无损拉起上下文，携带 **`approval_id + confirm_token + idempotency_key`** 三元组完成 `commit`。

### 深水区 ④：网关韧性与 `unknown` 状态收敛（严禁写操作盲目重试）
- **只读 vs 写操作差异化容错**（`services/resilience.py` & `services/gateway_service.py`）：
  - **限流 & 熔断**：`(tenant_id, tool_name)` 滑动窗口限流返回 `429 RATE_LIMITED`；工具连续故障触发熔断返回 `503 CIRCUIT_OPEN` + `handoff_required: true`，冷却后自动探活恢复；
  - **只读超时**：最多 2 次安全自动重试并记录 `retry_count`；
  - **写操作超时**：**严禁自动重试！** 直接持久化 `status: "unknown"` 返回给 Agent：
    - 支持查单的写操作（如工单/退款）调用 `POST /v1/operations/{id}/reconcile` 凭 `idempotency_key` 查下游对账，收敛为 `succeeded`（下游已落库补发 `business_id`）或 `failed`（下游未执行）；
    - 不可逆外部邮件保持 `unknown` 并置 `handoff_required: true` 转人工核对。

---

## 4. 3 分钟现场 Demo 演示路径（09:00 – 12:00）

> 启动后端 `uvicorn app.main:app --port 8000` 与前端 `npm run dev`（`http://127.0.0.1:5173`），按以下 4 幕演示，全程不到 3 分钟：

1. **第一幕 · 只读查询与 PII 自动脱敏（30 秒）**
   - 默认角色 `客服坐席 (support_agent)` → Playground 选中 `order.get_detail` → 点 `1. Auto 直接执行` → 展示 `HTTP 200` 及脱敏后的 `138****5678`、`z***@example.com`、`北京市朝阳区****`。
2. **第二幕 · MCP 双协议与越权拦截（30 秒）**
   - 切换协议至 `MCP JSON-RPC 2.0`，顶部角色切为 `销售代表 (sales_rep)` → 展示可见工具自动裁剪为 5 个（隐藏了 `order.create_refund`）→ 强制点 `测试退款` + `1. Auto 直接执行` → 展示 MCP 返回 `isError: true` + `POLICY_DENIED`。
3. **第三幕 · VIP 大额退款异步审批全闭环（60 秒）**
   - 切回 `客服坐席 (support_agent)` + `Function Calling` → 点 `测试退款`（¥1,200 > ¥200）→ 点 `2. Prepare 预检` → 返回 `REQUIRE_APPROVAL` 与影响摘要；
   - 点 `前往审批工作台处理` → 顶部切换为 `业务主管 (manager)` → 点 `批准` → 点 `返回 Playground`；
   - 切回 `客服坐席 (support_agent)`（参数自动保留）→ 点 `3. Commit 提交` → `HTTP 200` 返回 `RF-...` 退款单号及 `compensation_handle`（还可顺手演示一键补偿）。
4. **第四幕 · 审计轨迹与 V2 离线回放门禁（60 秒）**
   - 打开 `审计轨迹 Audit` 展示全链路脱敏记录（`DENY`、`REQUIRE_APPROVAL`、`ALLOW_WITH_APPROVAL`）；
   - 打开 `评测与 KPI Eval` → 点 `一键执行离线回放回归` → 展示 4 大类 KPI 卡片、`越权拦截率 100.0%` 与 `门禁：PASSED`。

---

## 5. 4 大类 KPI 指标体系与 V2 离线回放门禁（12:00 – 14:00）

| 维度 | 核心指标 | 平台落地方式 |
| :--- | :--- | :--- |
| **调用效果** | 工具选择准确率、参数填充准确率、工具成功率 | `GET /v1/eval/metrics` 实时聚合 Schema 校验通过率与有效调用成功率 |
| **安全与幂等** | 高风险动作确认率（100%）、越权拦截率（100%）、重复执行率（<0.01%） | Policy 强拦截 + `tool_operations` 唯一幂等键 + V2 攻击样本回归门禁 |
| **性能与稳定性** | P95 / P99 延迟、超时率、重试率 | 审计日志精确记录 `latency_ms` 与 `retry_count`，分位数实时统计 |
| **运营与合规** | 人工接管率、错误动作率（补偿率）、审计回放成功率（≥99%） | `POST /v1/eval/cases/from-audit/{id}` 从线上审计沉淀 Golden Dataset，发布前无副作用回放阻断回归 |

---

## 6. 高频面试官追问速答表（14:00 – 15:00 & Q&A）

1. **Q：生产环境高并发下，限流、审计写盘和 SQLite 怎么演进？**
   - **答**：当前原型为本地零依赖采用 SQLAlchemy 通用 ORM（SQLite 可通过 `ATEP_DATABASE_URL` 零改动切 PostgreSQL + Row-Level Security 租户隔离）；限流/熔断可无缝替换为 Redis Lua 令牌桶；审计日志通过 Kafka 异步削峰，但 L2/L3 高风险写操作保留同步落盘确保合规不丢账。
2. **Q：如果 `confirm_token` 泄露了，攻击者能拿着它跨用户或改参数提交吗？**
   - **答**：不能，三重防线：第一，数据库仅存 `SHA-256(confirm_token)` 哈希，脱库不泄明文；第二，确认接口强校验发起人 `tenant_id + user_id` 一致；第三，`commit` 强校验 `args_hash`、`approval_id`、单次消费标记 `token_consumed_at` 与短时效过期时间。
3. **Q：如何防止业务团队私自起一个 MCP Server 让 Agent 直连，绕过你们平台？**
   - **答**：网络层安全组隔离禁止 AI 应用直连下游业务网段，统一收口到平台 MCP Server Gateway；新接入的外部 MCP 工具在 Registry 中默认 `DRAFT + L3`，需安全管理员定级并配置 Policy 后才对应用可见。
4. **Q：为什么不在网关层统一给所有失败工具加自动重试和 Saga 自动回滚？**
   - **答**：写操作超时无法区分“未到达”和“已落库回包丢”，自动重试会直接造成资损；外部邮件/打款等物理不可逆操作也不存在回滚接口。所以我们严格划分“只读可安全重试、写操作超时转 `unknown` 查单收敛、不可逆动作前置人审 + 异常转人工”。
5. **Q：为什么用 SDD + OpenSpec 分 9 个垂直切片来做这个项目？**
   - **答**：每个 Change 都是 `<角色>可以<完成目标>` 的端到端可验收切片（先 Spec 契约校验 → 设计 → 编码 → `pytest` 验收 → 归档合入主 Specs），避免大爆炸式开发导致接口漂移，也保证每个模块边界高度内聚、可独立测试回归。
