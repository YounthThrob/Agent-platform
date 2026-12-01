## 1. Evaluation 数据模型与 Schema

- [x] 1.1 实现 `backend/app/models/evaluation.py`（`EvalCase` 与 `EvalRun`）并在 `database.py` 与 `tests/conftest.py` 中注册
- [x] 1.2 实现 `backend/app/schemas/evaluation.py`（`EvalCaseCreate`、`EvalCaseResponse`、`EvalRunRequest`、`EvalRunResponse`、`PlatformMetricsResponse`）

## 2. 回放引擎、KPI 聚合服务与 API 路由

- [x] 2.1 实现 `backend/app/services/evaluation_service.py`（评测集 CRUD、从审计日志沉淀用例、无副作用确定性回放引擎与发布门禁判定、4 大类 KPI 聚合计算）
- [x] 2.2 在 `backend/app/seed/demo_data.py` 中补充 4 条开箱即用的示范评测用例
- [x] 2.3 实现 `backend/app/api/v1/evaluation.py` 并挂载至 `backend/app/main.py`

## 3. 前端 Evaluation & KPI 大盘视图

- [x] 3.1 扩展 `frontend/src/types.ts`、`frontend/src/api/client.ts` 与 `frontend/src/App.tsx`，实现 `frontend/src/components/EvaluationView.tsx`（4 大类 KPI 指标卡 + 一键运行离线回放与门禁报告）

## 4. 全量测试与构建验收

- [x] 4.1 编写 `backend/tests/test_evaluation_replay.py`（覆盖从审计沉淀用例、回放通过门禁 `gate_passed=True`、放宽策略导致攻击漏放触发 `gate_passed=False`、KPI 指标聚合准确性）
- [x] 4.2 运行 `backend/.venv/Scripts/pytest.exe -v` 与 `frontend` `npm run build`，验证全量测试与生产构建全部通过
