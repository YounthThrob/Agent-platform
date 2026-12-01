from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.core.context import ExecutionContext
from app.models.tool import ToolDefinition


@dataclass(frozen=True)
class WriteAdapterOutcome:
    succeeded: bool
    data: dict[str, Any] | None = None
    business_id: str | None = None
    compensation_payload: dict[str, Any] | None = None
    observation_summary: str = ""
    error_code: str | None = None
    error_message: str | None = None


# In-memory mock business state stores (resettable in tests)
_TICKETS: dict[str, dict[str, Any]] = {}
_OPPORTUNITIES: dict[str, dict[str, Any]] = {}
_MAIL_DRAFTS: dict[str, dict[str, Any]] = {}


def reset_mock_write_stores() -> None:
    _TICKETS.clear()
    _OPPORTUNITIES.clear()
    _OPPORTUNITIES.update(
        {
            "OPP-2026-001": {
                "opportunity_id": "OPP-2026-001",
                "customer_id": "CUST-VIP-1001",
                "stage": "QUALIFIED",
                "note": "Initial qualification complete",
            },
            "OPP-2026-002": {
                "opportunity_id": "OPP-2026-002",
                "customer_id": "CUST-STD-2002",
                "stage": "PROSPECTING",
                "note": "Inbound lead",
            },
        }
    )
    _MAIL_DRAFTS.clear()


reset_mock_write_stores()


def get_mock_ticket(ticket_id: str) -> dict[str, Any] | None:
    return _TICKETS.get(ticket_id)


def get_mock_opportunity(opportunity_id: str) -> dict[str, Any] | None:
    return _OPPORTUNITIES.get(opportunity_id)


def get_mock_draft(draft_id: str) -> dict[str, Any] | None:
    return _MAIL_DRAFTS.get(draft_id)


def count_mock_tickets() -> int:
    return len(_TICKETS)


def execute_low_risk_write_mock(
    tool: ToolDefinition,
    arguments: dict[str, Any],
    ctx: ExecutionContext,
) -> WriteAdapterOutcome:
    if tool.name == "ticket.create_issue":
        ticket_id = f"TK-{uuid4().hex[:8].upper()}"
        record = {
            "ticket_id": ticket_id,
            "title": arguments["title"],
            "description": arguments["description"],
            "priority": arguments.get("priority", "P2"),
            "related_order_id": arguments.get("related_order_id"),
            "status": "OPEN",
            "created_by": ctx.user_id,
            "tenant_id": ctx.tenant_id,
        }
        _TICKETS[ticket_id] = record
        return WriteAdapterOutcome(
            succeeded=True,
            data=dict(record),
            business_id=ticket_id,
            compensation_payload={"ticket_id": ticket_id},
            observation_summary=f"工单 {ticket_id} 已创建（优先级 {record['priority']}）。",
        )

    if tool.name == "crm.update_opportunity_stage":
        opp_id = str(arguments["opportunity_id"])
        opp = _OPPORTUNITIES.get(opp_id)
        if opp is None:
            return WriteAdapterOutcome(
                succeeded=False,
                error_code="RESOURCE_NOT_FOUND",
                error_message=f"Opportunity '{opp_id}' not found",
                observation_summary=f"未找到商机 {opp_id}。",
            )
        previous_stage = opp["stage"]
        previous_note = opp.get("note")
        opp["stage"] = arguments["stage"]
        if "note" in arguments:
            opp["note"] = arguments["note"]
        return WriteAdapterOutcome(
            succeeded=True,
            data={
                "opportunity_id": opp_id,
                "previous_stage": previous_stage,
                "current_stage": opp["stage"],
                "note": opp.get("note"),
            },
            business_id=opp_id,
            compensation_payload={
                "opportunity_id": opp_id,
                "previous_stage": previous_stage,
                "previous_note": previous_note,
            },
            observation_summary=f"商机 {opp_id} 阶段已从 {previous_stage} 更新为 {opp['stage']}。",
        )

    if tool.name == "mail.draft_email":
        draft_id = f"DRF-{uuid4().hex[:8].upper()}"
        draft = {
            "draft_id": draft_id,
            "to": arguments["to"],
            "subject": arguments["subject"],
            "body": arguments["body"],
            "status": "DRAFT",
            "owner": ctx.user_id,
        }
        _MAIL_DRAFTS[draft_id] = draft
        return WriteAdapterOutcome(
            succeeded=True,
            data=dict(draft),
            business_id=draft_id,
            compensation_payload={"draft_id": draft_id},
            observation_summary=f"邮件草稿 {draft_id} 已保存至草稿箱。",
        )

    business_id = f"BIZ-{uuid4().hex[:8].upper()}"
    return WriteAdapterOutcome(
        succeeded=True,
        data={"tool": tool.name, "business_id": business_id, "arguments": arguments},
        business_id=business_id,
        compensation_payload={"business_id": business_id} if tool.is_compensatable else None,
        observation_summary=f"低风险写工具 {tool.name} 执行成功。",
    )


def compensate_write_mock(
    tool_name: str,
    compensation_payload: dict[str, Any] | None,
) -> tuple[dict[str, Any], str]:
    payload = compensation_payload or {}

    if tool_name == "ticket.create_issue":
        ticket_id = payload.get("ticket_id")
        ticket = _TICKETS.get(ticket_id) if ticket_id else None
        if ticket is not None:
            ticket["status"] = "CANCELLED"
        return (
            {"ticket_id": ticket_id, "status": "CANCELLED"},
            f"已通过补偿句柄取消工单 {ticket_id}。",
        )

    if tool_name == "crm.update_opportunity_stage":
        opp_id = payload.get("opportunity_id")
        previous_stage = payload.get("previous_stage")
        previous_note = payload.get("previous_note")
        opp = _OPPORTUNITIES.get(opp_id) if opp_id else None
        if opp is not None and previous_stage is not None:
            opp["stage"] = previous_stage
            opp["note"] = previous_note
        return (
            {"opportunity_id": opp_id, "restored_stage": previous_stage},
            f"已将商机 {opp_id} 阶段恢复为 {previous_stage}。",
        )

    if tool_name == "mail.draft_email":
        draft_id = payload.get("draft_id")
        _MAIL_DRAFTS.pop(draft_id, None)
        return (
            {"draft_id": draft_id, "deleted": True},
            f"已删除邮件草稿 {draft_id}。",
        )

    return (
        {"compensated": True, "payload": payload},
        f"已完成工具 {tool_name} 的逆向补偿。",
    )
