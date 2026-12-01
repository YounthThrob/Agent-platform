## Why

在工具 Schema 变更、Policy 规则调整或新模型上线之前，如果缺乏离线评测集和确定性回放门禁，很容易引入“参数校验大面积失败”或“越权规则回归漏放”的线上事故。作为 PRD 规划的 V2 压轴模块，Evaluation 体系将 Audit Log 与回归测试闭环打通，实现数据驱动的工具质量与安全治理。

## What Changes

本 Change 对应项目最终切片 **C9**：**算法与评测工程师可以从审计日志沉淀评测集并执行确定性回放测试，量化参数准确率、工具成功率与越权拦截率**。

核心交付内容：
- 新增 **Evaluation 评测集与回放引擎后端**：
  - `POST /v1/eval/cases`、`POST /v1/eval/cases/from-audit/{audit_id}`、`GET /v1/eval/cases`（租户隔离的 Golden Dataset 管理，支持从审计日志一键沉淀，并内置示范攻击与正常评测用例）；
  - `POST /v1/eval/runs`、`GET /v1/eval/runs`（确定性无副作用 Mock Replay 回放引擎：重放 Tool Registry + Policy Engine + JSON Schema + 审批路由，计算**参数准确率、策略一致率、越权拦截率、回放成功率**并执行发布阈值门禁 `gate_passed`）；
  - `GET /v1/eval/metrics`（从审计与操作账本实时聚合 4 大类 KPI：工具成功率、越权拦截数、P95/P99 延迟、超时率、重试率、人工接管/补偿率等）。
- 在前端治理台新增 **Evaluation & KPI 大盘视图**（`EvaluationView.tsx`）：可视化展示 4 大类 KPI 指标、一键触发确定性回放测试并查看门禁结果。

## Capabilities

### New Capabilities
- `evaluation-replay`: 离线评测集沉淀与管理、无副作用确定性回放测试、发布阈值门禁以及 4 大类平台 KPI 指标实时聚合。

### Modified Capabilities
- 无（向后兼容 C1–C8 全部功能）。

## Impact

- 后端新增 `models/evaluation.py`、`schemas/evaluation.py`、`services/evaluation_service.py`、`api/v1/evaluation.py`、`tests/test_evaluation_replay.py`。
- 前端新增 `frontend/src/components/EvaluationView.tsx` 并在 `App.tsx` 与 `api/client.ts` 中集成。
