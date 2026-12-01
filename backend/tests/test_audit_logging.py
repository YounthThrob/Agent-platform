from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.seed.demo_data import seed_demo_data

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

SALES_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_sales_01",
    "X-User-Roles": "sales_rep",
}


def test_audit_logs_record_success_denial_validation_error_and_mask_args(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # 1. Successful execution with PII embedded in query text
    ok_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "kb.search_docs",
            "arguments": {"query": "联系 13812345678 或 zhangsan@example.com 退款政策"},
            "context": {"session_id": "sess_audit_01", "trace_id": "trace_ok_01"},
        },
    )
    assert ok_resp.status_code == 200
    ok_op_id = ok_resp.json()["operation_id"]

    # 2. Policy denial
    deny_resp = client.post(
        "/v1/tools/execute",
        headers=SALES_HEADERS,
        json={
            "tool_name": "order.create_refund",
            "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 500, "reason": "test"},
        },
    )
    assert deny_resp.status_code == 403

    # 3. Invalid arguments
    bad_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"wrong_field": 123}},
    )
    assert bad_resp.status_code == 422

    # Query all audit logs for tenant_demo
    all_logs = client.get("/v1/audit/logs", headers=ADMIN_HEADERS)
    assert all_logs.status_code == 200
    body = all_logs.json()
    assert body["tenant_id"] == "tenant_demo"
    assert body["total"] == 3

    # Verify PII masked in stored args_summary for successful call
    by_op = client.get("/v1/audit/logs", headers=ADMIN_HEADERS, params={"operation_id": ok_op_id})
    assert by_op.status_code == 200
    assert by_op.json()["total"] == 1
    item = by_op.json()["items"][0]
    assert item["policy_decision"] == "ALLOW"
    assert item["result_status"] == "succeeded"
    assert len(item["args_hash"]) == 64
    assert "13812345678" not in item["args_summary"]["query"]
    assert "138****5678" in item["args_summary"]["query"]
    assert "z***@example.com" in item["args_summary"]["query"]

    # Filter by policy_decision=DENY
    denied_logs = client.get(
        "/v1/audit/logs",
        headers=ADMIN_HEADERS,
        params={"policy_decision": "DENY"},
    )
    assert denied_logs.status_code == 200
    assert denied_logs.json()["total"] == 1
    assert denied_logs.json()["items"][0]["error_code"] == "POLICY_DENIED"
    assert denied_logs.json()["items"][0]["tool_name"] == "order.create_refund"

    # Filter by tool_name and result_status=failed
    failed_order_logs = client.get(
        "/v1/audit/logs",
        headers=ADMIN_HEADERS,
        params={"tool_name": "order.get_detail", "result_status": "failed"},
    )
    assert failed_order_logs.status_code == 200
    assert failed_order_logs.json()["total"] == 1
    assert failed_order_logs.json()["items"][0]["error_code"] == "INVALID_ARGUMENTS"


def test_audit_logs_enforce_strict_tenant_isolation(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )

    other_tenant_logs = client.get(
        "/v1/audit/logs",
        headers={"X-Tenant-Id": "tenant_other", "X-User-Id": "u_other", "X-User-Roles": "admin"},
    )
    assert other_tenant_logs.status_code == 200
    assert other_tenant_logs.json()["tenant_id"] == "tenant_other"
    assert other_tenant_logs.json()["total"] == 0
    assert other_tenant_logs.json()["items"] == []
