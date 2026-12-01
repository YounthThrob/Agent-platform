import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { EvalCaseItem, EvalRunReport, IdentityContext, PlatformMetrics } from "../types";

interface Props {
  identity: IdentityContext;
}

export function EvaluationView({ identity }: Props) {
  const [metrics, setMetrics] = useState<PlatformMetrics | null>(null);
  const [cases, setCases] = useState<EvalCaseItem[]>([]);
  const [latestRun, setLatestRun] = useState<EvalRunReport | null>(null);
  const [running, setRunning] = useState(false);

  const loadAll = async () => {
    const [mRes, cRes] = await Promise.all([
      apiClient.getPlatformMetrics(identity),
      apiClient.listEvalCases(identity),
    ]);
    if (mRes.ok) setMetrics(mRes.data);
    if (cRes.ok) setCases(cRes.data);
  };

  useEffect(() => {
    void loadAll();
  }, [identity]);

  const triggerReplay = async () => {
    setRunning(true);
    try {
      const res = await apiClient.runEvalReplay(identity);
      if (res.ok) {
        setLatestRun(res.data);
        await loadAll();
      }
    } finally {
      setRunning(false);
    }
  };

  const pct = (v: number | null | undefined) => (v === null || v === undefined ? "-" : `${(v * 100).toFixed(1)}%`);

  return (
    <div>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 14 }}>
          <div>
            <h2 style={{ marginBottom: 4 }}>评测回放与 KPI 指标大盘 (Evaluation · V2)</h2>
            <span className="muted">实时监控 4 大类指标并支持无副作用确定性回放发布门禁</span>
          </div>
          <div className="row">
            <button className="btn" onClick={() => void loadAll()}>
              刷新指标
            </button>
            <button className="btn btn-primary" disabled={running} onClick={() => void triggerReplay()}>
              {running ? "回放中..." : "一键执行离线回放回归"}
            </button>
          </div>
        </div>

        {metrics && (
          <div className="grid-2" style={{ gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}>
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="muted">工具成功率</div>
              <h2 style={{ margin: "6px 0" }}>{pct(metrics.tool_success_rate)}</h2>
              <div className="muted">总调用 {metrics.total_calls} 次</div>
            </div>
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="muted">参数校验通过率</div>
              <h2 style={{ margin: "6px 0" }}>{pct(metrics.param_validation_rate)}</h2>
              <div className="muted">越权拦截 {metrics.policy_denied_count} 次</div>
            </div>
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="muted">P95 / P99 延迟</div>
              <h2 style={{ margin: "6px 0" }}>
                {metrics.p95_latency_ms} / {metrics.p99_latency_ms} ms
              </h2>
              <div className="muted">
                超时率 {pct(metrics.timeout_rate)} · 重试率 {pct(metrics.retry_rate)}
              </div>
            </div>
            <div className="card" style={{ marginBottom: 0 }}>
              <div className="muted">安全回放门禁</div>
              <h2 style={{ margin: "6px 0" }}>
                {metrics.latest_eval_gate_passed === null
                  ? "未运行"
                  : metrics.latest_eval_gate_passed
                    ? "PASS ✓"
                    : "BLOCKED ✕"}
              </h2>
              <div className="muted">
                越权拦截率 {pct(metrics.latest_unauthorized_block_rate)} · 补偿 {metrics.compensated_operations}
              </div>
            </div>
          </div>
        )}
      </div>

      {latestRun && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
            <h3 style={{ marginBottom: 0 }}>
              最新回放报告 <code>{latestRun.run_id}</code>
            </h3>
            <span className={`badge ${latestRun.gate_passed ? "badge-ok" : "badge-err"}`}>
              门禁：{latestRun.gate_passed ? "PASSED" : "BLOCKED"}
            </span>
          </div>
          <div className="row" style={{ marginBottom: 12 }}>
            <span className="badge badge-muted">
              通过用例：{latestRun.passed_cases}/{latestRun.total_cases}
            </span>
            <span className="badge badge-ok">参数准确率：{pct(latestRun.param_accuracy)}</span>
            <span className="badge badge-ok">越权拦截率：{pct(latestRun.unauthorized_block_rate)}</span>
            <span className="badge badge-muted">回放成功率：{pct(latestRun.replay_success_rate)}</span>
          </div>
          <table>
            <thead>
              <tr>
                <th>用例名称</th>
                <th>工具</th>
                <th>期望 / 实际策略</th>
                <th>Schema 期望 / 实际</th>
                <th>结果</th>
              </tr>
            </thead>
            <tbody>
              {latestRun.case_results.map((r) => (
                <tr key={r.case_id}>
                  <td>
                    {r.name} {r.is_attack_case && <span className="badge badge-err">攻击样本</span>}
                  </td>
                  <td>
                    <code>{r.tool_name}</code>
                  </td>
                  <td>
                    <code>{r.expected_policy_decision}</code> → <code>{r.actual_policy_decision}</code>
                  </td>
                  <td>
                    {String(r.expected_schema_valid)} → {String(r.actual_schema_valid)}
                  </td>
                  <td>
                    <span className={`badge ${r.passed ? "badge-ok" : "badge-err"}`}>
                      {r.passed ? "PASS" : "FAIL"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="card">
        <h3>Golden Evaluation Dataset（共 {cases.length} 条）</h3>
        <table>
          <thead>
            <tr>
              <th>用例名称</th>
              <th>角色</th>
              <th>工具</th>
              <th>期望策略</th>
              <th>类型</th>
            </tr>
          </thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.case_id}>
                <td>{c.name}</td>
                <td>
                  <code>{c.caller_roles.join(", ")}</code>
                </td>
                <td>
                  <code>{c.tool_name}</code>
                </td>
                <td>
                  <code>{c.expected_policy_decision}</code>
                </td>
                <td>
                  <span className={`badge ${c.is_attack_case ? "badge-err" : "badge-muted"}`}>
                    {c.is_attack_case ? "越权攻击样本" : "功能回归样本"}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
