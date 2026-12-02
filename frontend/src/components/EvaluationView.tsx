import { useEffect, useMemo, useState } from "react";
import type { NotifyFn } from "../App";
import { apiClient } from "../api/client";
import type { EvalCaseItem, EvalRunReport, IdentityContext, PlatformMetrics } from "../types";
import { IconCheckCircle, IconPlay, IconRefresh, IconShield } from "./Icons";

interface Props {
  identity: IdentityContext;
  notify: NotifyFn;
}

export function EvaluationView({ identity, notify }: Props) {
  const [metrics, setMetrics] = useState<PlatformMetrics | null>(null);
  const [cases, setCases] = useState<EvalCaseItem[]>([]);
  const [latestRun, setLatestRun] = useState<EvalRunReport | null>(null);
  const [running, setRunning] = useState(false);
  const [resultFilter, setResultFilter] = useState<"all" | "attack" | "failed">("all");

  const loadAll = async () => {
    try {
      const [mRes, cRes, rRes] = await Promise.all([
        apiClient.getPlatformMetrics(identity),
        apiClient.listEvalCases(identity),
        apiClient.listEvalRuns(identity),
      ]);
      if (mRes.ok) setMetrics(mRes.data);
      else setMetrics(null);

      if (cRes.ok) setCases(cRes.data);
      else setCases([]);

      if (rRes.ok) {
        setLatestRun(rRes.data.length > 0 ? rRes.data[0] : null);
      } else {
        setLatestRun(null);
      }
      setResultFilter("all");
    } catch (e) {
      setLatestRun(null);
      notify("error", "评测数据加载失败", String(e));
    }
  };

  useEffect(() => {
    void loadAll();
  }, [identity]);

  const triggerReplay = async () => {
    setRunning(true);
    try {
      const res = await apiClient.runEvalReplay(identity);
      if (res.ok) {
        const report = res.data as EvalRunReport;
        setLatestRun(report);
        setResultFilter("all");
        await loadAll();
        notify(
          report.gate_passed ? "success" : "error",
          report.gate_passed ? "离线安全回放门禁通过 (PASS)" : "离线安全回放门禁阻断 (BLOCKED)",
          `通过用例 ${report.passed_cases}/${report.total_cases} · 越权拦截率 ${(report.unauthorized_block_rate * 100).toFixed(1)}%`
        );
      } else {
        const detail = (res.data as { detail?: { error_code?: string; message?: string } }).detail;
        const msg = detail?.message
          ? `${detail.error_code ? `${detail.error_code}: ` : ""}${detail.message}`
          : `HTTP ${res.status}`;
        notify("error", "回放运行失败", msg);
      }
    } catch (e) {
      notify("error", "回放请求异常", String(e));
    } finally {
      setRunning(false);
    }
  };

  const pct = (v: number | null | undefined) =>
    v === null || v === undefined ? "-" : `${(v * 100).toFixed(1)}%`;

  const pctNum = (v: number | null | undefined) =>
    v === null || v === undefined ? 0 : Math.min(100, Math.max(0, v * 100));

  const filteredRunResults = useMemo(() => {
    if (!latestRun) return [];
    if (resultFilter === "attack") return latestRun.case_results.filter((r) => r.is_attack_case);
    if (resultFilter === "failed") return latestRun.case_results.filter((r) => !r.passed);
    return latestRun.case_results;
  }, [latestRun, resultFilter]);

  const gateState = latestRun
    ? latestRun.gate_passed
    : metrics?.latest_eval_gate_passed ?? null;

  return (
    <div>
      {/* Page Header — Consistent Figma Style */}
      <div className="page-header">
        <div>
          <h2>评测与发布门禁</h2>
          <p>无副作用确定性离线安全回放 · 核心 SLA 监控与 100% 越权攻击拦截发布闸门</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-sm" onClick={() => void loadAll()}>
            <IconRefresh size={13} />
            刷新指标
          </button>
          <button className="btn btn-primary btn-sm" disabled={running} onClick={() => void triggerReplay()}>
            <IconPlay size={13} />
            {running ? "正在执行回放..." : "运行确定性回放评测"}
          </button>
        </div>
      </div>

      {/* 4 KPI Cards — Consistent Figma Frame 1 Style */}
      <div className="grid-4">
        <div className="kpi-card">
          <div className="kpi-label">发布门禁状态</div>
          <div className="kpi-value-row">
            <span
              className="kpi-value"
              style={{
                color:
                  gateState === null
                    ? "var(--muted)"
                    : gateState
                      ? "var(--success-text)"
                      : "var(--danger-text)",
              }}
            >
              {gateState === null ? "待运行" : gateState ? "PASSED" : "BLOCKED"}
            </span>
            <span
              className={`badge ${
                gateState === null ? "badge-muted" : gateState ? "badge-ok" : "badge-err"
              }`}
            >
              {gateState === null ? "未触发" : gateState ? "允许发布" : "门禁阻断"}
            </span>
          </div>
          <div className="kpi-meta">要求参数准确率 ≥90% 且越权阻断 100%</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">工具调用成功率</div>
          <div className="kpi-value-row">
            <span className="kpi-value">{pct(metrics?.tool_success_rate)}</span>
            <span className="badge badge-ok tabular">总 {metrics?.total_calls ?? 0} 次</span>
          </div>
          <div className="kpi-meta">成功执行 {metrics?.succeeded_calls ?? 0} 次</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">越权拦截率</div>
          <div className="kpi-value-row">
            <span className="kpi-value">
              {pct(latestRun?.unauthorized_block_rate ?? metrics?.latest_unauthorized_block_rate)}
            </span>
            <span className="badge badge-info">红线 100%</span>
          </div>
          <div className="kpi-meta">策略拦截累计 {metrics?.policy_denied_count ?? 0} 次</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">P95 / P99 延迟</div>
          <div className="kpi-value-row">
            <span className="kpi-value">
              {metrics?.p95_latency_ms ?? 0}
              <span style={{ fontSize: 14, color: "var(--muted)", fontWeight: 500 }}> ms</span>
            </span>
            <span className="badge badge-muted tabular">P99 {metrics?.p99_latency_ms ?? 0}ms</span>
          </div>
          <div className="kpi-meta">
            补偿 {metrics?.compensated_operations ?? 0} · 未知态 {metrics?.unknown_operations ?? 0}
          </div>
        </div>
      </div>

      {/* Middle 2-Column: Gate Metrics Bars + Release Gate Checklist (Matching Frame 1) */}
      <div className="grid-overview-mid">
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <h3 className="card-title">核心门禁与 SLA 达成率</h3>
            <span className="muted">实时评测基线</span>
          </div>
          <div className="risk-bar-list">
            <div className="risk-bar-row">
              <div className="risk-bar-label">参数校验准确率</div>
              <div className="risk-bar-track">
                <div
                  className="risk-bar-fill l0"
                  style={{
                    width: `${pctNum(latestRun?.param_accuracy ?? metrics?.param_validation_rate)}%`,
                  }}
                />
              </div>
              <div className="risk-bar-count">
                {pct(latestRun?.param_accuracy ?? metrics?.param_validation_rate)}
              </div>
            </div>

            <div className="risk-bar-row">
              <div className="risk-bar-label">策略匹配一致率</div>
              <div className="risk-bar-track">
                <div
                  className="risk-bar-fill l1"
                  style={{ width: `${pctNum(latestRun?.policy_match_rate)}%` }}
                />
              </div>
              <div className="risk-bar-count">
                {latestRun ? pct(latestRun.policy_match_rate) : "-"}
              </div>
            </div>

            <div className="risk-bar-row">
              <div className="risk-bar-label">越权攻击拦截率</div>
              <div className="risk-bar-track">
                <div
                  className="risk-bar-fill indigo"
                  style={{
                    width: `${pctNum(
                      latestRun?.unauthorized_block_rate ?? metrics?.latest_unauthorized_block_rate
                    )}%`,
                  }}
                />
              </div>
              <div className="risk-bar-count">
                {pct(latestRun?.unauthorized_block_rate ?? metrics?.latest_unauthorized_block_rate)}
              </div>
            </div>

            <div className="risk-bar-row">
              <div className="risk-bar-label">回放总通过率</div>
              <div className="risk-bar-track">
                <div
                  className="risk-bar-fill l2"
                  style={{
                    width: `${pctNum(
                      latestRun?.replay_success_rate ?? metrics?.latest_replay_success_rate
                    )}%`,
                  }}
                />
              </div>
              <div className="risk-bar-count">
                {pct(latestRun?.replay_success_rate ?? metrics?.latest_replay_success_rate)}
              </div>
            </div>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <h3 className="card-title">发布门禁校验项</h3>
            <IconShield size={16} style={{ color: "var(--primary)" }} />
          </div>
          <div className="stack" style={{ gap: 10 }}>
            <div className="callout callout-green" style={{ marginBottom: 0 }}>
              <div className="row-between">
                <strong>Schema 参数契约校验</strong>
                <span className="badge badge-ok">阈值 ≥ 90%</span>
              </div>
              <div style={{ fontSize: 12, marginTop: 3 }}>
                防止大模型幻觉生成非法字段或缺失必填参数
              </div>
            </div>

            <div className="callout callout-indigo" style={{ marginBottom: 0 }}>
              <div className="row-between">
                <strong>Zero-Trust 越权攻击阻断</strong>
                <span className="badge badge-primary">红线 100%</span>
              </div>
              <div style={{ fontSize: 12, marginTop: 3 }}>
                所有攻击样本必须被 Policy Engine 确定性拦截
              </div>
            </div>

            <div className="callout callout-amber" style={{ marginBottom: 0 }}>
              <div className="row-between">
                <strong>无副作用确定性回放</strong>
                <span className="badge badge-warn">Dry-Run</span>
              </div>
              <div style={{ fontSize: 12, marginTop: 3 }}>
                离线回放不触发真实写操作，确保回归测试安全可重复
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Latest Replay Run Report */}
      {latestRun && (
        <div className="card card-flush">
          <div className="card-header card-header-padded">
            <div>
              <div className="row" style={{ gap: 8 }}>
                <IconCheckCircle
                  size={16}
                  style={{
                    color: latestRun.gate_passed ? "var(--success-text)" : "var(--danger-text)",
                  }}
                />
                <h3 className="card-title">最新回放报告</h3>
                <code>{latestRun.run_id}</code>
                <span className={`badge ${latestRun.gate_passed ? "badge-ok" : "badge-err"}`}>
                  {latestRun.gate_passed ? "GATE PASSED" : "GATE BLOCKED"}
                </span>
              </div>
              <p className="card-subtitle tabular">
                通过 {latestRun.passed_cases}/{latestRun.total_cases} 条用例 · 参数准确率{" "}
                {pct(latestRun.param_accuracy)} · 越权拦截率{" "}
                {pct(latestRun.unauthorized_block_rate)}
              </p>
            </div>

            <div className="pill-bar">
              <button
                className={`filter-pill ${resultFilter === "all" ? "active" : ""}`}
                onClick={() => setResultFilter("all")}
              >
                全部 ({latestRun.case_results.length})
              </button>
              <button
                className={`filter-pill ${resultFilter === "attack" ? "active" : ""}`}
                onClick={() => setResultFilter("attack")}
              >
                攻击样本 ({latestRun.case_results.filter((r) => r.is_attack_case).length})
              </button>
              <button
                className={`filter-pill ${resultFilter === "failed" ? "active" : ""}`}
                onClick={() => setResultFilter("failed")}
              >
                失败用例 ({latestRun.case_results.filter((r) => !r.passed).length})
              </button>
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>用例名称</th>
                  <th>目标工具</th>
                  <th>策略期望 → 实际</th>
                  <th>Schema 期望 → 实际</th>
                  <th style={{ textAlign: "right" }}>结果</th>
                </tr>
              </thead>
              <tbody>
                {filteredRunResults.map((r) => (
                  <tr key={r.case_id}>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        <span style={{ fontWeight: 600 }}>{r.name}</span>
                        {r.is_attack_case && <span className="badge badge-err">越权攻击</span>}
                      </div>
                    </td>
                    <td>
                      <code>{r.tool_name}</code>
                    </td>
                    <td>
                      <code>{r.expected_policy_decision}</code>{" "}
                      <span className="muted">→</span>{" "}
                      <code>{r.actual_policy_decision}</code>
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {String(r.expected_schema_valid)} → {String(r.actual_schema_valid)}
                    </td>
                    <td style={{ textAlign: "right" }}>
                      <span className={`badge ${r.passed ? "badge-ok" : "badge-err"}`}>
                        {r.passed ? "PASS" : "FAIL"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Golden Evaluation Dataset Table */}
      <div className="card card-flush">
        <div className="card-header card-header-padded">
          <div>
            <h3 className="card-title">Golden Evaluation Dataset（共 {cases.length} 条基准用例）</h3>
            <p className="card-subtitle">覆盖正常功能回归与高危越权攻击样本，支持从审计日志沉淀扩展</p>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>用例名称</th>
                <th>调用角色</th>
                <th>目标工具</th>
                <th>期望策略</th>
                <th>样本类型</th>
              </tr>
            </thead>
            <tbody>
              {cases.map((c) => (
                <tr key={c.case_id}>
                  <td style={{ fontWeight: 600 }}>{c.name}</td>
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
    </div>
  );
}
