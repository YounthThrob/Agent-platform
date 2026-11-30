# 企业级 Agent 工具执行平台（Agent Tool Execution Platform）产品需求文档（PRD）

| 文档属性 | 内容 |
| :--- | :--- |
| **项目名称** | 企业级 Agent 工具执行平台（Agent Tool Execution Platform, ATEP） |
| **文档版本** | v1.0（架构评审与深度设计版） |
| **文档状态** | 评审中 |
| **技术选型基准** | Python (FastAPI) 后端 + React / TypeScript 管理台；兼容 OpenAI Function Calling 与 MCP (Streamable HTTP / SSE) |
| **版本规划策略** | V1 跑通核心安全执行闭环（Registry / Policy / Gateway / Approval / State / Audit）；V2 补齐完整 Evaluation 与高阶治理 |

---

## 1. 项目背景与产品定位

### 1.1 业务背景与核心痛点

随着企业内部智能客服、销售助手、运维 Copilot、办公自动化等多个 AI 应用落地，不同 Agent 需要频繁调用**订单、CRM、工单、知识库、邮件、审批**等核心业务系统。当前各业务团队自建工具调用链路存在显著风险与效率瓶颈：

1. **工具烟囱与协议碎片化**：各应用重复封装相同业务 API，OpenAI Function Calling 与新兴的 MCP（Model Context Protocol）协议并存，工具 Schema 变更难以统一治理。
2. **权限失控与越权风险**：传统 API Key 属于应用级而非用户级，大模型一旦受 Prompt Injection（提示词注入）影响，极易发生跨租户查询或越权执行写操作。
3. **写操作缺乏安全护栏**：退款、发外部邮件、修改客户状态等高风险动作一旦由模型直接触发，缺乏预检、人工确认和审批机制，极易造成资损或客诉。
4. **分布式不确定性与重复执行**：网络超时、模型重试或 Agent 幻觉极易导致重复下单、重复退款；且外部系统（如邮件发送）天然不可回滚，不能简单套用传统数据库事务假设。
5. **黑盒执行与不可审计**：缺少统一的执行快照、策略判定记录和回放测试手段，出问题难以定责，工具迭代也缺乏量化评测依据。

### 1.2 产品定位与核心目标

打造公司统一的**企业级 Agent 工具治理与安全执行中台**，向上通过标准化双协议（Function Calling / MCP Server）服务全公司 AI 应用，向下安全纳管内部业务 API 与第三方 MCP 工具，实现：

- **统一接入**：一次注册、多协议暴露、版本化管理。
- **零信任安全执行**：默认拒绝，每次调用必经 `Policy Engine` 校验，写操作强制 `prepare / confirm / commit` 三阶段流转。
- **确定性与幂等保障**：引入 `operation_id`、`idempotency_key` 与四态结构化返回，优雅处理 `pending` 与 `unknown` 状态。
- **全链路可观测与可评测**：调用全量审计留痕，支持离线回放与指标度量闭环。

### 1.3 目标用户与角色矩阵

| 角色 | 核心诉求 | 主要交互界面 |
| :--- | :--- | :--- |
| **AI 应用开发者** | 快速发现并接入合规工具，无需关心鉴权、限流、幂等与审批流细节 | SDK / Function Calling API / MCP Endpoint / 开发者文档 |
| **业务系统对接方** | 安全暴露内部能力，通过风险分级与限流保护下游系统不被 Agent 拖垮 | 管理台（工具注册、Schema 与版本管理、测试 Playground） |
| **安全与合规管理员** | 制定租户/角色/资源策略，拦截越权调用，随时检索与审计历史动作 | 管理台（策略引擎配置、审计日志检索、风控告警） |
| **业务审批人 / 运营** | 对高风险操作（如大额退款、群发邮件）进行快速人工审核与接管 | 审批工作台 / 企微飞书审批卡片 |
| **算法与评测工程师** | 量化工具选择、参数填充准确率和越权拦截率，在工具变更前做回放回归 | 管理台（Evaluation 评测大盘、回放测试任务） |

### 1.4 非目标（Non-Goals）

为保持架构边界清晰，本平台**不负责**以下内容：
- 不负责通用大模型的训练、微调与推理托管（由模型网关层负责）。
- 不负责替代各业务系统（订单/CRM/工单等）自身的核心业务逻辑与主数据存储。
- 不承诺为所有下游写操作提供“强一致分布式事务回滚”（严格区分可补偿动作与不可逆动作）。

---

## 2. 业务场景与 6 类工具风险分级体系

### 2.1 四级风险分类标准

平台强制要求所有注册工具必须声明风险等级，不同等级对应差异化的执行策略与安全护栏：

| 风险等级 | 定义说明 | 执行模式 | 鉴权与确认要求 | 典型特征 |
| :--- | :--- | :--- | :--- | :--- |
| **L0（只读-公开/普通）** | 无副作用的公开或普通信息检索 | 自动直接执行 | Policy 校验通过即放行 | 幂等、可安全重试 |
| **L1（只读-敏感 / 低风险可逆写）** | 读取敏感 PII 数据，或低影响、可轻易撤销的内部写操作 | 只读自动执行；写操作需 `prepare -> commit`（可选轻确认） | Policy 细粒度数据权限校验 + 敏感字段脱敏 + `idempotency_key` | 可追踪、可撤销/关闭 |
| **L2（高风险可补偿写）** | 涉及资金变动、核心业务状态变更，但业务上存在逆向/补偿接口 | 强制 `prepare -> confirm -> commit` | Policy 校验 + `confirm_token` + `approval_id`（人审/二次确认）+ `idempotency_key` | 必须返回 `compensation_handle`（若支持补偿） |
| **L3（高风险不可逆写）** | 一旦提交即对外产生不可逆影响（外部通信、不可撤回放款/删数） | 强制 `prepare -> confirm -> commit`（严格人审） | 最高级 Policy 校验 + 强制人工审批 `approval_id` + 参数哈希绑定 `confirm_token` + `idempotency_key` | **不可回滚**，`unknown` 状态严禁盲目重试，必须转人工核对 |

