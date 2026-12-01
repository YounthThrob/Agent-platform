## Context

C5 将 **Policy Engine（参数级风控）+ Approval Service（异步人审）+ State Store（Agent Checkpoint 挂起恢复）** 三大核心模块完整串联，落地 PRD 第 2.3 节“VIP 客户大额订单退款审批 + Agent 挂起恢复”的端到端架构闭环。

## Goals / Non-Goals

### Goals
- 在 `PolicyService` 中实现清晰的参数级审批路由规则 `evaluate_approval_requirement(tool, arguments)`：
  - `order.create_refund` 且 `refund_amount > 200` → 需要 `["manager", "finance", "admin"]` 审批
  - `ticket.escalate_p0` → 需要 `["manager", "oncall_lead", "admin"]` 审批
- 新增 `ApprovalRecord`（表 `approvals`）与 `AgentCheckpoint`（表 `agent_checkpoints`）ORM 模型。
- 扩展 `ToolOperation` 增加 `requires_approval: bool`、`approval_id: str | None`，扩展 `ToolExecutionResult` 增加可选 `approval_id: str | None`。
- 实现 `approvals` 路由（`GET /v1/approvals`、`GET /v1/approvals/{approval_id}`、`POST /v1/approvals/{approval_id}/decision`）与 `checkpoints` 路由（`POST /v1/checkpoints`、`GET /v1/checkpoints`、`GET /v1/checkpoints/{checkpoint_id}`、`POST /v1/checkpoints/{checkpoint_id}/resume`）。
- 在 `demo_data.py` 中补充 `manager` 角色策略，便于演示与验收。

### Non-Goals
- 不集成真实企微/飞书 HTTP Webhook 回调（以标准 REST 回调端点 `POST /v1/approvals/{approval_id}/decision` 承接）。

## Decisions

### 1. 审批通过与 `confirm_token` 的协同关系
- 当 `prepare` 触发 `REQUIRE_APPROVAL` 时，依然生成 `confirm_token`（用于 `commit` 时防重放与绑定操作），同时创建 `ApprovalRecord`（状态 `PENDING`）。
- 审批人批准后，`ApprovalRecord.status` 变为 `APPROVED`，同时将 `ToolOperation.status` 置为 `approved`；`commit` 阶段检查 `requires_approval == True` 时，强制要求 `payload.approval_id == op.approval_id` 且 `approval.status == "APPROVED"`，并且依然校验 `confirm_token` 哈希、有效期、`idempotency_key` 与 `args_hash` 防篡改。
- 若审批人驳回，`ApprovalRecord.status` 变为 `REJECTED`，`ToolOperation.status` 置为 `failed`，后续 `commit` 立即返回 `403 APPROVAL_REJECTED`。

### 2. 防自审原则（Separation of Duties）
- 普通角色（如同时拥有 `support_agent` 和 `manager` 的发起人）禁止审批自己发起的操作（`approval.requester_id == ctx.user_id` 返回 `403 SELF_APPROVAL_FORBIDDEN`）；仅 `admin` 角色允许在应急/演练场景下豁免，体现企业级合规设计。
