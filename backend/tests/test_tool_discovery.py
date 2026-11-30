from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.seed.demo_data import seed_demo_data


def test_discover_tools_missing_identity_headers_returns_401(client: TestClient) -> None:
    resp_no_headers = client.get("/v1/tools/schemas")
    assert resp_no_headers.status_code == 401

    resp_no_roles = client.get("/v1/tools/schemas", headers={"X-Tenant-Id": "tenant_demo"})
    assert resp_no_roles.status_code == 401


def test_support_agent_discovers_only_authorized_active_tools_in_openai_format(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    resp = client.get(
        "/v1/tools/schemas",
        headers={
            "X-Tenant-Id": "tenant_demo",
            "X-User-Id": "u_support_01",
            "X-User-Roles": "support_agent",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tenant_id"] == "tenant_demo"
    assert body["user_id"] == "u_support_01"

    tool_names = [item["function"]["name"] for item in body["tools"]]
    assert "kb.search_docs" in tool_names
    assert "order.get_detail" in tool_names
    assert "order.create_refund" in tool_names
    assert "crm.get_customer_profile" in tool_names
    # support_agent is NOT authorized to update sales opportunities
    assert "crm.update_opportunity_stage" not in tool_names

    # Verify OpenAI Function Calling structure
    for item in body["tools"]:
        assert item["type"] == "function"
        assert "name" in item["function"]
        assert "description" in item["function"]
        assert item["function"]["parameters"]["type"] == "object"


def test_explicit_deny_overrides_allow_and_tenant_isolation(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # sales_rep has ALLOW order.* AND explicit DENY order.create_refund
    sales_resp = client.get(
        "/v1/tools/schemas",
        headers={
            "X-Tenant-Id": "tenant_demo",
            "X-User-Id": "u_sales_01",
            "X-User-Roles": "sales_rep",
        },
    )
    assert sales_resp.status_code == 200
    sales_names = [item["function"]["name"] for item in sales_resp.json()["tools"]]
    assert "order.get_detail" in sales_names
    assert "crm.update_opportunity_stage" in sales_names
    assert "order.create_refund" not in sales_names
    assert "mail.send_external_email" not in sales_names

    # Different tenant with no policies sees zero tools (Default Deny)
    other_tenant_resp = client.get(
        "/v1/tools/schemas",
        headers={
            "X-Tenant-Id": "tenant_other",
            "X-User-Id": "u_other_01",
            "X-User-Roles": "admin",
        },
    )
    assert other_tenant_resp.status_code == 200
    assert other_tenant_resp.json()["total"] == 0
    assert other_tenant_resp.json()["tools"] == []


def test_latest_active_version_resolution_and_disabled_exclusion(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Register newer active version 1.2.0 and a DRAFT 2.0.0 of kb.search_docs
    v12 = client.post(
        "/v1/tools",
        json={
            "name": "kb.search_docs",
            "domain": "kb",
            "version": "1.2.0",
            "description": "检索企业知识库文档 v1.2 增强版",
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "space": {"type": "string"},
                },
                "required": ["query"],
            },
            "risk_level": "L0",
            "is_read_only": True,
            "status": "ACTIVE",
        },
    )
    assert v12.status_code == 201

    v20_draft = client.post(
        "/v1/tools",
        json={
            "name": "kb.search_docs",
            "domain": "kb",
            "version": "2.0.0",
            "description": "草稿版本不应暴露",
            "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}},
            "risk_level": "L0",
            "is_read_only": True,
            "status": "DRAFT",
        },
    )
    assert v20_draft.status_code == 201

    # Query OpenAI name format for kb domain
    resp = client.get(
        "/v1/tools/schemas",
        params={"domain": "kb", "name_format": "openai"},
        headers={
            "X-Tenant-Id": "tenant_demo",
            "X-User-Id": "u_support_01",
            "X-User-Roles": "support_agent",
        },
    )
    assert resp.status_code == 200
    tools = resp.json()["tools"]
    assert len(tools) == 1
    assert tools[0]["function"]["name"] == "kb__search_docs"
    assert "v1.2" in tools[0]["function"]["description"]
    assert "space" in tools[0]["function"]["parameters"]["properties"]

    # Disable v1.2.0 -> should fall back to v1.0.0
    disable_resp = client.patch(f"/v1/tools/{v12.json()['id']}/status", json={"status": "DISABLED"})
    assert disable_resp.status_code == 200

    resp_after = client.get(
        "/v1/tools/schemas",
        params={"domain": "kb"},
        headers={
            "X-Tenant-Id": "tenant_demo",
            "X-User-Id": "u_support_01",
            "X-User-Roles": "support_agent",
        },
    )
    assert resp_after.status_code == 200
    tools_after = resp_after.json()["tools"]
    assert len(tools_after) == 1
    assert "v1.2" not in tools_after[0]["function"]["description"]