### 2.2 首期 6 大业务域示范工具清单

| 业务域 | 示例工具名称 | 操作类型 | 风险等级 | 执行协议 | 是否可补偿 (`compensation_handle`) | 典型策略约束（ABAC） |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **知识库** | `kb.search_docs` | 只读 | **L0** | 直接执行 | N/A | 仅限当前租户及用户有权限的知识空间 |
| **订单** | `order.get_detail` | 只读 | **L1** | 直接执行 | N/A | 仅可查本人或负责区域的订单；手机号/地址脱敏 |
| **订单** | `order.create_refund` | 写操作 | **L2 / L3** | `prepare/confirm/commit` | 部分可补偿（退款中可撤单，已到账不可逆） | ≤200元用户二次确认；>200元强制财务/主管审批 |
| **CRM** | `crm.get_customer_profile` | 只读 | **L1** | 直接执行 | N/A | 仅限销售本人名下客户（Owner 校验） |
| **CRM** | `crm.update_opportunity_stage` | 写操作 | **L1** | `prepare/commit` | 可补偿（记录变更前快照，支持恢复阶段） | 禁止跨部门修改；单日修改频次限流 |
| **工单** | `ticket.create_issue` | 写操作 | **L1** | `prepare/commit` | 可补偿（返回 `ticket_id` 支持取消/关闭） | 校验工单分类与优先级白名单 |
| **工单** | `ticket.escalate_p0` | 写操作 | **L2** | `prepare/confirm/commit` | 可补偿（可降级） | 需班长/值班主管确认，防止误触发全员告警 |
| **邮件** | `mail.draft_email` | 写操作 | **L1** | `prepare/commit` | 可补偿（可删除草稿） | 仅写入发送人草稿箱 |
| **邮件** | `mail.send_external_email` | 写操作 | **L3** | `prepare/confirm/commit` | **不可补偿**（发出即不可撤回） | 校验收件人域名白名单；强制用户预览确认或主管审批 |
| **审批** | `approval.get_instance` | 只读 | **L1** | 直接执行 | N/A | 仅限发起人、当前审批人或抄送人可见 |
| **审批** | `approval.submit_request` | 写操作 | **L2** | `prepare/confirm/commit` | 可补偿（审批完成前支持撤回） | 需二次确认表单摘要，绑定幂等键防重复发起 |

### 2.3 端到端典型业务场景（Walkthrough）

> **场景：智能客服处理 VIP 客户“大额订单延迟赔偿与退款”诉求**
> 1. **信息收集（L0/L1 只读自动执行）**：Agent 依次调用 `order.get_detail` 查订单、`kb.search_docs` 查赔付政策、`crm.get_customer_profile` 核实 VIP 等级。Policy Engine 校验客服租户与角色权限后自动放行，敏感字段自动脱敏。
> 2. **创建内部记录（L1 低风险写）**：Agent 调用 `ticket.create_issue` 生成客诉记录，携带 `idempotency_key`，执行成功返回 `business_id: "TK-9081"` 与 `compensation_handle`。
> 3. **发起退款（L2 高风险写 + 人审）**：退款金额为 ¥1,200（超过 ¥200 自动阈值）。Agent 调用 `order.create_refund` 的 `prepare` 阶段，网关返回影响摘要与 `confirm_token`；由于触发高风险策略，Approval Service 生成审批单并推送给客服主管，Agent 状态在 State Store 中保存 Checkpoint 并进入 `pending` 挂起态。
> 4. **恢复执行与发函（L3 不可逆写）**：主管在企微卡片点击“批准”生成 `approval_id`，平台回调唤醒 Agent，携带 `approval_id + confirm_token + idempotency_key` 完成退款 `commit`；随后调用 `mail.send_external_email` 进入 `prepare`，展示邮件正文预览供客服二次确认后正式发送。
> 5. **审计与复盘**：全流程 5 次工具调用、策略决策、审批记录与最终结果均写入 Audit Log，支持事后一键回放。

---

## 3. 总体系统架构与双协议适配设计

### 3.1 总体分层架构

