## Context

C3 在 C1/C2 的基础上引入 **State Store 操作账本（`tool_operations`）**，首次放开 L1 低风险写操作（`ticket.create_issue`、`crm.update_opportunity_stage`、`mail.draft_email`）通过 `POST /v1/tools/execute` 执行，同时保障严格幂等与显式可补偿能力。

## Goals / Non-Goals

### Goals
- 新增 `ToolOperation` ORM 模型（表 `tool_operations`），建立 `(tenant_id, idempotency_key)` 唯一约束，记录操作全生命周期状态（`succeeded` / `failed` / `compensated`，并预留 `prepared` / `pending` / `unknown` 字段供 C4–C6 直接复用）。
- 在 `gateway_service.py` 中对 L1 低风险写操作实施：Policy 校验 → 必填 `idempotency_key` 校验 → JSON Schema 校验 → 幂等账本查重/冲突检测 → 下游写适配器执行 → 账本落盘与 `compensation_handle` 签发 → Audit 落盘。
- 实现内存态可重置的 3 个低风险写操作 Mock 适配器（`adapters/mock_writes.py`），支持正向执行与逆向补偿（且可验证状态真实回退，例如商机阶段恢复原值、工单状态变为 `CANCELLED`、草稿被删除）。
- 提供 `GET /v1/operations/{operation_id}` 与 `POST /v1/operations/{operation_id}/compensate`。

### Non-Goals
- 不开放 L2/L3 高风险写操作执行（仍由 `HIGH_RISK_WRITE_REQUIRES_PREPARE` 守卫拦截，留待 C4/C5）。
- 不实现分布式锁（SQLite/PostgreSQL 唯一索引 + 事务回滚捕获 `IntegrityError` 保障并发幂等）。

## Decisions

### 1. `tool_operations` 表结构设计（兼顾 C4–C6 演进）
- 核心列：`operation_id (PK)`、`tenant_id`、`user_id`、`idempotency_key`、`tool_name`、`tool_version`、`risk_level`、`args_hash`、`status`、`business_id`、`is_compensatable`、`compensation_handle`、`compensation_payload (JSON)`、`result_payload (JSON)`、`compensated_at`、`created_at`、`updated_at`。
- 唯一约束：`UniqueConstraint("tenant_id", "idempotency_key", name="uq_operations_tenant_idempotency")`。

### 2. 幂等校验与同键异参冲突判定
- 在通过 Policy 与 Schema 校验后，查询 `(ctx.tenant_id, payload.idempotency_key)`：
  - 若不存在：正常执行下游写操作并落盘 `ToolOperation`；
  - 若已存在且 `existing.tool_name == tool.name` 且 `existing.args_hash == args_hash`：直接反序列化 `existing.result_payload` 返回 `200 OK`（不重复触发下游，且记录一条带 `IDEMPOTENT_REPLAY` 标记或正常审计日志）；
  - 若已存在但 `existing.tool_name != tool.name` 或 `existing.args_hash != args_hash`：返回 `409 Conflict`（`IDEMPOTENCY_CONFLICT`）并记录审计日志。

### 3. `compensation_handle` 生成与校验
- 对于 `is_compensatable == True` 且执行成功的写操作，生成高熵不透明句柄 `comp_<uuid_hex>` 并连同逆向所需元数据 `compensation_payload`（如工单号、商机变更前阶段 `previous_stage`、草稿 ID）持久化在 `tool_operations` 中。
- 补偿接口严格比对请求传入的 `compensation_handle` 与账本中保存的句柄（常量时间比对 `hmac.compare_digest`），防止伪造或误补偿。
