## Context

C9 完成图片与 PRD 中的最后一个核心模块 **Evaluation**，将前序 C1–C8 沉淀的 `AuditLog`、`ToolOperation`、`PolicyEngine` 与 `ToolRegistry` 转化为可量化的质量评测与安全回归门禁，并在前端管理台中提供直观的 KPI & Replay 大盘。

## Goals / Non-Goals

### Goals
- 新增 `EvalCase`（表 `eval_cases`）与 `EvalRun`（表 `eval_runs`）ORM 模型。
- 无副作用确定性回放（Mock Replay）：
  - 直接复用 `registry_service` 查找最新 `ACTIVE` 工具、`policy_service.evaluate_execution` 评估权限、`gateway_service._validate_arguments` 校验 Schema、`policy_service.evaluate_approval_requirement` 校验审批路由；
  - 全程只读、不落写操作账本、不修改任何下游 Mock 数据状态。
- 实时 KPI 指标聚合：准确计算 P95/P99 延迟分位数、有效调用成功率、越权拦截计数、超时率、重试率、补偿率。
- 在 `demo_data.py` 中补充 4 条开箱即用的示范评测用例（覆盖正常 L0/L1 查询、非法参数样本、销售越权退款攻击样本、大额退款触发审批样本），方便前端打开 Evaluation 大盘即可一键回放演示！

### Non-Goals
- 不对接外部 LLM 推理生成模型调用（本平台评测聚焦工具治理侧的策略准确度、Schema 校验与回放确定性）。
