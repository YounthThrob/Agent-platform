# agent-checkpoints Specification

## Purpose

Defines State Store persistence for Agent execution checkpoints so AI applications can suspend multi-step sessions while waiting for asynchronous human approvals and seamlessly resume execution after approval decisions.

## Requirements

### Requirement: Save and query suspended Agent checkpoints
系统 SHALL 提供 `POST /v1/checkpoints` 与 `GET /v1/checkpoints/{checkpoint_id}`（以及按 `session_id` 检索），允许 AI 应用在收到 `pending` 响应后持久化当前会话状态快照（`state_snapshot`）及关联的 `waiting_operation_id`、`waiting_approval_id`，并强制按 `X-Tenant-Id` 租户隔离。

#### Scenario: Save checkpoint while waiting for approval and inspect readiness
- **WHEN** AI 应用在大额退款返回 `pending` 后调用 `POST /v1/checkpoints` 保存上下文快照，随后查询 `GET /v1/checkpoints/{checkpoint_id}`
- **THEN** 系统 SHALL 返回 `status: "SUSPENDED"`、完整 `state_snapshot`、当前 `approval_status: "PENDING"` 及 `ready_to_resume: false`

### Requirement: Resume suspended Agent checkpoint after approval decision
系统 SHALL 提供 `POST /v1/checkpoints/{checkpoint_id}/resume` 接口，仅当关联审批单处于 `"APPROVED"` 状态时允许恢复并返回保存的 `state_snapshot` 供编排层继续 `commit`；若审批仍待办则拒绝恢复，若已驳回/过期则将 Checkpoint 标记为 `"FAILED"`。

#### Scenario: Resume checkpoint successfully once approval is approved
- **WHEN** 审批人批准关联审批单后，AI 应用调用 `POST /v1/checkpoints/{checkpoint_id}/resume`
- **THEN** 系统 SHALL 返回 `200 OK`，Checkpoint 状态更新为 `"RESUMED"`，并返回原始 `state_snapshot`、`waiting_operation_id` 与 `waiting_approval_id`

#### Scenario: Block resume while approval is pending or mark failed when rejected
- **WHEN** 审批单仍为 `PENDING` 或已被 `REJECTED` 时调用 `POST /v1/checkpoints/{checkpoint_id}/resume`
- **THEN** `PENDING` 时 SHALL 返回 `409 Conflict`（`CHECKPOINT_NOT_READY`）；`REJECTED` 时 SHALL 将 Checkpoint 标记为 `"FAILED"` 并返回 `409 Conflict`（`CHECKPOINT_APPROVAL_FAILED`）
