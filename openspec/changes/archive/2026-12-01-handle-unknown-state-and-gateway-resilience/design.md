## Context

C6 补齐 Tool Gateway 的生产级稳定性治理（限流、熔断、只读安全重试）与分布式写操作最核心的 `unknown` 状态收敛机制，完整兑现 PRD 中“不假定每个操作可回滚、写操作超时严禁盲目重试”的架构承诺。

## Goals / Non-Goals

### Goals
- 实现进程内线程安全的 `ResilienceManager`（`services/resilience.py`），包含：
  - 滑动窗口限流器（默认 60 req/60s per `(tenant_id, tool_name)`，支持配置覆盖）；
  - 熔断器（默认连续 3 次下游异常开启 `OPEN`，冷却 30s，支持时间注入/配置覆盖便于毫秒级单测）；
  - 故障注入钩子（支持针对指定 `tool_name` 注入 `timeout` / `transient_error` / `timeout_but_committed` / `timeout_not_committed` 模拟真实生产异常）。
- 在 `AuditLog` 中补充 `retry_count: int = 0` 字段，并在 `AuditLogResponse` 中透出。
- 在 `operation_service.py` 与 `api/v1/operations.py` 中新增 `POST /v1/operations/{operation_id}/reconcile`。

### Non-Goals
- 不引入外部 Redis 依赖（以单机线程安全内存结构实现完整语义，接口可无缝替换为 Redis Lua 脚本）。

## Decisions

### 1. 故障注入的真实模拟语义
为了在自动化测试中逼真验证“下游实际已落库但回包超时”与“请求未到达下游就超时”两种经典分布式场景，在 `resilience.py` 中支持队列式故障脚本：
- `transient_timeout`：本次调用抛出 `DownstreamTimeoutError`（只读工具将自动重试消耗队列中的下一项；写操作不重试直接转 `unknown`，且查单结果为未执行 → 收敛至 `failed`）；
- `timeout_after_commit`：模拟下游实际已执行写操作并生成了 `business_id`，但在返回网关前网络断开抛出 `DownstreamTimeoutError` → 网关不重试返回 `unknown`，随后调用 `/reconcile` 查单发现下游记录存在 → 收敛至 `succeeded` 并补发 `compensation_handle`！

### 2. 限流与熔断的执行位置
- 位于 Policy Engine 校验之后、下游调用之前（避免未授权请求消耗合法租户的限流或触发下游熔断）。
