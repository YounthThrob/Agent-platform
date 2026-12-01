from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.adapters.mock_high_risk_writes import count_mock_refunds
from app.models.approval import ApprovalRecord
from app.seed.demo_data import seed_demo_data

SUPPORT_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_support_01",
    "X-User-Roles": "support_agent",
}

SELF_MANAGER_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_support_01",
    "X-User-Roles": "support_agent,manager",
}

MANAGER_HEADERS = {
    "X-Tenant-Id": "tenant_demo",
    "X-User-Id": "u_manager_01",
    "X-User-Roles": "manager",
}


def test_large_refund_approval_and_checkpoint_resume_end_to_end(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    large_refund_args = {
        "order_id": "ORD-20261130-0088",
        "refund_amount": 1200.0,
        "reason": "VIP 物流延误超过 48 小时全额退款",
    }

    # 1. Prepare triggers REQUIRE_APPROVAL (> 200)
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "order.create_refund", "arguments": large_refund_args},
    )
    assert prep.status_code == 200
    prep_body = prep.json()
    assert prep_body["status"] == "pending"
    assert prep_body["policy_decision"] == "REQUIRE_APPROVAL"
    assert prep_body["approval_id"].startswith("apv_")
    assert prep_body["confirm_token"].startswith("ctok_")

    op_id = prep_body["operation_id"]
    approval_id = prep_body["approval_id"]
    confirm_token = prep_body["confirm_token"]

    # 2. Save suspended Agent Checkpoint
    ckpt_create = client.post(
        "/v1/checkpoints",
        headers=SUPPORT_HEADERS,
        json={
            "session_id": "sess_vip_001",
            "state_snapshot": {
                "step": "waiting_refund_approval",
                "pending_args": large_refund_args,
                "confirm_token": confirm_token,
            },
            "waiting_operation_id": op_id,
            "waiting_approval_id": approval_id,
        },
    )
    assert ckpt_create.status_code == 201
    ckpt_id = ckpt_create.json()["checkpoint_id"]
    assert ckpt_create.json()["status"] == "SUSPENDED"
    assert ckpt_create.json()["approval_status"] == "PENDING"
    assert ckpt_create.json()["ready_to_resume"] is False

    # Cannot resume while PENDING -> 409 CHECKPOINT_NOT_READY
    early_resume = client.post(f"/v1/checkpoints/{ckpt_id}/resume", headers=SUPPORT_HEADERS)
    assert early_resume.status_code == 409
    assert early_resume.json()["detail"]["error_code"] == "CHECKPOINT_NOT_READY"

    # Cannot commit while PENDING -> 403 APPROVAL_PENDING
    early_commit = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "order.create_refund",
            "arguments": large_refund_args,
            "operation_id": op_id,
            "approval_id": approval_id,
            "confirm_token": confirm_token,
            "idempotency_key": "idem_large_refund_01",
        },
    )
    assert early_commit.status_code == 403
    assert early_commit.json()["error_code"] == "APPROVAL_PENDING"

    # Unauthorized role cannot approve -> 403 APPROVER_ROLE_REQUIRED
    bad_role = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=SUPPORT_HEADERS,
        json={"decision": "APPROVE", "comment": "try"},
    )
    assert bad_role.status_code == 403
    assert bad_role.json()["detail"]["error_code"] == "APPROVER_ROLE_REQUIRED"

    # Self-approval blocked -> 403 SELF_APPROVAL_FORBIDDEN
    self_apv = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=SELF_MANAGER_HEADERS,
        json={"decision": "APPROVE", "comment": "self"},
    )
    assert self_apv.status_code == 403
    assert self_apv.json()["detail"]["error_code"] == "SELF_APPROVAL_FORBIDDEN"

    # 3. Manager lists pending approvals and approves
    pending_list = client.get("/v1/approvals", headers=MANAGER_HEADERS, params={"status": "PENDING"})
    assert pending_list.status_code == 200
    assert any(item["approval_id"] == approval_id for item in pending_list.json())

    approved = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=MANAGER_HEADERS,
        json={"decision": "APPROVE", "comment": "VIP 政策核实无误，同意退款"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approver_id"] == "u_manager_01"

    # Duplicate decision -> 409 APPROVAL_ALREADY_DECIDED
    dup_dec = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=MANAGER_HEADERS,
        json={"decision": "REJECT", "comment": "late"},
    )
    assert dup_dec.status_code == 409
    assert dup_dec.json()["detail"]["error_code"] == "APPROVAL_ALREADY_DECIDED"

    # 4. Checkpoint now ready -> resume returns saved state snapshot
    ckpt_ready = client.get(f"/v1/checkpoints/{ckpt_id}", headers=SUPPORT_HEADERS)
    assert ckpt_ready.status_code == 200
    assert ckpt_ready.json()["ready_to_resume"] is True

    resumed = client.post(f"/v1/checkpoints/{ckpt_id}/resume", headers=SUPPORT_HEADERS)
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "RESUMED"
    snapshot = resumed.json()["state_snapshot"]

    # 5. Agent commits with full triple (approval_id + confirm_token + idempotency_key)
    committed = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "order.create_refund",
            "arguments": snapshot["pending_args"],
            "operation_id": op_id,
            "approval_id": approval_id,
            "confirm_token": snapshot["confirm_token"],
            "idempotency_key": "idem_large_refund_01",
        },
    )
    assert committed.status_code == 200
    assert committed.json()["status"] == "succeeded"
    assert committed.json()["policy_decision"] == "ALLOW_WITH_APPROVAL"
    assert committed.json()["approval_id"] == approval_id
    assert count_mock_refunds() == 1


