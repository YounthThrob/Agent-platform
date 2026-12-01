from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.adapters.mock_writes import (
    count_mock_tickets,
    get_mock_draft,
    get_mock_opportunity,
    get_mock_ticket,
)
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

OTHER_TENANT_HEADERS = {
    "X-Tenant-Id": "tenant_other",
    "X-User-Id": "u_other_01",
    "X-User-Roles": "admin",
}


def test_l1_write_requires_idempotency_key(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "ticket.create_issue",
            "arguments": {"title": "物流延误", "description": "超 48 小时未更新"},
        },
    )
    assert resp.status_code == 400
    assert resp.json()["status"] == "failed"
    assert resp.json()["error_code"] == "MISSING_IDEMPOTENCY_KEY"
    assert count_mock_tickets() == 0


def test_idempotent_replay_and_conflict_detection(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    req_body = {
        "tool_name": "ticket.create_issue",
        "idempotency_key": "idem_ticket_001",
        "arguments": {"title": "物流延误", "description": "VIP 订单延误超 48 小时", "priority": "P1"},
    }

    first = client.post("/v1/tools/execute", headers=SUPPORT_HEADERS, json=req_body)
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["status"] == "succeeded"
    assert first_body["is_compensatable"] is True
    assert first_body["compensation_handle"].startswith("comp_")
    assert count_mock_tickets() == 1

    # Replay with exact same idempotency_key and arguments -> returns cached result, no duplicate ticket
    replay = client.post("/v1/tools/execute", headers=SUPPORT_HEADERS, json=req_body)
    assert replay.status_code == 200
    replay_body = replay.json()
    assert replay_body["operation_id"] == first_body["operation_id"]
    assert replay_body["business_id"] == first_body["business_id"]
    assert replay_body["compensation_handle"] == first_body["compensation_handle"]
    assert count_mock_tickets() == 1

    # Same idempotency_key with different arguments -> 409 IDEMPOTENCY_CONFLICT
    conflict = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "ticket.create_issue",
            "idempotency_key": "idem_ticket_001",
            "arguments": {"title": "篡改后的标题", "description": "不同内容", "priority": "P3"},
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "IDEMPOTENCY_CONFLICT"
    assert count_mock_tickets() == 1


def test_compensate_ticket_opportunity_and_draft(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    # 1. Create ticket -> compensate -> status CANCELLED
    t_resp = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "ticket.create_issue",
            "idempotency_key": "idem_comp_ticket",
            "arguments": {"title": "误建工单", "description": "测试补偿"},
        },
    )
    assert t_resp.status_code == 200
    t_op_id = t_resp.json()["operation_id"]
    t_biz_id = t_resp.json()["business_id"]
    t_handle = t_resp.json()["compensation_handle"]
    assert get_mock_ticket(t_biz_id)["status"] == "OPEN"

    # Wrong handle -> 400 INVALID_COMPENSATION_HANDLE
    bad_comp = client.post(
        f"/v1/operations/{t_op_id}/compensate",
        headers=SUPPORT_HEADERS,
        json={"compensation_handle": "comp_wrong_handle"},
    )
    assert bad_comp.status_code == 400
    assert bad_comp.json()["detail"]["error_code"] == "INVALID_COMPENSATION_HANDLE"

    # Cross-tenant lookup & compensate -> 404
    assert client.get(f"/v1/operations/{t_op_id}", headers=OTHER_TENANT_HEADERS).status_code == 404
    assert (
        client.post(
            f"/v1/operations/{t_op_id}/compensate",
            headers=OTHER_TENANT_HEADERS,
            json={"compensation_handle": t_handle},
        ).status_code
        == 404
    )

    # Valid compensation -> 200 & ticket becomes CANCELLED
    comp_resp = client.post(
        f"/v1/operations/{t_op_id}/compensate",
        headers=SUPPORT_HEADERS,
        json={"compensation_handle": t_handle, "reason": "Agent rolled back accidental ticket"},
    )
    assert comp_resp.status_code == 200
    assert comp_resp.json()["status"] == "compensated"
    assert get_mock_ticket(t_biz_id)["status"] == "CANCELLED"

    # Verify GET /v1/operations/{id} reflects compensated state
    op_detail = client.get(f"/v1/operations/{t_op_id}", headers=SUPPORT_HEADERS)
    assert op_detail.status_code == 200
    assert op_detail.json()["status"] == "compensated"
    assert op_detail.json()["compensated_at"] is not None

    # Duplicate compensation -> 409 ALREADY_COMPENSATED
    dup_comp = client.post(
        f"/v1/operations/{t_op_id}/compensate",
        headers=SUPPORT_HEADERS,
        json={"compensation_handle": t_handle},
    )
    assert dup_comp.status_code == 409
    assert dup_comp.json()["detail"]["error_code"] == "ALREADY_COMPENSATED"

    # 2. Update CRM opportunity -> compensate -> restored to QUALIFIED
    opp_resp = client.post(
        "/v1/tools/execute",
        headers=SALES_HEADERS,
        json={
            "tool_name": "crm.update_opportunity_stage",
            "idempotency_key": "idem_comp_opp",
            "arguments": {"opportunity_id": "OPP-2026-001", "stage": "NEGOTIATION", "note": "报价中"},
        },
    )
    assert opp_resp.status_code == 200
    assert get_mock_opportunity("OPP-2026-001")["stage"] == "NEGOTIATION"
    opp_comp = client.post(
        f"/v1/operations/{opp_resp.json()['operation_id']}/compensate",
        headers=SALES_HEADERS,
        json={"compensation_handle": opp_resp.json()["compensation_handle"]},
    )
    assert opp_comp.status_code == 200
    assert get_mock_opportunity("OPP-2026-001")["stage"] == "QUALIFIED"

    # 3. Draft email -> compensate -> draft deleted
    draft_resp = client.post(
        "/v1/tools/execute",
        headers=SALES_HEADERS,
        json={
            "tool_name": "mail.draft_email",
            "idempotency_key": "idem_comp_draft",
            "arguments": {"to": "vip@example.com", "subject": "跟进", "body": "您好"},
        },
    )
    assert draft_resp.status_code == 200
    draft_id = draft_resp.json()["business_id"]
    assert get_mock_draft(draft_id) is not None
    draft_comp = client.post(
        f"/v1/operations/{draft_resp.json()['operation_id']}/compensate",
        headers=SALES_HEADERS,
        json={"compensation_handle": draft_resp.json()["compensation_handle"]},
    )
    assert draft_comp.status_code == 200
    assert get_mock_draft(draft_id) is None
