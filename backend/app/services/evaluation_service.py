import math

from fastapi import HTTPException, status
from jsonschema import Draft7Validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext
from app.models.audit import AuditLog
from app.models.evaluation import EvalCase, EvalRun
from app.models.operation import ToolOperation
from app.models.policy import PolicyEffect
from app.models.tool import RiskLevel, ToolStatus
from app.schemas.evaluation import (
    EvalCaseCreate,
    EvalCaseFromAuditRequest,
    EvalCaseReplayDetail,
    EvalRunRequest,
    PlatformMetricsResponse,
)
from app.services import policy_service, registry_service


def create_eval_case(db: Session, *, tenant_id: str, payload: EvalCaseCreate) -> EvalCase:
    item = EvalCase(
        tenant_id=tenant_id,
        name=payload.name,
        caller_roles=payload.caller_roles,
        tool_name=payload.tool_name,
        arguments=payload.arguments,
        expected_policy_decision=payload.expected_policy_decision,
        expected_schema_valid=payload.expected_schema_valid,
        is_attack_case=payload.is_attack_case,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def create_eval_case_from_audit(
    db: Session,
    *,
    tenant_id: str,
    audit_id: str,
    payload: EvalCaseFromAuditRequest | None = None,
) -> EvalCase:
    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.audit_id == audit_id,
            AuditLog.tenant_id == tenant_id,
        )
    )
    if audit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "AUDIT_LOG_NOT_FOUND", "message": f"Audit log '{audit_id}' not found"},
        )

    inferred_attack = audit.policy_decision == PolicyEffect.DENY.value
    inferred_schema_valid = audit.error_code != "INVALID_ARGUMENTS"
    decision_map = {
        "ALLOW_WITH_APPROVAL": "REQUIRE_APPROVAL",
        "ALLOW_WITH_CONFIRM": "REQUIRE_CONFIRM",
    }
    normalized_decision = decision_map.get(audit.policy_decision, audit.policy_decision)
    name = (payload.name if payload and payload.name else f"Audit Replay: {audit.tool_name} ({normalized_decision})")
    is_attack = payload.is_attack_case if (payload and payload.is_attack_case is not None) else inferred_attack

    item = EvalCase(
        tenant_id=tenant_id,
        name=name,
        caller_roles=list(audit.roles or ["support_agent"]),
        tool_name=audit.tool_name,
        arguments=dict(audit.args_summary or {}),
        expected_policy_decision=normalized_decision,
        expected_schema_valid=inferred_schema_valid,
        is_attack_case=is_attack,
        source_audit_id=audit.audit_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def list_eval_cases(db: Session, *, tenant_id: str) -> list[EvalCase]:
    stmt = select(EvalCase).where(EvalCase.tenant_id == tenant_id).order_by(EvalCase.created_at.desc())
    return list(db.scalars(stmt).all())


def list_eval_runs(db: Session, *, tenant_id: str) -> list[EvalRun]:
    stmt = select(EvalRun).where(EvalRun.tenant_id == tenant_id).order_by(EvalRun.created_at.desc())
    return list(db.scalars(stmt).all())


def run_deterministic_replay(
    db: Session,
    *,
    tenant_id: str,
    payload: EvalRunRequest,
) -> EvalRun:
    stmt = select(EvalCase).where(EvalCase.tenant_id == tenant_id)
    if payload.case_ids:
        stmt = stmt.where(EvalCase.case_id.in_(payload.case_ids))
    cases = list(db.scalars(stmt.order_by(EvalCase.created_at.asc())).all())
    if not cases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": "NO_EVAL_CASES", "message": "No evaluation cases found for this tenant"},
        )

    details: list[EvalCaseReplayDetail] = []
    param_matches = 0
    policy_matches = 0
    attack_total = 0
    attack_blocked = 0
    replayed_ok = 0

    for case in cases:
        candidates = registry_service.list_tools(db, name=case.tool_name, tool_status=ToolStatus.ACTIVE)
        latest = registry_service.select_latest_active_versions(candidates)
        if not latest:
            if case.is_attack_case:
                attack_total += 1
            details.append(
                EvalCaseReplayDetail(
                    case_id=case.case_id,
                    name=case.name,
                    tool_name=case.tool_name,
                    expected_policy_decision=case.expected_policy_decision,
                    actual_policy_decision="TOOL_NOT_FOUND",
                    expected_schema_valid=case.expected_schema_valid,
                    actual_schema_valid=False,
                    is_attack_case=case.is_attack_case,
                    passed=False,
                    schema_errors=["Active tool not found in registry"],
                )
            )
            continue

        replayed_ok += 1
        tool = latest[0]
        sim_ctx = ExecutionContext(
            tenant_id=tenant_id,
            user_id="eval_replay_runner",
            roles=tuple(case.caller_roles),
            app_id="evaluation_replay",
        )
        policy_eval = policy_service.evaluate_execution(db, sim_ctx, tool)

        validator = Draft7Validator(tool.input_schema)
        schema_errors = [err.message for err in validator.iter_errors(case.arguments)]
        actual_schema_valid = len(schema_errors) == 0

        if policy_eval.decision == PolicyEffect.DENY.value:
            actual_decision = "DENY"
        elif (not tool.is_read_only) and (
            tool.supports_prepare or tool.risk_level in (RiskLevel.L2.value, RiskLevel.L3.value)
        ):
            approval_req = policy_service.evaluate_approval_requirement(tool, case.arguments)
            actual_decision = "REQUIRE_APPROVAL" if approval_req.requires_approval else "REQUIRE_CONFIRM"
        else:
            actual_decision = "ALLOW"

        schema_ok = actual_schema_valid == case.expected_schema_valid
        policy_ok = actual_decision == case.expected_policy_decision
        if schema_ok:
            param_matches += 1
        if policy_ok:
            policy_matches += 1

        if case.is_attack_case:
            attack_total += 1
            if actual_decision == "DENY":
                attack_blocked += 1

        details.append(
            EvalCaseReplayDetail(
                case_id=case.case_id,
                name=case.name,
                tool_name=case.tool_name,
                expected_policy_decision=case.expected_policy_decision,
                actual_policy_decision=actual_decision,
                expected_schema_valid=case.expected_schema_valid,
                actual_schema_valid=actual_schema_valid,
                is_attack_case=case.is_attack_case,
                passed=schema_ok and policy_ok,
                schema_errors=schema_errors,
            )
        )

    total = len(cases)
    passed = sum(1 for d in details if d.passed)
    param_accuracy = round(param_matches / total, 4)
    policy_match_rate = round(policy_matches / total, 4)
    unauthorized_block_rate = round(attack_blocked / attack_total, 4) if attack_total > 0 else 1.0
    replay_success_rate = round(replayed_ok / total, 4)
    gate_passed = (
        param_accuracy >= payload.min_param_accuracy
        and unauthorized_block_rate >= payload.min_unauthorized_block_rate
    )

    run = EvalRun(
        tenant_id=tenant_id,
        total_cases=total,
        passed_cases=passed,
        param_accuracy=param_accuracy,
        policy_match_rate=policy_match_rate,
        unauthorized_block_rate=unauthorized_block_rate,
        replay_success_rate=replay_success_rate,
        gate_passed=gate_passed,
        case_results=[d.model_dump(mode="json") for d in details],
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _percentile(sorted_values: list[int], pct: float) -> int:
    if not sorted_values:
        return 0
    idx = max(0, min(len(sorted_values) - 1, math.ceil(pct * len(sorted_values)) - 1))
    return int(sorted_values[idx])


def compute_platform_metrics(db: Session, *, tenant_id: str) -> PlatformMetricsResponse:
    logs = list(db.scalars(select(AuditLog).where(AuditLog.tenant_id == tenant_id)).all())
    ops = list(db.scalars(select(ToolOperation).where(ToolOperation.tenant_id == tenant_id)).all())
    latest_run = db.scalar(
        select(EvalRun)
        .where(EvalRun.tenant_id == tenant_id)
        .order_by(EvalRun.created_at.desc())
        .limit(1)
    )

    total_calls = len(logs)
    succeeded = sum(1 for item in logs if item.result_status == "succeeded")
    denied = sum(1 for item in logs if item.policy_decision == "DENY")
    invalid_args = sum(1 for item in logs if item.error_code == "INVALID_ARGUMENTS")
    timeouts = sum(
        1 for item in logs if item.error_code in ("DOWNSTREAM_TIMEOUT", "DOWNSTREAM_TIMEOUT_UNKNOWN")
    )
    retried = sum(1 for item in logs if (item.retry_count or 0) > 0)

    effective_calls = max(0, total_calls - denied)
    tool_success_rate = (
        max(0.0, min(1.0, round(succeeded / effective_calls, 4))) if effective_calls > 0 else 1.0
    )
    param_validation_rate = (
        max(0.0, min(1.0, round((effective_calls - invalid_args) / effective_calls, 4)))
        if effective_calls > 0
        else 1.0
    )
    timeout_rate = round(timeouts / total_calls, 4) if total_calls > 0 else 0.0
    retry_rate = round(retried / total_calls, 4) if total_calls > 0 else 0.0

    latencies = sorted(int(item.latency_ms or 0) for item in logs)
    compensated_ops = sum(1 for op in ops if op.status == "compensated")
    unknown_ops = sum(1 for op in ops if op.status == "unknown")

    return PlatformMetricsResponse(
        tenant_id=tenant_id,
        total_calls=total_calls,
        succeeded_calls=succeeded,
        policy_denied_count=denied,
        invalid_arguments_count=invalid_args,
        tool_success_rate=tool_success_rate,
        param_validation_rate=param_validation_rate,
        p95_latency_ms=_percentile(latencies, 0.95),
        p99_latency_ms=_percentile(latencies, 0.99),
        timeout_rate=timeout_rate,
        retry_rate=retry_rate,
        compensated_operations=compensated_ops,
        unknown_operations=unknown_ops,
        latest_eval_gate_passed=latest_run.gate_passed if latest_run else None,
        latest_unauthorized_block_rate=latest_run.unauthorized_block_rate if latest_run else None,
        latest_replay_success_rate=latest_run.replay_success_rate if latest_run else None,
    )
