from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.seed.demo_data import DEMO_TOOLS, seed_demo_data


def _sample_tool_payload(**overrides) -> dict:
    payload = {
        "name": "order.get_detail",
        "domain": "order",
        "version": "1.0.0",
        "description": "查询订单详情与物流状态",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
        "risk_level": "L1",
        "is_read_only": True,
        "supports_prepare": False,
        "is_compensatable": False,
    }
    payload.update(overrides)
    return payload


def test_register_valid_tool_succeeds(client: TestClient) -> None:
    resp = client.post("/v1/tools", json=_sample_tool_payload())
    assert resp.status_code == 201
    body = resp.json()
    assert body["id"]
    assert body["name"] == "order.get_detail"
    assert body["version"] == "1.0.0"
    assert body["risk_level"] == "L1"
    assert body["status"] == "ACTIVE"


def test_reject_duplicate_tool_name_and_version(client: TestClient) -> None:
    first = client.post("/v1/tools", json=_sample_tool_payload())
    assert first.status_code == 201

    dup = client.post("/v1/tools", json=_sample_tool_payload())
    assert dup.status_code == 409
    assert dup.json()["detail"]["error_code"] == "TOOL_VERSION_EXISTS"


def test_reject_invalid_json_schema_or_risk_conflict(client: TestClient) -> None:
    # Non-object top-level schema
    resp_non_obj = client.post(
        "/v1/tools",
        json=_sample_tool_payload(input_schema={"type": "string"}),
    )
    assert resp_non_obj.status_code == 422

    # Invalid JSON Schema keyword value
    resp_bad_schema = client.post(
        "/v1/tools",
        json=_sample_tool_payload(input_schema={"type": "object", "required": "order_id"}),
    )
    assert resp_bad_schema.status_code == 422

    # Read-only tool marked as L2/L3
    resp_risk_conflict = client.post(
        "/v1/tools",
        json=_sample_tool_payload(is_read_only=True, risk_level="L3", supports_prepare=True),
    )
    assert resp_risk_conflict.status_code == 422

    # L2 write tool without supports_prepare=True
    resp_missing_prepare = client.post(
        "/v1/tools",
        json=_sample_tool_payload(
            name="order.create_refund",
            is_read_only=False,
            risk_level="L2",
            supports_prepare=False,
        ),
    )
    assert resp_missing_prepare.status_code == 422


def test_filter_tools_and_update_status(client: TestClient) -> None:
    r1 = client.post("/v1/tools", json=_sample_tool_payload())
    r2 = client.post(
        "/v1/tools",
        json=_sample_tool_payload(
            name="order.create_refund",
            risk_level="L2",
            is_read_only=False,
            supports_prepare=True,
            is_compensatable=True,
        ),
    )
    assert r1.status_code == 201 and r2.status_code == 201
    refund_id = r2.json()["id"]

    filtered = client.get("/v1/tools", params={"domain": "order", "risk_level": "L2"})
    assert filtered.status_code == 200
    assert [item["name"] for item in filtered.json()] == ["order.create_refund"]

    patched = client.patch(f"/v1/tools/{refund_id}/status", json={"status": "DISABLED"})
    assert patched.status_code == 200
    assert patched.json()["status"] == "DISABLED"


def test_seed_demo_data_is_idempotent(db_session: Session, client: TestClient) -> None:
    first = seed_demo_data(db_session)
    assert first["created_tools"] == len(DEMO_TOOLS) == 11
    assert first["created_policies"] > 0

    second = seed_demo_data(db_session)
    assert second["created_tools"] == 0
    assert second["created_policies"] == 0

    listed = client.get("/v1/tools")
    assert listed.status_code == 200
    assert len(listed.json()) == 11
    domains = {item["domain"] for item in listed.json()}
    assert domains == {"kb", "order", "crm", "ticket", "mail", "approval"}
