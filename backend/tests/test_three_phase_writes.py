from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.adapters.mock_high_risk_writes import (
    count_mock_refunds,
    get_mock_refund,
    list_mock_sent_emails,
)
from app.models.operation import ToolOperation
from app.seed.demo_data import seed_demo_data

SUPPORT_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_support_01",
    "X-User-Roles": "support_agent",
}

OTHER_USER_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_support_02",
    "X-User-Roles": "support_agent",
}


def test_prepare_confirm_commit_refund_and_idempotent_replay(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    refund_args = {
        "order_id": "ORD-20261130-0088",
        "refund_amount": 150.0,
        "reason": "物流延误部分赔付",
    }

    # 1. Prepare
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "order.create_refund", "arguments": refund_args},
    )
    assert prep.status_code == 200
    prep_body = prep.json()
    assert prep_body["status"] == "pending"
    assert prep_body["policy_decision"] == "REQUIRE_CONFIRM"
    assert prep_body["confirm_token"].startswith("ctok_")
    assert "ORD-20261130-0088" in prep_body["impact_summary"]
    assert count_mock_refunds() == 0

    op_id = prep_body["operation_id"]
    token = prep_body["confirm_token"]

    # Attempting commit before confirm -> 403 CONFIRMATION_REQUIRED
    premature = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "order.create_refund",
            "arguments": refund_args,
            "operation_id": op_id,
            "confirm_token": token,
            "idempotency_key": "idem_refund_01",
        },
    )
    assert premature.status_code == 403
    assert premature.json()["error_code"] == "CONFIRMATION_REQUIRED"
    assert count_mock_refunds() == 0

    # Cross-user confirmation attempt -> 403 CONFIRMATION_FORBIDDEN
    cross_user = client.post(f"/v1/confirmations/{token}/confirm", headers=OTHER_USER_HEADERS)
    assert cross_user.status_code == 403
    assert cross_user.json()["detail"]["error_code"] == "CONFIRMATION_FORBIDDEN"

    # 2. Confirm by initiating user
    conf = client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS)
    assert conf.status_code == 200
    assert conf.json()["status"] == "confirmed"

    # Duplicate confirm -> 409 CONFIRM_TOKEN_ALREADY_USED
    dup_conf = client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS)
    assert dup_conf.status_code == 409
    assert dup_conf.json()["detail"]["error_code"] == "CONFIRM_TOKEN_ALREADY_USED"

    # 3. Commit
    commit_payload = {
        "phase": "commit",
        "tool_name": "order.create_refund",
        "arguments": refund_args,
        "operation_id": op_id,
        "confirm_token": token,
        "idempotency_key": "idem_refund_01",
    }
    committed = client.post("/v1/tools/execute", headers=SUPPORT_HEADERS, json=commit_payload)
    assert committed.status_code == 200
    c_body = committed.json()
    assert c_body["status"] == "succeeded"
    assert c_body["business_id"].startswith("RF-")
    assert c_body["is_compensatable"] is True
    assert c_body["compensation_handle"].startswith("comp_")
    assert count_mock_refunds() == 1

    # Idempotent retry of commit with same key and args -> returns cached result
    replay = client.post("/v1/tools/execute", headers=SUPPORT_HEADERS, json=commit_payload)
    assert replay.status_code == 200
    assert replay.json()["business_id"] == c_body["business_id"]
    assert count_mock_refunds() == 1

    # Compensate refund -> status REVOKED
    comp = client.post(
        f"/v1/operations/{op_id}/compensate",
        headers=SUPPORT_HEADERS,
        json={"compensation_handle": c_body["compensation_handle"]},
    )
    assert comp.status_code == 200
    assert get_mock_refund(c_body["business_id"])["refund_status"] == "REVOKED"


def test_block_toctou_argument_tampering_on_commit(db_session: Session, client: TestClient) -> None:
    seed_demo_data(db_session)

    original_args = {
        "order_id": "ORD-20261130-0088",
        "refund_amount": 100.0,
        "reason": "小额补偿",
    }
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "order.create_refund", "arguments": original_args},
    )
    op_id = prep.json()["operation_id"]
    token = prep.json()["confirm_token"]

    assert client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS).status_code == 200

    # Tamper refund_amount from 100.0 -> 1000.0 after user confirmed
    tampered_args = {**original_args, "refund_amount": 1000.0}
    tampered = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "order.create_refund",
            "arguments": tampered_args,
            "operation_id": op_id,
            "confirm_token": token,
            "idempotency_key": "idem_tampered_01",
        },
    )
    assert tampered.status_code == 403
    assert tampered.json()["status"] == "failed"
    assert tampered.json()["error_code"] == "ARGS_TAMPERED"
    assert count_mock_refunds() == 0


def test_irreversible_external_email_and_precheck_failure(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Precheck failure: refund exceeds order amount
    bad_prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "prepare",
            "tool_name": "order.create_refund",
            "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 99999.0, "reason": "超额"},
        },
    )
    assert bad_prep.status_code == 200
    assert bad_prep.json()["status"] == "failed"
    assert bad_prep.json()["error_code"] == "PRECHECK_FAILED"
    assert bad_prep.json()["confirm_token"] is None

    # L3 irreversible external email: prepare -> confirm -> commit -> compensation_handle is None
    mail_args = {
        "to": "vip-customer@external.com",
        "subject": "VIP 订单延迟赔付说明",
        "body": "尊敬的客户，您的退款已受理。",
    }
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "mail.send_external_email", "arguments": mail_args},
    )
    assert prep.status_code == 200
    op_id = prep.json()["operation_id"]
    token = prep.json()["confirm_token"]
    assert "不可逆" in prep.json()["impact_summary"]

    assert client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS).status_code == 200

    committed = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "mail.send_external_email",
            "arguments": mail_args,
            "operation_id": op_id,
            "confirm_token": token,
            "idempotency_key": "idem_mail_01",
        },
    )
    assert committed.status_code == 200
    assert committed.json()["status"] == "succeeded"
    assert committed.json()["is_compensatable"] is False
    assert committed.json()["compensation_handle"] is None
    assert len(list_mock_sent_emails()) == 1

    # Attempting to compensate irreversible email -> 400 COMPENSATION_NOT_SUPPORTED
    comp_try = client.post(
        f"/v1/operations/{op_id}/compensate",
        headers=SUPPORT_HEADERS,
        json={"compensation_handle": "fake_handle"},
    )
    assert comp_try.status_code == 400
    assert comp_try.json()["detail"]["error_code"] == "COMPENSATION_NOT_SUPPORTED"


def test_expired_confirm_token_and_missing_commit_credentials(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Missing credentials on commit -> 400
    missing = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "order.create_refund",
            "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 50.0, "reason": "test"},
        },
    )
    assert missing.status_code == 400
    assert missing.json()["error_code"] == "MISSING_COMMIT_CREDENTIALS"

    # Expired token -> 410 CONFIRM_TOKEN_EXPIRED
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "prepare",
            "tool_name": "approval.submit_request",
            "arguments": {"approval_type": "COMPENSATION", "summary": "测试过期", "amount": 50.0},
        },
    )
    op_id = prep.json()["operation_id"]
    token = prep.json()["confirm_token"]

    op = db_session.get(ToolOperation, op_id)
    assert op is not None
    op.token_expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    db_session.commit()

    expired = client.post(f"/v1/confirmations/{token}/confirm", headers=SUPPORT_HEADERS)
    assert expired.status_code == 410
    assert expired.json()["detail"]["error_code"] == "CONFIRM_TOKEN_EXPIRED"
