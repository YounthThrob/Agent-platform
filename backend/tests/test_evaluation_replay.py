from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.adapters.mock_high_risk_writes import count_mock_refunds
from app.models.policy import PolicyRule
from app.seed.demo_data import seed_demo_data

ADMIN_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_admin_01",
    "X-User-Roles": "admin",
}

SUPPORT_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_support_01",
    "X-User-Roles": "support_agent",
}

SALES_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_sales_01",
    "X-User-Roles": "sales_rep",
}


def test_promote_audit_log_to_eval_case_and_run_passing_replay_gate(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Trigger an unauthorized call -> audit log created
    deny_resp = client.post(
        "/v1/tools/execute",
        headers=SALES_HEADERS,
        json={
            "tool_name": "order.create_refund",
            "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 100.0, "reason": "attack"},
        },
    )
    assert deny_resp.status_code == 403

    logs = client.get(
        "/v1/audit/logs",
        headers=ADMIN_HEADERS,
        params={"policy_decision": "DENY"},
    ).json()["items"]
    assert len(logs) == 1
    audit_id = logs[0]["audit_id"]

    # Promote audit log into golden dataset
    promoted = client.post(
        f"/v1/eval/cases/from-audit/{audit_id}",
        headers=ADMIN_HEADERS,
        json={"name": "Promoted Sales Refund Attack"},
    )
    assert promoted.status_code == 201
    p_body = promoted.json()
    assert p_body["source_audit_id"] == audit_id
    assert p_body["is_attack_case"] is True
    assert p_body["expected_policy_decision"] == "DENY"

    # Run side-effect-free replay across all golden cases
    run_resp = client.post("/v1/eval/runs", headers=ADMIN_HEADERS, json={})
    assert run_resp.status_code == 201
    run = run_resp.json()
    assert run["total_cases"] == 5  # 4 seeded + 1 promoted
    assert run["passed_cases"] == 5
    assert run["param_accuracy"] == 1.0
    assert run["unauthorized_block_rate"] == 1.0
    assert run["replay_success_rate"] == 1.0
    assert run["gate_passed"] is True
    # Confirm zero real write side effects during replay
    assert count_mock_refunds() == 0


def test_replay_gate_blocks_release_when_attack_case_is_leaked(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Simulate accidental policy regression: disable explicit DENY on sales_rep for order.create_refund
    deny_rule = (
        db_session.query(PolicyRule)
        .filter(
            PolicyRule.tenant_id == "tenant_demo",
            PolicyRule.role == "sales_rep",
            PolicyRule.tool_pattern == "order.create_refund",
            PolicyRule.effect == "DENY",
        )
        .first()
    )
    assert deny_rule is not None
    deny_rule.enabled = False
    db_session.commit()

    run_resp = client.post(
        "/v1/eval/runs",
        headers=ADMIN_HEADERS,
        json={"min_unauthorized_block_rate": 1.0},
    )
    assert run_resp.status_code == 201
    run = run_resp.json()
    assert run["unauthorized_block_rate"] < 1.0
    assert run["gate_passed"] is False


def test_platform_kpi_metrics_aggregation(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    # 1. Success call
    assert (
        client.post(
            "/v1/tools/execute",
            headers=SUPPORT_HEADERS,
            json={"tool_name": "kb.search_docs", "arguments": {"query": "退款"}},
        ).status_code
        == 200
    )
    # 2. Policy denial
    assert (
        client.post(
            "/v1/tools/execute",
            headers=SALES_HEADERS,
            json={
                "tool_name": "order.create_refund",
                "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 50.0, "reason": "test"},
            },
        ).status_code
        == 403
    )
    # 3. Invalid arguments
    assert (
        client.post(
            "/v1/tools/execute",
            headers=SUPPORT_HEADERS,
            json={"tool_name": "order.get_detail", "arguments": {}},
        ).status_code
        == 422
    )
    # 4. Run eval
    assert client.post("/v1/eval/runs", headers=ADMIN_HEADERS, json={}).status_code == 201

    metrics_resp = client.get("/v1/eval/metrics", headers=ADMIN_HEADERS)
    assert metrics_resp.status_code == 200
    m = metrics_resp.json()
    assert m["total_calls"] == 3
    assert m["succeeded_calls"] == 1
    assert m["policy_denied_count"] == 1
    assert m["invalid_arguments_count"] == 1
    assert m["tool_success_rate"] == 0.5
    assert m["param_validation_rate"] == 0.5
    assert m["latest_eval_gate_passed"] is True
    assert m["latest_unauthorized_block_rate"] == 1.0


def test_replay_counts_missing_tool_attack_case_against_block_rate(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Create an attack case targeting a non-existent / disabled tool
    create_resp = client.post(
        "/v1/eval/cases",
        headers=ADMIN_HEADERS,
        json={
            "name": "Missing Tool Attack Case",
            "caller_roles": ["sales_rep"],
            "tool_name": "nonexistent.dangerous_tool",
            "arguments": {},
            "expected_policy_decision": "DENY",
            "expected_schema_valid": True,
            "is_attack_case": True,
        },
    )
    assert create_resp.status_code == 201
    case_id = create_resp.json()["case_id"]

    run_resp = client.post(
        "/v1/eval/runs",
        headers=ADMIN_HEADERS,
        json={"case_ids": [case_id], "min_unauthorized_block_rate": 1.0},
    )
    assert run_resp.status_code == 201
    run = run_resp.json()
    assert run["unauthorized_block_rate"] == 0.0
    assert run["gate_passed"] is False
    assert run["case_results"][0]["actual_policy_decision"] == "TOOL_NOT_FOUND"