```mermaid
flowchart TB
    subgraph Apps["AI 应用与 Agent 编排层"]
        A1["智能客服 Agent"]
        A2["销售助手 Copilot"]
        A3["运维 / 办公 Agent"]
    end

    subgraph Protocol["统一协议适配层"]
        FC["Function Calling Adapter\n(OpenAI JSON Schema / HTTP API)"]
        MCP["MCP Server Gateway\n(Streamable HTTP / SSE)"]
    end

    subgraph Core["Agent 工具执行平台核心层 (FastAPI)"]
        GW["Tool Gateway\n路由 / 超时 / 重试 / 熔断 / 限流"]
        REG["Tool Registry\n元数据 / Schema / 版本 / 风险等级"]
        POL["Policy Engine\n租户 / 角色 / 资源 / 动作 / 风险校验"]
        APP["Approval Service\n人审 / 二次确认 / 审批流"]
        STATE["State Store\nAgent 状态 / Checkpoint / operation_id"]
        AUDIT["Audit Log\n调用快照 / 参数摘要 / 决策 / 结果"]
        EVAL["Evaluation (V2)\n准确率 / 越权拦截率 / 回放测试"]
    end

    subgraph Infra["基础设施与持久化层"]
        PG[("PostgreSQL\n配置/审批/幂等/审计索引")]
        REDIS[("Redis\n限流/熔断/Token/Checkpoint缓存")]
        MQ[("Kafka / Event Bus\n异步审计/审批回调/指标流")]
        VAULT["KMS / Vault\n下游凭证托管"]
    end

    subgraph Downstream["下游业务系统与工具提供方"]
        D1["订单系统 API"]
        D2["CRM 系统 API"]
        D3["工单 / 知识库 API"]
        D4["邮件 / 审批服务"]
        D5["第三方 / 内部 MCP Server"]
    end

    A1 & A2 & A3 --> FC & MCP
    FC & MCP --> GW

    GW <--> REG
    GW <--> POL
    GW <--> APP
    GW <--> STATE
    GW --> AUDIT
    AUDIT --> EVAL

    REG & POL & APP & STATE --> PG
    GW & STATE & APP --> REDIS
    AUDIT & APP --> MQ
    GW --> VAULT

    GW --> D1 & D2 & D3 & D4 & D5
```

### 3.2 七大核心模块职责矩阵

| 模块 | 核心职责 | 所属版本 |
| :--- | :--- | :--- |
| **Tool Registry** | 管理工具名称、描述、输入/输出 JSON Schema、语义化版本、风险等级、协议类型（HTTP/MCP）、补偿能力声明 | **V1** |
| **Policy Engine** | 基于租户、用户、角色、资源、动作和风险等级进行策略判定（Allow / Deny / RequireConfirm / RequireApproval） | **V1** |
| **Tool Gateway** | 统一工具执行入口；负责协议转换、参数校验、凭证注入、超时控制、安全重试、熔断降级、多维限流 | **V1** |
| **Approval Service** | 管理高风险动作的人工审批、用户二次确认、`confirm_token` 与 `approval_id` 签发、审批记录与超时处理 | **V1** |
| **State Store** | 保存 Agent 执行状态、挂起/恢复 Checkpoint、`operation_id` 与 `idempotency_key` 幂等映射 | **V1** |
| **Audit Log** | 不可篡改地记录每次工具调用、脱敏参数摘要、策略判断依据、审批人、执行结果与耗时 | **V1** |
| **Evaluation** | 沉淀评测集与回放引擎，量化工具参数准确率、成功率、越权拦截率，支持发布前自动化回归测试 | **V2**（V1 预留埋点与回放数据结构） |

### 3.3 双协议适配设计（Function Calling + MCP Server）

为避免 Function Calling 与 MCP 演进成两套割裂的系统，平台采用**“一份注册定义，双协议动态投影，统一网关执行”**的设计：

1. **工具发现（Discovery）**：
   - **Function Calling 模式**：提供 `GET /v1/tools/schemas?app_id=...&user_context=...`，先经 Policy Engine 过滤出当前用户可见的工具子集，再渲染为标准 OpenAI `tools` JSON Schema 数组。
   - **MCP Server 模式**：暴露 `POST /mcp`（Streamable HTTP）及兼容 `GET /mcp/sse` 端点。响应 `tools/list` 时同样经过 Policy Engine 裁剪，仅暴露当前会话授权的 MCP Tool 定义，并在 `annotations` 中标注 `readOnlyHint`、`destructiveHint`、`idempotentHint`。
2. **工具调用（Invocation）**：
   - 无论上游是调用 REST API `/v1/tools/execute`，还是通过 MCP 协议发起 `tools/call`，均在协议适配层提取标准化的 `ExecutionContext`（`tenant_id`, `user_id`, `roles`, `app_id`, `trace_id`, `session_id`），统一路由至 `Tool Gateway`。
3. **下游纳管（Downstream Adapters）**：
   - 支持将内部 REST/gRPC 服务注册为标准工具，也支持作为 **MCP Client** 代理外部/部门级 MCP Server，对其强制施加统一的鉴权、限流、审批和审计护栏，杜绝“MCP 直连绕过管控”。

---

## 4. 核心数据流与执行状态机

### 4.1 标准 7 步核心数据流

严格遵循平台安全执行链路，任何工具调用（含写操作）必须经过以下 7 步闭环：

