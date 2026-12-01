# evaluation-replay Specification

## Purpose

Defines the V2 Evaluation and Replay subsystem for curating golden test cases from audit logs, running side-effect-free deterministic replays to measure parameter accuracy, unauthorized block rate, and replay success rate with release gates, and aggregating platform KPI metrics.

## Requirements

### Requirement: Curate golden evaluation cases directly or from audit logs
系统 SHALL 提供 `POST /v1/eval/cases`、`POST /v1/eval/cases/from-audit/{audit_id}` 与 `GET /v1/eval/cases` 接口（强制按 `X-Tenant-Id` 租户隔离），支持评测工程师创建正常样本或越权攻击样本，或从历史审计日志一键沉淀评测用例。

#### Scenario: Promote an audit log entry into an evaluation case
- **WHEN** 管理员调用 `POST /v1/eval/cases/from-audit/{audit_id}` 将一条已记录的 `POLICY_DENIED` 审计日志沉淀为越权攻击样本
- **THEN** 系统 SHALL 返回 `201 Created`，自动继承该审计记录的工具名、角色、参数与期望策略决策（`DENY`），并标记 `is_attack_case: true`

### Requirement: Execute deterministic side-effect-free replay with release gate
系统 MUST 提供 `POST /v1/eval/runs` 接口，对当前租户评测集执行无副作用的确定性回放（重新评估 Policy Engine、JSON Schema 参数校验与高风险审批路由，绝不触发下游写操作落库），计算 `param_accuracy`、`unauthorized_block_rate`、`replay_success_rate` 与 `gate_passed`。

#### Scenario: Replay passes gate when unauthorized block rate is 100% and accuracy meets threshold
- **WHEN** 评测集包含合法调用与越权攻击样本，且所有攻击样本均被 Policy Engine 拦截、参数校验结果符合预期
- **THEN** 回放报告 SHALL 返回 `unauthorized_block_rate: 1.0`、`replay_success_rate: 1.0`、`gate_passed: true`，且不产生任何真实写操作副作用

#### Scenario: Replay fails gate when an attack case is mistakenly allowed
- **WHEN** 某条标记为 `is_attack_case: true`（期望 `DENY`）的用例在当前策略下被误判为 `ALLOW`
- **THEN** 回放报告 SHALL 返回 `unauthorized_block_rate < 1.0` 与 `gate_passed: false` 阻断发布

### Requirement: Aggregate platform KPI metrics across four dimensions
系统 SHALL 提供 `GET /v1/eval/metrics` 接口（按 `X-Tenant-Id` 隔离），基于审计日志与操作账本实时计算工具成功率、越权拦截数、P95/P99 延迟、超时率、重试率、补偿率及最新回放门禁指标。

#### Scenario: Query KPI metrics after mixed tool executions
- **WHEN** 租户内发生过成功调用、越权拦截与参数错误调用后查询 `GET /v1/eval/metrics`
- **THEN** 系统 SHALL 返回包含 `total_calls`、`tool_success_rate`、`policy_denied_count`、`p95_latency_ms`、`p99_latency_ms`、`timeout_rate`、`retry_rate` 的结构化指标对象
