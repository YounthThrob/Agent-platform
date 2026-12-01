# approval-workflow Specification

## Purpose

Defines parameter-based risk routing to asynchronous human approval, approval lifecycle management (list, approve, reject, expire), and mandatory approval_id verification during high-risk tool commits.

## Requirements

### Requirement: Route threshold-exceeding high-risk actions to Approval Service
当高风险写操作在 `phase: "prepare"` 命中参数级风控审批条件（如 `order.create_refund` 且 `refund_amount > 200`，或 `ticket.escalate_p0`）时，网关 MUST 自动创建审批单，返回 `status: "pending"`、`policy_decision: "REQUIRE_APPROVAL"` 以及 `approval_id`、`confirm_token` 与 `impact_summary`。

#### Scenario: Large refund triggers asynchronous human approval
- **WHEN** `support_agent` 对 `order.create_refund` 以 `phase: "prepare"` 申请退款 `1200.0` 元（超过 ¥200 阈值）
- **THEN** 系统 SHALL 返回 `200 OK`，`status: "pending"`、`policy_decision: "REQUIRE_APPROVAL"`，并生成非空 `approval_id` 与 `confirm_token`

#### Scenario: Small refund stays on user confirmation flow
- **WHEN** `support_agent` 对 `order.create_refund` 以 `phase: "prepare"` 申请退款 `150.0` 元（≤ ¥200）
- **THEN** 系统 SHALL 返回 `policy_decision: "REQUIRE_CONFIRM"` 且 `approval_id` 为 `null`，保持二次确认流程兼容

### Requirement: Allow authorized approvers to list and decide pending approvals
系统 SHALL 提供 `GET /v1/approvals` 与 `POST /v1/approvals/{approval_id}/decision` 接口（强制按 `X-Tenant-Id` 租户隔离），允许具备审批角色的业务审批人批准（`APPROVE`）或驳回（`REJECT`）待办审批单，并禁止发起人自审（非 `admin` 角色）及重复审批。

#### Scenario: Approver approves pending high-risk action
- **WHEN** 同租户下具备 `manager` 角色的审批人调用 `POST /v1/approvals/{approval_id}/decision` 提交 `decision: "APPROVE"`
- **THEN** 审批单状态 SHALL 更新为 `"APPROVED"`，写入审批审计日志，且关联操作可携带 `approval_id` 进入 `commit`

#### Scenario: Reject self-approval, unauthorized role, expired, or already decided approval
- **WHEN** 发起人本人（非 admin）尝试自审、无审批角色用户尝试审批、审批单已过期或已完成决策
- **THEN** 系统 SHALL 分别返回 `403`（`SELF_APPROVAL_FORBIDDEN` / `APPROVER_ROLE_REQUIRED`）、`410`（`APPROVAL_EXPIRED`）或 `409`（`APPROVAL_ALREADY_DECIDED`）

### Requirement: Enforce approval_id triple verification on commit
对于要求人工审批的操作（`requires_approval: true`），`phase: "commit"` MUST 强校验 `approval_id`、`confirm_token`、`idempotency_key` 与 `args_hash`；未经批准或已驳回/过期的审批单绝不允许提交执行。

#### Scenario: Commit succeeds after approval with full credentials
- **WHEN** 审批人批准后，调用方携带 `operation_id`、`approval_id`、`confirm_token`、`idempotency_key` 与原始参数发起 `phase: "commit"`
- **THEN** 系统 SHALL 执行业务写操作并返回 `200 OK`、`status: "succeeded"`、`policy_decision: "ALLOW_WITH_APPROVAL"`

#### Scenario: Block commit when approval is pending or rejected
- **WHEN** 审批单仍处于 `PENDING` 或已被 `REJECTED` 时调用 `phase: "commit"`
- **THEN** 系统 SHALL 返回 `403 Forbidden`（`APPROVAL_PENDING` 或 `APPROVAL_REJECTED`），且不执行下游写操作