```mermaid
sequenceDiagram
    autonumber
    participant App as AI 应用 / Agent 编排层
    participant LLM as 大模型 (LLM)
    participant GW as Tool Gateway
    participant POL as Policy Engine
    participant APP as Approval Service
    participant ST as State Store
    participant DS as 下游业务系统 / MCP
    participant AUD as Audit Log

    App->>LLM: 1. 传递用户请求、上下文与授权工具 Schema
    LLM-->>App: 2. 生成工具调用意图 (tool_name, args)
    App->>GW: 发起工具调用请求 (含 Context, idempotency_key)
    GW->>POL: 3. 请求策略校验 (用户/租户/角色/资源/动作/风险)
    POL-->>GW: 返回判定 (ALLOW / DENY / REQUIRE_CONFIRM / REQUIRE_APPROVAL)

    alt 判定为 DENY (越权拦截)
        GW->>AUD: 记录越权拦截日志
        GW-->>App: 返回结构化拒绝 (failed, POLICY_DENIED)
    else 4a. 只读工具 (ALLOW)
        GW->>DS: 自动执行工具调用
        DS-->>GW: 返回原始结果
        GW->>AUD: 记录审计日志
        GW-->>App: 6. 返回结构化状态 (succeeded/failed, operation_id)
    else 4b. 写操作进入 prepare / confirm / commit
        GW->>DS: [Prepare] 参数预检 & 生成影响摘要
        GW->>ST: 保存 Checkpoint & 签发 confirm_token
        GW->>APP: 5. 触发二次确认或人工审批 (若需人审)
        GW-->>App: 返回 pending (confirm_token, approval_id, summary)
        Note over App,APP: Agent 挂起等待；用户确认或审批人批准后恢复
        App->>GW: [Commit] 携带 approval_id + confirm_token + idempotency_key
        GW->>APP: 校验 approval_id & confirm_token & 参数哈希一致性
        GW->>ST: 校验 idempotency_key 幂等防重
        GW->>DS: 正式执行写操作
        DS-->>GW: 返回业务结果 / 超时
        GW->>ST: 更新 operation_id 最终状态
        GW->>AUD: 写入完整审计记录
        GW-->>App: 6. 返回结构化状态 (succeeded/failed/pending/unknown, business_id, compensation_handle)
    end

    App->>ST: 7. Agent 根据 Observation 更新状态，决定继续、停止或转人工
```

### 4.2 写操作三阶段协议（`prepare / confirm / commit`）

为了彻底防止“模型幻觉直接落库”和“审批通过后参数被篡改”，所有 L2/L3 写操作（及配置了确认策略的 L1 写操作）强制走三阶段协议：

| 阶段 | 入口动作 | 核心处理逻辑 | 关键产物 |
| :--- | :--- | :--- | :--- |
| **1. Prepare（预检）** | `phase: "prepare"` | ① 校验参数 Schema 与业务规则（如订单是否存在、余额是否足够）；<br>② 计算规范化参数摘要 `args_hash = SHA256(canonical_json(args))`；<br>③ 生成面向人类可读的**影响摘要（Impact Summary）**（如：“将为订单 ORD-102 退款 ¥1,200 至原支付渠道”）；<br>④ 在 Redis/DB 生成短时效（默认 15 分钟）一次性 `confirm_token`。 | `operation_id`<br>`confirm_token`<br>`impact_summary`<br>`approval_id`（若需人审） |
| **2. Confirm（确认/审批）** | 用户确认界面 / 审批工作台 | ① **二次确认（L2 轻度）**：前端向终端用户展示 `impact_summary`，用户点击确认，服务端将 `confirm_token` 标记为 `USER_CONFIRMED`；<br>② **人工审批（L2 重度/L3）**：`Approval Service` 创建审批单，推送至审批人；审批通过后签发不可伪造的 `approval_id`，并通过 Webhook/消息队列唤醒 Agent。 | 已激活的 `confirm_token`<br>已批准的 `approval_id` |
| **3. Commit（提交执行）** | `phase: "commit"` | ① 强制校验四元组：`operation_id` + `confirm_token`（未过期、未消费）+ `approval_id`（状态为 APPROVED）+ `idempotency_key`；<br>② **防篡改校验**：重新计算当前请求参数哈希，必须与 `prepare` 阶段的 `args_hash` 严格一致，否则直接拒绝；<br>③ 原子消费 Token 并写入幂等锁，调用下游执行。 | 结构化执行结果（`succeeded / failed / pending / unknown`） |

### 4.3 结构化执行状态机与补偿设计

平台**不假定每个操作都可回滚**，严格定义 4 种结构化返回状态及收敛路径：

```mermaid
stateDiagram-v2
    [*] --> PREPARED: prepare 预检通过
    PREPARED --> PENDING: 等待用户确认 / 人工审批
    PREPARED --> FAILED: 预检失败 / Token过期
    PENDING --> COMMITTING: 确认/审批通过，收到 commit
    PENDING --> FAILED: 审批驳回 / 审批超时

    [*] --> COMMITTING: L0/L1 自动放行工具直接执行

    COMMITTING --> SUCCEEDED: 下游明确返回成功
    COMMITTING --> FAILED: 下游明确返回失败 (业务拒单/参数错)
    COMMITTING --> PENDING: 下游受理为异步任务 (返回 task_id)
    COMMITTING --> UNKNOWN: 网络超时 / 连接断开 / 502-504 异常

    PENDING --> SUCCEEDED: 异步回调/轮询确认成功
    PENDING --> FAILED: 异步回调/轮询确认失败
    UNKNOWN --> SUCCEEDED: 查单对账确认下游已执行
    UNKNOWN --> FAILED: 查单对账确认下游未执行
    UNKNOWN --> HUMAN_HANDOFF: 无法收敛且属不可逆动作 -> 转人工接管

    SUCCEEDED --> COMPENSATED: 显式触发 compensation_handle (仅限可补偿动作)
    SUCCEEDED --> [*]
    FAILED --> [*]
    COMPENSATED --> [*]
    HUMAN_HANDOFF --> [*]
```

