from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.adapters.mock_readonly import MOCK_ORDERS
from app.adapters.mock_writes import WriteAdapterOutcome, get_mock_ticket
from app.core.context import ExecutionContext
from app.models.tool import ToolDefinition


@dataclass(frozen=True)
class PrecheckOutcome:
    passed: bool
    impact_summary: str = ""
    error_code: str | None = None
    error_message: str | None = None


_REFUNDS: dict[str, dict[str, Any]] = {}
_SENT_EMAILS: list[dict[str, Any]] = []
_SUBMITTED_APPROVALS: dict[str, dict[str, Any]] = {}
_ESCALATIONS: dict[str, dict[str, Any]] = {}


def reset_high_risk_write_stores() -> None:
    _REFUNDS.clear()
    _SENT_EMAILS.clear()
    _SUBMITTED_APPROVALS.clear()
    _ESCALATIONS.clear()


def get_mock_refund(refund_id: str) -> dict[str, Any] | None:
    return _REFUNDS.get(refund_id)


def list_mock_sent_emails() -> list[dict[str, Any]]:
    return list(_SENT_EMAILS)


def count_mock_refunds() -> int:
    return len(_REFUNDS)


def precheck_high_risk_write(
    tool: ToolDefinition,
    arguments: dict[str, Any],
    _ctx: ExecutionContext,
) -> PrecheckOutcome:
    if tool.name == "order.create_refund":
        order_id = str(arguments["order_id"])
        refund_amount = float(arguments["refund_amount"])
        order = MOCK_ORDERS.get(order_id)
        if order is None:
            return PrecheckOutcome(
                passed=False,
                error_code="PRECHECK_FAILED",
                error_message=f"Order '{order_id}' not found",
            )
        if refund_amount > float(order["amount"]):
            return PrecheckOutcome(
                passed=False,
                error_code="PRECHECK_FAILED",
                error_message=f"Refund amount {refund_amount:.2f} exceeds order amount {order['amount']:.2f}",
            )
        return PrecheckOutcome(
            passed=True,
            impact_summary=(
                f"将为订单 {order_id} 发起退款 ¥{refund_amount:.2f}（原订单总额 ¥{order['amount']:.2f}），"
                f"原因：{arguments['reason']}。"
            ),
        )

    if tool.name == "mail.send_external_email":
        to_addr = str(arguments["to"]).strip()
        if "@" not in to_addr or "." not in to_addr.split("@", 1)[-1]:
            return PrecheckOutcome(
                passed=False,
                error_code="PRECHECK_FAILED",
                error_message=f"Invalid recipient email address: '{to_addr}'",
            )
        return PrecheckOutcome(
            passed=True,
            impact_summary=(
                f"【不可逆 L3】将向外部收件人 {to_addr} 发送正式邮件，主题：《{arguments['subject']}》。"
                "发出后不可撤回，请确认正文无误。"
            ),
        )

    if tool.name == "approval.submit_request":
        amount = arguments.get("amount")
        amount_text = f"，涉及金额 ¥{float(amount):.2f}" if amount is not None else ""
        return PrecheckOutcome(
            passed=True,
            impact_summary=f"将提交 {arguments['approval_type']} 类型业务审批单{amount_text}，摘要：{arguments['summary']}。",
        )

    if tool.name == "ticket.escalate_p0":
        ticket_id = str(arguments["ticket_id"])
        if get_mock_ticket(ticket_id) is None:
            return PrecheckOutcome(
                passed=False,
                error_code="PRECHECK_FAILED",
                error_message=f"Ticket '{ticket_id}' not found",
            )
        return PrecheckOutcome(
            passed=True,
            impact_summary=f"将把工单 {ticket_id} 升级为 P0 级重大事故并触发值班告警，影响范围：{arguments['impact_scope']}。",
        )

    return PrecheckOutcome(
        passed=True,
        impact_summary=f"即将执行高风险写操作 {tool.name}，请确认参数无误。",
    )


