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

ADMIN_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_admin_01",
    "X-User-Roles": "admin",
}


def test_mcp_requires_identity_headers_and_supports_handshake_and_tools_list(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Missing identity headers -> 401
    unauth = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert unauth.status_code == 401

    # Initialize
    init = client.post(
        "/mcp",
        headers=SALES_HEADERS,
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert init.status_code == 200
    assert init.json()["result"]["protocolVersion"] == "2025-03-26"
    assert "tools" in init.json()["result"]["capabilities"]

    # Ping
    ping = client.post(
        "/mcp",
        headers=SALES_HEADERS,
        json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
    )
    assert ping.status_code == 200
    assert ping.json()["result"] == {}

    # tools/list for sales_rep: explicit DENY excludes order.create_refund; includes annotations
    listed = client.post(
        "/mcp",
        headers=SALES_HEADERS,
        json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
    )
    assert listed.status_code == 200
    tools = listed.json()["result"]["tools"]
    by_name = {t["name"]: t for t in tools}
    assert "order.get_detail" in by_name
    assert "crm.update_opportunity_stage" in by_name
    assert "order.create_refund" not in by_name
    assert by_name["order.get_detail"]["annotations"]["readOnlyHint"] is True
    assert by_name["order.get_detail"]["annotations"]["destructiveHint"] is False

    # SSE endpoint advertises /mcp
    sse = client.get("/mcp/sse", headers=SALES_HEADERS)
    assert sse.status_code == 200
    assert "event: endpoint" in sse.text
    assert "/mcp" in sse.text

    # Unknown JSON-RPC method -> -32601
    unknown = client.post(
        "/mcp",
        headers=SALES_HEADERS,
        json={"jsonrpc": "2.0", "id": 4, "method": "unknown/method"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["error"]["code"] == -32601


def test_mcp_tools_call_enforces_policy_pii_masking_audit_and_three_phase_writes(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # 1. Authorized read-only call -> PII masked + audited
    ro_resp = client.post(
        "/mcp",
        headers=SUPPORT_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": "call-1",
            "method": "tools/call",
            "params": {
                "name": "order.get_detail",
                "arguments": {"order_id": "ORD-20261130-0088"},
                "_meta": {"session_id": "sess_mcp_01"},
            },
        },
    )
    assert ro_resp.status_code == 200
    ro_res = ro_resp.json()["result"]
    assert ro_res["isError"] is False
    structured = ro_res["structuredContent"]
    assert structured["status"] == "succeeded"
    assert structured["data"]["customer_phone"] == "138****5678"

    op_id = structured["operation_id"]
    logs = client.get("/v1/audit/logs", headers=ADMIN_HEADERS, params={"operation_id": op_id}).json()["items"]
    assert len(logs) == 1
    assert logs[0]["tool_name"] == "order.get_detail"

    # 2. Unauthorized call via MCP -> isError: true + POLICY_DENIED
    denied = client.post(
        "/mcp",
        headers=SALES_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": "call-2",
            "method": "tools/call",
            "params": {
                "name": "order.create_refund",
                "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 50.0, "reason": "test"},
            },
        },
    )
    assert denied.status_code == 200
    denied_res = denied.json()["result"]
    assert denied_res["isError"] is True
    assert denied_res["structuredContent"]["error_code"] == "POLICY_DENIED"

    # 3. High-risk direct auto call via MCP -> isError: true + HIGH_RISK_WRITE_REQUIRES_PREPARE
    direct_hr = client.post(
        "/mcp",
        headers=SUPPORT_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": "call-3",
            "method": "tools/call",
            "params": {
                "name": "order.create_refund",
                "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 80.0, "reason": "小额退款"},
            },
        },
    )
    assert direct_hr.json()["result"]["isError"] is True
    assert direct_hr.json()["result"]["structuredContent"]["error_code"] == "HIGH_RISK_WRITE_REQUIRES_PREPARE"

    # 4. High-risk three-phase prepare -> confirm -> commit via MCP _meta
    refund_args = {"order_id": "ORD-20261130-0088", "refund_amount": 80.0, "reason": "MCP 小额退款"}
    prep = client.post(
        "/mcp",
        headers=SUPPORT_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": "call-4",
            "method": "tools/call",
            "params": {
                "name": "order.create_refund",
                "arguments": refund_args,
                "_meta": {"phase": "prepare"},
            },
        },
    )
    prep_sc = prep.json()["result"]["structuredContent"]
    assert prep.json()["result"]["isError"] is False
    assert prep_sc["status"] == "pending"
    token = prep_sc["confirm_token"]
    hr_op_id = prep_sc["operation_id"]

    assert client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS).status_code == 200

    commit = client.post(
        "/mcp",
        headers=SUPPORT_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": "call-5",
            "method": "tools/call",
            "params": {
                "name": "order.create_refund",
                "arguments": refund_args,
                "_meta": {
                    "phase": "commit",
                    "operation_id": hr_op_id,
                    "confirm_token": token,
                    "idempotency_key": "idem_mcp_refund_01",
                },
            },
        },
    )
    commit_res = commit.json()["result"]
    assert commit_res["isError"] is False
    assert commit_res["structuredContent"]["status"] == "succeeded"
    assert commit_res["structuredContent"]["business_id"].startswith("RF-")