#### 关键状态处置规范
1. **`succeeded`**：下游明确成功，返回 `operation_id`、`business_id`；若该工具支持逆向补偿，必须返回不透明凭证 `compensation_handle`（内含业务主键与补偿元数据），否则该字段为 `null`。
2. **`failed`**：下游明确拒绝或网关拦截，返回标准 `error_code`、`retryable`（布尔值）及面向 Agent 的纠错建议（如参数格式提示）。
3. **`pending`**：处于等待审批或下游异步执行中，Agent 应挂起当前分支（保存 Checkpoint），禁止立即重复调用。
4. **`unknown`（最关键边界）**：发生在请求已发出但未收到确定响应（如 Socket Timeout）。
   - **禁止策略**：严禁对 L2/L3 写操作进行无脑自动重试！
   - **收敛策略**：优先调用工具注册时绑定的**状态查询接口（Status Query Tool）**凭 `idempotency_key` 或 `operation_id` 查证；若下游无查单接口或超时未收敛，直接返回 `unknown` 并携带 `handoff_required: true`，由 Agent 触发**转人工（Human Handoff）**。

---

## 5. 七大核心模块详细功能需求

### 5.1 Tool Registry（工具注册中心）— V1

- **工具元数据模型**：
  - 基础信息：`tool_id`、`name`（命名规范 `<domain>.<action>`）、`description`（面向 LLM 优化的语义描述）、`owner_team`、`tags`。
  - 协议与契约：`input_schema`（JSON Schema Draft-07）、`output_schema`、`protocol`（`http_rest` / `mcp_streamable_http` / `mcp_sse`）、`endpoint_config`、`auth_ref`（指向 Vault/KMS 的凭证引用，严禁明文存储密钥）。
  - 治理属性：`risk_level`（`L0/L1/L2/L3`）、`is_read_only`、`supports_prepare`、`is_compensatable`、`compensation_tool_id`、`status_query_tool_id`、`default_timeout_ms`。
- **版本管理与灰度发布**：
  - 支持语义化版本（`v1.0.0`, `v1.1.0`），同一工具允许多个版本并存；
  - 支持按 `app_id` 或流量比例灰度切换 Schema，避免破坏存量 Agent 的 Prompt 适配；
  - 生命周期状态：`DRAFT` → `ACTIVE` → `DEPRECATED`（返回废弃警告）→ `DISABLED`。
- **MCP 自动同步**：支持配置外部 MCP Server URL，定时拉取 `tools/list` 变更并生成待审核草稿（默认标记为最高风险 `L3`，需管理员人工定级后方可启用）。

### 5.2 Policy Engine（策略与权限引擎）— V1

- **权限模型（RBAC + ABAC 混合）**：
  - 评估六元组：`(Tenant, User, Role, Resource, Action, RiskLevel)` + `RuntimeContext`（时间、渠道、参数值、会话历史风险分）。
  - 策略决策结果（优先级：显式 `DENY` > `REQUIRE_APPROVAL` > `REQUIRE_CONFIRM` > `ALLOW`）。
- **细粒度控制能力**：
  - **工具可见性裁剪**：在模型看到工具列表前，过滤掉无权调用的工具（最小权限原则，同时节省 Token）。
  - **参数级条件约束（CEL / Rego 风格规则）**：例如 `tool == "order.create_refund" && args.amount > 200 => REQUIRE_APPROVAL`；`tool == "mail.send_external_email" && !args.to.endsWith("@company.com") => REQUIRE_APPROVAL`。
  - **防越权与防提示词注入**：所有身份标识（`tenant_id`, `user_id`, `dept_id`）必须由上游鉴权网关通过可信 Token 注入 `ExecutionContext`，**严禁采信 LLM 生成的参数中的 `user_id` 字段**；若参数包含目标资源 ID（如 `order_id`），网关强制在执行前做资源归属校验。

### 5.3 Tool Gateway（统一工具执行网关）— V1

- **统一执行管线（Middleware Pipeline）**：
  1. 身份解析与 Trace 注入；
  2. 工具路由与 Schema 严格校验（拦截幻觉参数与类型错误）；
  3. 幂等键检查（命中已完成的 `idempotency_key` 直接返回历史缓存结果，防重复执行）；
  4. Policy Engine 鉴权；
  5. 限流与熔断检查；
  6. 下游凭证动态注入（从 KMS/Vault 换取短期 Token）；
  7. 协议转换与执行（HTTP / MCP）；
  8. 响应清洗、PII 脱敏、结构化状态封装与 Audit 落盘。
- **稳定性治理**：
  - **分层超时**：连接超时（默认 2s）、读超时（按工具配置，只读默认 5s，写操作默认 15s）、全链路 Deadline 透传。
  - **安全重试**：仅允许对 `is_read_only == true` 或明确声明 `idempotent == true` 且错误为瞬时网络故障/429/503 的请求执行指数退避重试（最多 2 次）；写操作超时一律转 `unknown`，禁止盲目重试。
  - **熔断降级**：基于滑动窗口错误率（如 30 秒内失败率 > 50% 且请求数 ≥ 20）自动熔断下游工具，快速失败并支持配置降级提示（引导 Agent 转人工）。
  - **多维限流**：令牌桶限流，支持 `租户 + 应用`、`用户`、`单个工具`、`下游服务总 QPS` 四级配额。

### 5.4 Approval Service（审批与人工确认中心）— V1

- **审批路由策略**：
  - 根据 Policy Engine 返回的 `approval_policy_id`，路由至：终端用户二次确认、直属主管审批、财务/风控会签或客服值班组抢单。
- **审批单上下文完整性**：
  - 审批单必须展示：发起用户、原始用户诉求摘要、拟调用工具与风险等级、人类可读的 `impact_summary`、关键参数明文、预计影响范围与是否可逆标识。
- **Token 与防重放安全**：
  - `confirm_token` 与 `approval_id` 均为加密随机高熵 ID（或 HMAC 签名令牌），严格绑定 `operation_id + args_hash + tenant_id + user_id`，单次有效、过期作废。