def execute_high_risk_write_mock(
    tool: ToolDefinition,
    arguments: dict[str, Any],
    ctx: ExecutionContext,
) -> WriteAdapterOutcome:
    if tool.name == "order.create_refund":
        refund_id = f"RF-{uuid4().hex[:8].upper()}"
        record = {
            "refund_id": refund_id,
            "order_id": arguments["order_id"],
            "refund_amount": float(arguments["refund_amount"]),
            "reason": arguments["reason"],
            "refund_status": "PROCESSING",
            "initiated_by": ctx.user_id,
        }
        _REFUNDS[refund_id] = record
        return WriteAdapterOutcome(
            succeeded=True,
            data=dict(record),
            business_id=refund_id,
            compensation_payload={"refund_id": refund_id},
            observation_summary=f"订单 {arguments['order_id']} 退款 ¥{float(arguments['refund_amount']):.2f} 已受理，退款单号 {refund_id}。",
        )

    if tool.name == "mail.send_external_email":
        message_id = f"MSG-{uuid4().hex[:8].upper()}"
        record = {
            "message_id": message_id,
            "to": arguments["to"],
            "subject": arguments["subject"],
            "body": arguments["body"],
            "status": "SENT",
            "sent_by": ctx.user_id,
        }
        _SENT_EMAILS.append(record)
        return WriteAdapterOutcome(
            succeeded=True,
            data=dict(record),
            business_id=message_id,
            compensation_payload=None,  # Irreversible L3 action
            observation_summary=f"外部邮件 {message_id} 已成功发送至 {arguments['to']}（不可逆操作）。",
        )

    if tool.name == "approval.submit_request":
        instance_id = f"OA-{uuid4().hex[:8].upper()}"
        record = {
            "instance_id": instance_id,
            "approval_type": arguments["approval_type"],
            "summary": arguments["summary"],
            "amount": arguments.get("amount"),
            "status": "SUBMITTED",
            "applicant": ctx.user_id,
        }
        _SUBMITTED_APPROVALS[instance_id] = record
        return WriteAdapterOutcome(
            succeeded=True,
            data=dict(record),
            business_id=instance_id,
            compensation_payload={"instance_id": instance_id},
            observation_summary=f"业务审批单 {instance_id} 已提交。",
        )

    if tool.name == "ticket.escalate_p0":
        ticket_id = str(arguments["ticket_id"])
        ticket = get_mock_ticket(ticket_id)
        prev_priority = ticket["priority"] if ticket else "P2"
        if ticket is not None:
            ticket["priority"] = "P0"
        esc_id = f"ESC-{uuid4().hex[:8].upper()}"
        _ESCALATIONS[esc_id] = {
            "escalation_id": esc_id,
            "ticket_id": ticket_id,
            "previous_priority": prev_priority,
            "impact_scope": arguments["impact_scope"],
        }
        return WriteAdapterOutcome(
            succeeded=True,
            data={"escalation_id": esc_id, "ticket_id": ticket_id, "priority": "P0"},
            business_id=esc_id,
            compensation_payload={"escalation_id": esc_id, "ticket_id": ticket_id, "previous_priority": prev_priority},
            observation_summary=f"工单 {ticket_id} 已升级为 P0 级事故（升级单 {esc_id}）。",
        )

    biz_id = f"HRW-{uuid4().hex[:8].upper()}"
    return WriteAdapterOutcome(
        succeeded=True,
        data={"tool": tool.name, "business_id": biz_id, "arguments": arguments},
        business_id=biz_id,
        compensation_payload={"business_id": biz_id} if tool.is_compensatable else None,
        observation_summary=f"高风险写工具 {tool.name} 执行成功。",
    )


def compensate_high_risk_write_mock(
    tool_name: str,
    compensation_payload: dict[str, Any] | None,
) -> tuple[dict[str, Any], str] | None:
    payload = compensation_payload or {}

    if tool_name == "order.create_refund":
        refund_id = payload.get("refund_id")
        refund = _REFUNDS.get(refund_id) if refund_id else None
        if refund is not None:
            refund["refund_status"] = "REVOKED"
        return (
            {"refund_id": refund_id, "refund_status": "REVOKED"},
            f"已通过补偿句柄撤销处理中的退款单 {refund_id}。",
        )

    if tool_name == "approval.submit_request":
        instance_id = payload.get("instance_id")
        inst = _SUBMITTED_APPROVALS.get(instance_id) if instance_id else None
        if inst is not None:
            inst["status"] = "WITHDRAWN"
        return (
            {"instance_id": instance_id, "status": "WITHDRAWN"},
            f"已撤回业务审批单 {instance_id}。",
        )

    if tool_name == "ticket.escalate_p0":
        ticket_id = payload.get("ticket_id")
        prev_priority = payload.get("previous_priority", "P2")
        ticket = get_mock_ticket(ticket_id) if ticket_id else None
        if ticket is not None:
            ticket["priority"] = prev_priority
        return (
            {"ticket_id": ticket_id, "restored_priority": prev_priority},
            f"已将工单 {ticket_id} 降级恢复为 {prev_priority}。",
        )

    return None