def test_rejected_and_expired_approvals_block_commit_and_fail_checkpoint(
    db_session: Session,
    client: TestClient,
) -> None:
    seed_demo_data(db_session)

    # Create a ticket first so ticket.escalate_p0 precheck passes
    tk = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "tool_name": "ticket.create_issue",
            "idempotency_key": "idem_tk_for_p0",
            "arguments": {"title": "支付回调延迟", "description": "部分用户反馈超时"},
        },
    )
    ticket_id = tk.json()["business_id"]

    # Prepare P0 escalation -> triggers REQUIRE_APPROVAL
    esc_args = {"ticket_id": ticket_id, "impact_scope": "华东区支付"}
    prep = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "ticket.escalate_p0", "arguments": esc_args},
    )
    assert prep.status_code == 200
    assert prep.json()["policy_decision"] == "REQUIRE_APPROVAL"
    op_id = prep.json()["operation_id"]
    approval_id = prep.json()["approval_id"]
    token = prep.json()["confirm_token"]

    ckpt = client.post(
        "/v1/checkpoints",
        headers=SUPPORT_HEADERS,
        json={
            "session_id": "sess_p0_01",
            "state_snapshot": {"ticket_id": ticket_id},
            "waiting_operation_id": op_id,
            "waiting_approval_id": approval_id,
        },
    )
    ckpt_id = ckpt.json()["checkpoint_id"]

    # Manager rejects
    rej = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=MANAGER_HEADERS,
        json={"decision": "REJECT", "comment": "未达到 P0 标准"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    # Resume marks checkpoint FAILED -> 409 CHECKPOINT_APPROVAL_FAILED
    res_fail = client.post(f"/v1/checkpoints/{ckpt_id}/resume", headers=SUPPORT_HEADERS)
    assert res_fail.status_code == 409
    assert res_fail.json()["detail"]["error_code"] == "CHECKPOINT_APPROVAL_FAILED"
    assert client.get(f"/v1/checkpoints/{ckpt_id}", headers=SUPPORT_HEADERS).json()["status"] == "FAILED"

    # Commit blocked -> 403 APPROVAL_REJECTED
    commit_rej = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={
            "phase": "commit",
            "tool_name": "ticket.escalate_p0",
            "arguments": esc_args,
            "operation_id": op_id,
            "approval_id": approval_id,
            "confirm_token": token,
            "idempotency_key": "idem_p0_commit_01",
        },
    )
    assert commit_rej.status_code == 403
    assert commit_rej.json()["error_code"] == "APPROVAL_REJECTED"

    # Expired approval -> 410 APPROVAL_EXPIRED
    prep2 = client.post(
        "/v1/tools/execute",
        headers=SUPPORT_HEADERS,
        json={"phase": "prepare", "tool_name": "ticket.escalate_p0", "arguments": esc_args},
    )
    apv2_id = prep2.json()["approval_id"]
    apv_row = db_session.get(ApprovalRecord, apv2_id)
    assert apv_row is not None
    apv_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    db_session.commit()

    exp_resp = client.post(
        f"/v1/approvals/{apv2_id}/decision",
        headers=MANAGER_HEADERS,
        json={"decision": "APPROVE", "comment": "too late"},
    )
    assert exp_resp.status_code == 410
    assert exp_resp.json()["detail"]["error_code"] == "APPROVAL_EXPIRED"