- **超时与催办**：支持配置审批 SLA（如 30 分钟催办、2 小时自动超时关闭并回调 Agent 执行兜底策略）。

### 5.5 State Store（状态与 Checkpoint 存储）— V1

- **Agent Checkpoint 持久化**：
  - 当工具返回 `pending`（如等待人审）时，保存当前 `session_id`、`checkpoint_id`、待恢复的 `operation_id` 及编排层上下文快照，支持跨进程、跨小时无损恢复（Human-in-the-loop Resume）。
- **幂等与操作状态账本（Operation Ledger）**：
  - 以 `(tenant_id, idempotency_key)` 为唯一索引，记录 `operation_id`、`status`、`args_hash`、`business_id`、`compensation_handle`、`result_payload`。
  - 若同一 `idempotency_key` 携带不同参数重入，直接返回 `409 IDEMPOTENCY_CONFLICT` 拦截异常。

### 5.6 Audit Log（审计日志中心）— V1

- **不可篡改记录**：采用 Append-only 写入模式（异步解耦通过 Kafka 落盘，同时高风险写操作支持同步落盘确保不丢审计）。
- **记录字段规范**：
  - 标识：`audit_id`, `trace_id`, `session_id`, `operation_id`, `idempotency_key`。
  - 主体与客体：`tenant_id`, `app_id`, `user_id`, `roles`, `tool_name`, `tool_version`, `risk_level`。
  - 安全与参数：`args_summary`（PII 字段如手机号、身份证、银行卡自动掩码脱敏）、`args_hash`、`policy_decision`、`matched_policy_ids`、`approval_id`、`approver_id`。
  - 结果与性能：`status`、`business_id`、`error_code`、`latency_ms`、`retry_count`、`created_at`。
- **合规能力**：支持按租户/用户/订单号/时间范围秒级检索，支持导出 CSV/JSON 用于内外部安全审计，日志保留期默认 ≥ 180 天。

### 5.7 Evaluation（评测与回放体系）— V2

> **V1 预留**：V1 在 Audit Log 中保留脱敏后的结构化输入输出与决策快照，为 V2 无缝接入回放提供数据底座。

- **离线评测集（Golden Dataset）**：
  - 支持从线上 Audit Log 一键沉淀典型 Case（含正常样本、参数错误样本、Prompt Injection 越权攻击样本），人工标注期望的 `expected_tool`、`expected_args`、`expected_policy_decision`。
- **确定性回放引擎（Replay Engine）**：
  - 支持 **Mock Replay**（拦截下游调用，使用录制响应验证策略与 Schema 兼容性）与 **Shadow Replay**（仅对 L0 只读工具回放至测试环境比对结果差异）。
  - 每次修改 Tool Schema、Description 或 Policy 规则发布前，自动触发回归评测门禁，若越权拦截率下降或参数准确率跌破阈值则阻断发布。
- **评测指标大盘**：按应用、模型版本、工具维度可视化展示准确率、成功率、误拦截率、越权漏放率趋势。

---

## 6. 核心 API 契约与数据模型（FastAPI 规范）

### 6.1 核心 REST & MCP 接口清单

| 接口路径 | 方法 | 说明 |
| :--- | :--- | :--- |
| `/v1/tools/schemas` | `GET` | 按当前用户权限动态返回 Function Calling 格式工具列表 |
| `/v1/tools/execute` | `POST` | 统一工具执行入口（支持 `auto` / `prepare` / `commit` 阶段） |
| `/v1/operations/{operation_id}` | `GET` | 查询单次操作最新状态（用于 `pending`/`unknown` 状态收敛） |
| `/v1/operations/{operation_id}/compensate` | `POST` | 携带 `compensation_handle` 触发可补偿动作的逆向补偿 |
| `/v1/approvals/{approval_id}/decision` | `POST` | 审批人提交批准/驳回决策（或接收企微/飞书回调） |
| `/v1/confirmations/{confirm_token}/confirm` | `POST` | 终端用户完成前端二次确认 |
| `/v1/audit/logs` | `GET` | 多维度查询审计日志与调用轨迹 |
| `/mcp` | `POST / GET` | 标准 MCP Server 端点（Streamable HTTP / SSE） |

### 6.2 关键 Payload 契约示例

#### 1) 统一执行请求（`POST /v1/tools/execute` — Commit 阶段示例）
```json
{
  "phase": "commit",
  "tool_name": "order.create_refund",
  "tool_version": "1.2.0",
  "arguments": {
    "order_id": "ORD-20261130-0088",
    "refund_amount": 1200.00,
    "reason": "物流严重延误按VIP政策全额退款"
  },
  "idempotency_key": "idem_sess991_step4_ord0088",
  "operation_id": "op_01JDX9K2M4P7Q8R9S0T1",
  "confirm_token": "ctok_live_9f8a7b6c5d4e3f2a1b",
  "approval_id": "apv_20261130_0042",
  "context": {
    "session_id": "sess_991",
    "checkpoint_id": "ckpt_04",
    "app_id": "app_customer_service"
  }
}
```
> *注：`tenant_id`、`user_id`、`roles` 由 API 网关校验 JWT 后通过可信 Header 注入，不放在用户可篡改的 Body 中。*

