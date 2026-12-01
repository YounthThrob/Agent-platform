import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.seed.demo_data import seed_demo_data
from app.services.resilience import resilience_manager

SUPPORT_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_support_01",
    "X-User-Roles": "support_agent",
}

ADMIN_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_admin_01",
    "X-User-Roles": "admin",
}


def test_readonly_transient_timeout_retries_safely_and_records_retry_count(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)
    # First attempt times out, second succeeds
    resilience_manager.inject_faults("order.get_detail", ["timeout"])

    resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "succeeded"

    op_id = resp.json()["operation_id"]
    logs = client.get("/v1/audit/logs", headers=ADMIN_HEADERS, params={"operation_id": op_id}).json()["items"]
    assert len(logs) == 1
    assert logs[0]["retry_count"] == 1


def test_write_timeout_never_retries_and_reconciles_to_succeeded_or_failed(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Case A: Downstream actually committed before response timed out -> unknown -> reconcile -> succeeded
    resilience_manager.inject_faults("ticket.create_issue", ["timeout_after_commit"])
    resp_a = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "ticket.create_issue",
            "idempotency_key": "idem_unknown_committed",
            "arguments": {"title": "超时但已落库", "description": "测试查单收敛为成功"},
        },
    )
    assert resp_a.status_code == 200
    body_a = resp_a.json()
    assert body_a["status"] == "unknown"
    assert body_a["retryable"] is False
    assert body_a["error_code"] == "DOWNSTREAM_TIMEOUT_UNKNOWN"

    op_a = body_a["operation_id"]
    rec_a = client.post(f"/v1/operations/{op_a}/reconcile", headers=SUPPORT_HEADERS)
    assert rec_a.status_code == 200
    assert rec_a.json()["status"] == "succeeded"
    assert rec_a.json()["reconciled"] is True
    assert rec_a.json()["business_id"].startswith("TK-")
    assert rec_a.json()["compensation_handle"].startswith("comp_")

    # Case B: Request timed out before reaching downstream -> unknown -> reconcile -> failed
    resilience_manager.inject_faults("ticket.create_issue", ["timeout"])
    resp_b = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "ticket.create_issue",
            "idempotency_key": "idem_unknown_not_committed",
            "arguments": {"title": "未落库超时", "description": "测试查单收敛为失败"},
        },
    )
    assert resp_b.status_code == 200
    assert resp_b.json()["status"] == "unknown"

    op_b = resp_b.json()["operation_id"]
    rec_b = client.post(f"/v1/operations/{op_b}/reconcile", headers=SUPPORT_HEADERS)
    assert rec_b.status_code == 200
    assert rec_b.json()["status"] == "failed"
    assert rec_b.json()["reconciled"] is True


def test_irreversible_email_timeout_requests_human_handoff(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    mail_args = {
        "to": "vip@external.com",
        "subject": "重要通知",
        "body": "赔付方案确认",
    }
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "mail.send_external_email", "arguments": mail_args},
    )
    op_id = prep.json()["operation_id"]
    token = prep.json()["confirm_token"]
    assert client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS).status_code == 200

    resilience_manager.inject_faults("mail.send_external_email", ["timeout"])
    commit_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "mail.send_external_email",
            "arguments": mail_args,
            "operation_id": op_id,
            "confirm_token": token,
            "idempotency_key": "idem_mail_timeout_01",
        },
    )
    assert commit_resp.status_code == 200
    assert commit_resp.json()["status"] == "unknown"
    assert commit_resp.json()["handoff_required"] is True
    assert commit_resp.json()["retryable"] is False

    # Reconcile on irreversible email retains unknown and keeps handoff_required=True
    rec = client.post(f"/v1/operations/{op_id}/reconcile", headers=SUPPORT_HEADERS)
    assert rec.status_code == 200
    assert rec.json()["status"] == "unknown"
    assert rec.json()["reconciled"] is False
    assert rec.json()["handoff_required"] is True


def test_rate_limit_429_and_circuit_breaker_503_recovery(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # 1. Rate limit: max 2 requests per window -> 3rd returns 429 RATE_LIMITED
    resilience_manager.configure_rate_limit(max_requests=2, window_seconds=60.0)
    for _ in range(2):
        ok = client.post(
            "/v1/tools/execute",
            headers=SUPPORT_HEADERS,
            json={"tool_name": "kb.search_docs", "arguments": {"query": "退款"}},
        )
        assert ok.status_code == 200

    limited = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "kb.search_docs", "arguments": {"query": "退款"}},
    )
    assert limited.status_code == 429
    assert limited.json()["error_code"] == "RATE_LIMITED"
    assert limited.json()["retryable"] is True

    # 2. Circuit breaker: threshold 2 consecutive failures -> 3rd fast-fails with 503 CIRCUIT_OPEN
    resilience_manager.reset()
    resilience_manager.configure_circuit_breaker(failure_threshold=2, cooldown_seconds=0.05)

    # Each read-only call exhausts 3 attempts (initial + 2 retries), so 6 faults trigger 2 consecutive call failures
    resilience_manager.inject_faults("order.get_detail", ["timeout"] * 6)
    f1 = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )
    assert f1.status_code == 504
    f2 = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )
    assert f2.status_code == 504

    # Circuit is now OPEN -> fast fail 503 CIRCUIT_OPEN
    tripped = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )
    assert tripped.status_code == 503
    assert tripped.json()["error_code"] == "CIRCUIT_OPEN"
    assert tripped.json()["handoff_required"] is True

    # Wait past cooldown (0.05s) -> probe succeeds and closes circuit
    time.sleep(0.06)
    recovered = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "succeeded"
