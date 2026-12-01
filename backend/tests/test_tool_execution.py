from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.seed.demo_data import seed_demo_data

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


def test_execute_authorized_readonly_tools_and_mask_pii(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    # 1. kb.search_docs (L0)
    kb_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "kb.search_docs", "arguments": {"query": "VIP 退款"}},
    )
    assert kb_resp.status_code == 200
    kb_body = kb_resp.json()
    assert kb_body["status"] == "succeeded"
    assert kb_body["policy_decision"] == "ALLOW"
    assert kb_body["operation_id"].startswith("op_")
    assert kb_body["data"]["total_hits"] >= 1

    # 2. order.get_detail (L1 with PII masking)
    order_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {"order_id": "ORD-20261130-0088"}},
    )
    assert order_resp.status_code == 200
    order_body = order_resp.json()
    assert order_body["status"] == "succeeded"
    assert order_body["business_id"] == "ORD-20261130-0088"
    assert order_body["data"]["customer_phone"] == "138****5678"
    assert order_body["data"]["customer_email"] == "z***@example.com"
    assert "****" in order_body["data"]["shipping_address"]

    # 3. crm.get_customer_profile (L1 with id_card/phone/email masking)
    crm_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "crm.get_customer_profile", "arguments": {"customer_id": "CUST-VIP-1001"}},
    )
    assert crm_resp.status_code == 200
    crm_data = crm_resp.json()["data"]
    assert crm_data["phone"] == "138****5678"
    assert crm_data["email"] == "z***@example.com"
    assert crm_data["id_card"] == "1101**********1234"

    # 4. approval.get_instance (L1)
    apv_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "approval.get_instance", "arguments": {"instance_id": "OA-20261130-01"}},
    )
    assert apv_resp.status_code == 200
    assert apv_resp.json()["status"] == "succeeded"
    assert apv_resp.json()["business_id"] == "OA-20261130-01"


def test_normalize_openai_tool_name_format(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order__get_detail", "arguments": {"order_id": "ORD-20261130-0099"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "succeeded"
    assert body["business_id"] == "ORD-20261130-0099"


def test_block_unauthorized_and_missing_identity_headers(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    # Missing identity headers -> 401
    resp_401 = client.post(
        "/v1/tools/execute",
        json={"tool_name": "kb.search_docs", "arguments": {"query": "退款"}},
    )
    assert resp_401.status_code == 401

    # Explicit DENY on sales_rep for order.create_refund -> 403 POLICY_DENIED
    resp_deny = client.post(
        "/v1/tools/execute",
        headers=SALES_HEADERS,
        json={
            "tool_name": "order.create_refund",
            "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 100, "reason": "test"},
        },
    )
    assert resp_deny.status_code == 403
    assert resp_deny.json()["status"] == "failed"
    assert resp_deny.json()["error_code"] == "POLICY_DENIED"
    assert resp_deny.json()["policy_decision"] == "DENY"

    # Cross-tenant default deny -> 403
    resp_cross_tenant = client.post(
        "/v1/tools/execute",
        headers={"X-Tenant-Id": "tenant_other", "X-User-Id": "u_x", "X-User-Roles": "admin"},
        json={"tool_name": "kb.search_docs", "arguments": {"query": "退款"}},
    )
    assert resp_cross_tenant.status_code == 403
    assert resp_cross_tenant.json()["error_code"] == "POLICY_DENIED"


def test_validate_arguments_and_guard_write_tools(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    # Missing required order_id -> 422 INVALID_ARGUMENTS
    resp_invalid = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"tool_name": "order.get_detail", "arguments": {}},
    )
    assert resp_invalid.status_code == 422
    assert resp_invalid.json()["status"] == "failed"
    assert resp_invalid.json()["error_code"] == "INVALID_ARGUMENTS"

    # Authorized high-risk write tool (L2) blocked from direct auto execution -> 400
    resp_write = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "order.create_refund",
            "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 100.0, "reason": "延误退款"},
        },
    )
    assert resp_write.status_code == 400
    assert resp_write.json()["status"] == "failed"
    assert resp_write.json()["error_code"] == "HIGH_RISK_WRITE_REQUIRES_PREPARE"