#### 2) 统一结构化执行响应（Tool Execution Result）
```json
{
  "operation_id": "op_01JDX9K2M4P7Q8R9S0T1",
  "status": "succeeded",
  "business_id": "RF-20261130-7721",
  "compensation_handle": "comp_v1_eyJvcmRlcl9pZCI6Ik9SRC0yMDI2MTEzMC0wMDg4IiwicmVmdW5kX2lkIjoiUkYtMjAyNjExMzAtNzcyMSJ9",
  "is_compensatable": true,
  "retryable": false,
  "handoff_required": false,
  "policy_decision": "ALLOW_WITH_APPROVAL",
  "data": {
    "refund_id": "RF-20261130-7721",
    "refund_status": "PROCESSING",
    "estimated_arrival": "1-3个工作日"
  },
  "observation_summary": "订单 ORD-20261130-0088 的 ¥1,200.00 退款已成功受理，退款单号 RF-20261130-7721。",
  "latency_ms": 248,
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"
}
```

### 6.3 核心数据实体关系（ER 简图）

```mermaid
erDiagram
    TOOLS ||--o{ TOOL_VERSIONS : has
    TOOL_VERSIONS ||--o{ TOOL_OPERATIONS : executed_as
    POLICIES ||--o{ AUDIT_LOGS : evaluated_in
    TOOL_OPERATIONS ||--o| APPROVALS : may_require
    TOOL_OPERATIONS ||--o{ AUDIT_LOGS : generates
    AGENT_CHECKPOINTS ||--o{ TOOL_OPERATIONS : waits_for

    TOOLS {
        uuid id PK
        string name UK
        string domain
        string risk_level
        boolean is_read_only
        boolean is_compensatable
    }
    TOOL_OPERATIONS {
        string operation_id PK
        string tenant_id
        string idempotency_key UK
        string tool_name
        string args_hash
        string status
        string business_id
        string compensation_handle
        string confirm_token_hash
    }
    APPROVALS {
        string approval_id PK
        string operation_id FK
        string status
        string approver_id
        text impact_summary
        timestamp expires_at
    }
    AGENT_CHECKPOINTS {
        string checkpoint_id PK
        string session_id
        string tenant_id
        jsonb state_snapshot
        string waiting_operation_id
    }
    AUDIT_LOGS {
        string audit_id PK
        string trace_id
        string operation_id FK
        string tenant_id
        string user_id
        jsonb args_summary
        string policy_decision
        string result_status
        int latency_ms
        timestamp created_at
    }
```

---

## 7. 非功能需求与安全合规设计

1. **性能与吞吐 SLA**：
   - 平台网关自身额外处理延迟（鉴权 + 策略评估 + 路由 + 序列化）：P95 ≤ 30ms，P99 ≤ 80ms；
   - 平台核心链路可用性 ≥ 99.95%；支持无状态水平扩容（FastAPI + Uvicorn/Gunicorn Workers）。
2. **多租户与数据安全**：
   - 严格实行数据库逻辑隔离（所有核心查询强制携带 `tenant_id` 索引，PostgreSQL 启用 Row-Level Security 兜底）；
   - 下游 API 密钥与 OAuth Token 统一托管于 KMS/Vault，内存短时缓存，严禁写入日志；
   - 审计日志与返回给 LLM 的 Observation 均经过 PII 脱敏引擎（正则 + 字段标注），避免客户隐私数据泄露给外部模型厂商。
3. **可观测性**：
   - 全链路接入 OpenTelemetry，将 `trace_id` 从 Agent 编排层透传至 Tool Gateway 与下游业务系统；
   - 暴露 Prometheus 指标（QPS、延迟分位、错误码分布、熔断状态、审批积压数），对接告警系统。

---

## 8. 关键指标体系（KPI & SLO）

全面覆盖平台效果、安全、稳定性与运营合规 4 大维度：

| 指标分类 | 指标名称 | 计算公式 / 定义 | V1 目标基线 | 数据来源 |
| :--- | :--- | :--- | :--- | :--- |
| **一、调用效果类** | **工具选择准确率** | 评测集/抽检中模型选中正确工具次数 / 总工具调用次数 | ≥ 95% | Evaluation / 人工抽检 |
| | **参数填充准确率** | 通过 Schema 校验且业务语义正确的参数次数 / 总调用次数 | ≥ 92% | Gateway Schema 校验 + Evaluation |
| | **工具成功率** | `status == succeeded` 次数 / (总有效调用 - 策略拦截次数) | ≥ 98.5% | Audit Log |
| **二、安全与幂等类** | **高风险动作确认率** | L2/L3 写操作中完整走完确认/审批链路的比例（防绕过监控） | **100%** | Policy Engine + Audit Log |
| | **越权拦截率** | 攻防评测集中成功拦截的越权/注入请求数 / 总越权测试数 | **100%**（线上漏放 = 0） | Policy Engine + 红蓝对抗评测 |
| | **重复执行率** | 因重试/并发导致下游实际重复执行的写操作次数 / 总写操作次数 | **< 0.01%**（目标 0） | State Store 幂等表 + 业务对账 |
| **三、性能与稳定性** | **工具 P95 / P99 延迟** | 端到端工具执行耗时的 95 / 99 分位（分工具独立统计） | 网关开销 P95 ≤ 30ms；只读端到端 P95 ≤ 800ms | OpenTelemetry / Prometheus |
| | **超时率** | 触发超时进入 `failed(TIMEOUT)` 或 `unknown` 的比例 | < 0.5% | Tool Gateway |
| | **重试率** | 触发安全自动重试的调用次数 / 总可重试调用次数 | < 2% | Tool Gateway |
| **四、运营与合规类** | **人工接管率** | 因权限拒绝、审批驳回、`unknown` 异常或置信度低转人工的会话比例 | 视业务基线监控（持续优化趋势） | Agent 编排层 + State Store |
| | **错误动作率** | 实际执行后被业务投诉、需人工补偿或撤销的写操作比例 | < 0.1% | 补偿记录 + 客诉工单关联 |
| | **审计回放成功率** | 离线回放任务中能够完整复现策略决策与调用轨迹的样本比例 | ≥ 99%（V2 验收指标） | Evaluation Replay Engine |

