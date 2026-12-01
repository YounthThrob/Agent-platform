## Why

AI 应用在企业场景中不仅需要查询数据，还需要执行创建工单、更新销售商机、保存邮件草稿等低风险写操作（L1）。由于大模型重试、网络抖动或编排层重复触发，写操作如果没有幂等账本保护极易产生重复工单或脏数据；同时当 Agent 发现后续步骤失败或误操作时，需要通过显式、受控的补偿句柄撤销可逆写操作，而不是盲目假定所有操作都可自动回滚。

## What Changes

本 Change 对应项目切片 **C3**：**AI 应用可以携带幂等键安全执行低风险写操作（建工单/更新商机/存草稿），并在需要时通过补偿句柄撤销已执行动作**。

核心交付内容：
- 建立 **State Store 幂等与操作账本**（`tool_operations` 表）：以 `(tenant_id, idempotency_key)` 为唯一键，持久化 `operation_id`、`args_hash`、`status`、`business_id`、`compensation_handle` 与执行快照。
- 放开 **L1 低风险写操作**经由 `POST /v1/tools/execute` 执行：强制要求携带 `idempotency_key`；同键同参重放直接返回历史缓存结果而不重复调用下游；同键异参返回 `409 IDEMPOTENCY_CONFLICT`；L2/L3 高风险写操作仍被拦截在自动执行之外。
- 内置 **3 个低风险写操作 Mock 业务适配器（含补偿实现）**：
  - `ticket.create_issue`（创建工单 → 补偿：取消/关闭工单）
  - `crm.update_opportunity_stage`（更新商机阶段并保存变更前快照 → 补偿：恢复至原阶段）
  - `mail.draft_email`（保存邮件草稿 → 补偿：删除草稿）
- 新增操作查询与补偿接口：
  - `GET /v1/operations/{operation_id}`（按租户隔离查询操作最新状态）
  - `POST /v1/operations/{operation_id}/compensate`（校验 `compensation_handle` 执行逆向补偿，流转至 `compensated` 状态并写入审计日志）

## Capabilities

### New Capabilities
- `idempotent-writes`: 低风险写操作幂等账本（防重放与同键异参冲突检测）、操作状态查询以及基于 `compensation_handle` 的显式逆向补偿机制。

### Modified Capabilities
- `tool-execution`: 将写操作守卫从“拦截全部写操作”演进为“放行携带 `idempotency_key` 的 L1 低风险写操作，继续拦截 L2/L3 高风险写操作”。

## Impact

- 新增 `models/operation.py`、`schemas/operation.py`、`adapters/mock_writes.py`、`services/operation_service.py`、`api/v1/operations.py`。
- 扩展 `services/gateway_service.py` 与 `main.py`，并更新 `tests/test_tool_execution.py` 适配新守卫语义（L2/L3 仍被拦截）。
- **不在本 Change 范围内（Out of Scope）**：L2/L3 高风险写操作的 `prepare/confirm/commit` 与二次确认（C4）、人工审批与 Checkpoint（C5）、熔断限流与 `unknown` 对账（C6）。