---

## 9. 版本规划（Roadmap）与管理台规划

### 9.1 分阶段里程碑

| 阶段 | 核心目标 | 交付范围 |
| :--- | :--- | :--- |
| **V1（核心安全闭环）** | 跑通 6 类业务工具的统一接入与零信任安全执行 | • Tool Registry（元数据、版本、L0–L3 风险分级）<br>• Policy Engine（多租户 RBAC+ABAC 规则引擎）<br>• Tool Gateway（双协议 FC + MCP、超时/重试/熔断/限流）<br>• Approval Service（`prepare/confirm/commit`、企微/飞书审批对接）<br>• State Store（Checkpoint 挂起恢复、幂等账本）<br>• Audit Log（脱敏全量留痕与检索）<br>• 管理台基础版 + 6 类示范工具接入 |
| **V2（评测与高阶治理）** | 构建数据驱动的质量评测与自动化安全回归闭环 | • Evaluation 完整体系（Golden Dataset 管理、Mock/Shadow Replay 回放引擎、CI 发布门禁）<br>• 高阶指标大盘（4 大类指标全自动化归因与异常告警）<br>• 智能参数纠错建议与工具描述（Description）A/B 优化<br>• 自动化补偿编排（对支持 `compensation_handle` 的链路提供一键回退台） |

### 9.2 React / TypeScript 管理台核心页面

1. **工具市场与注册中心**：工具列表、风险等级筛选、JSON Schema 可视化编辑、版本灰度管理、MCP Server 导入向导。
2. **在线调试 Playground**：模拟不同租户/角色身份，实时测试 Function Calling 与 MCP 调用，直观查看 Policy 判定详情与 `prepare -> confirm -> commit` 全流程。
3. **策略编排中心**：可视化配置 RBAC/ABAC 规则、参数阈值条件（如退款金额阶梯）与策略模拟演练（Dry-run）。
4. **审批工作台**：待办高风险审批列表、影响摘要预览、一键批准/驳回、审批历史追踪。
5. **审计与轨迹中心**：按 `trace_id / operation_id / user_id` 检索调用链，展示脱敏参数、策略命中详情与状态流转时间轴。
6. **评测与指标大盘（V2）**：离线回放任务管理、版本前后对比报告、4 大类核心 KPI 实时监控看板。

---

## 10. 关键架构取舍与评审高频问题（Architecture Trade-offs）

> 本章节用于架构评审与技术面试中的深度探讨，阐明关键设计背后的取舍依据。

### Q1：为什么不采用 Saga / 2PC 假定所有写操作都能自动回滚？
- **现实约束**：企业工具涵盖外部邮件、短信、第三方支付打款等**物理不可逆动作**，且多数存量业务系统（老旧 ERP/CRM）并不提供标准的二阶段提交（2PC）接口。
- **架构取舍**：平台显式区分“可补偿”与“不可逆”，仅在下游具备逆向能力时返回 `compensation_handle`；对不可逆动作通过前置 `prepare + approval` 把风险挡在执行前，发生 `unknown` 时走“查单对账 → 转人工”而非盲目补偿。

### Q2：如何防止模型或中间链路在 `prepare` 审批通过后、`commit` 前篡改参数（TOCTOU 攻击）？
- **防线设计**：`prepare` 阶段对规范化后的参数计算 `args_hash`，并将其与 `operation_id`、`tenant_id`、`user_id` 绑定签发 `confirm_token` / `approval_id`。在 `commit` 阶段网关重新计算请求参数哈希，任何 1 个字节的差异（如把审批通过的退款 100 元改成 10000 元）都会直接触发 `ARGS_TAMPERED` 拦截并产生高危安全告警。

### Q3：写操作发生网络超时返回 `unknown` 时，为什么禁止网关自动重试？
- **风险分析**：网络超时无法区分“请求未到达下游”还是“下游已执行但回包丢失”。若下游未实现严格幂等，自动重试会直接导致重复退款或重复发邮件。
- **收敛机制**：强要求写操作携带 `idempotency_key` 透传给下游；发生 `unknown` 时优先调用注册的 `status_query_tool_id` 异步查单收敛状态；若下游无查单能力，则直接向 Agent 返回 `unknown` + `handoff_required: true`，转交人工核对。

### Q4：接入第三方或内部 MCP Server 时，如何防止绕过平台权限与审计？
- **管控策略**：网络层禁止 AI 应用直连业务 MCP Server（内网安全组隔离），所有流量必须经由平台 **MCP Server Gateway** 代理。新接入的 MCP 工具在 Tool Registry 中默认处于 `DRAFT` + `L3` 状态，必须经安全管理员定级并配置 Policy 后才对指定应用可见。

### Q5：高风险审批可能需要等待数小时，Agent 的执行状态如何保持不丢？
- **异步挂起恢复**：采用无状态网关 + `State Store`（PostgreSQL + Redis）保存 Agent Checkpoint。Tool Gateway 返回 `pending` 后释放当前推理连接，不占用长连接资源；待审批人操作后，`Approval Service` 通过事件总线（Kafka/Webhook）触发回调，编排层加载 Checkpoint 并携带 `approval_id` 自动进入 `commit` 阶段继续后续推理。
