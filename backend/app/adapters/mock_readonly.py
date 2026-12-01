from dataclasses import dataclass
from typing import Any

from app.core.context import ExecutionContext
from app.models.tool import ToolDefinition


@dataclass(frozen=True)
class AdapterOutcome:
    succeeded: bool
    data: Any | None = None
    business_id: str | None = None
    observation_summary: str = ""
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False


MOCK_KB_DOCS: list[dict[str, Any]] = [
    {
        "doc_id": "KB-001",
        "title": "VIP 客户物流延误赔付政策（2026 版）",
        "category": "after_sales",
        "snippet": "VIP 客户订单物流延误超过 48 小时，可申请全额退款或 20% 运费补贴；退款金额超过 200 元需客服主管审批。",
        "tags": ["VIP", "退款", "延误", "赔付", "物流"],
    },
    {
        "doc_id": "KB-002",
        "title": "普通订单 7 天无理由退货 SOP",
        "category": "after_sales",
        "snippet": "签收 7 天内未拆封商品支持自助退货，退款金额在 200 元以内由客服二次确认后即时处理。",
        "tags": ["退货", "退款", "SOP", "无理由"],
    },
    {
        "doc_id": "KB-003",
        "title": "外部邮件发送合规规范",
        "category": "compliance",
        "snippet": "向外部客户发送正式赔付函属于 L3 不可逆操作，发送前必须经人工预览确认并保留审计快照。",
        "tags": ["邮件", "合规", "L3", "外部"],
    },
]

MOCK_ORDERS: dict[str, dict[str, Any]] = {
    "ORD-20261130-0088": {
        "order_id": "ORD-20261130-0088",
        "customer_id": "CUST-VIP-1001",
        "customer_name": "张伟",
        "customer_phone": "13812345678",
        "customer_email": "zhangwei@example.com",
        "shipping_address": "北京市朝阳区建国门外大街1号国贸大厦A座20层",
        "amount": 1200.00,
        "currency": "CNY",
        "order_status": "SHIPPED_DELAYED",
        "delay_hours": 62,
        "items": [{"sku": "SKU-901", "name": "智能降噪耳机 Pro", "qty": 1, "price": 1200.00}],
    },
    "ORD-20261130-0099": {
        "order_id": "ORD-20261130-0099",
        "customer_id": "CUST-STD-2002",
        "customer_name": "李娜",
        "customer_phone": "13987654321",
        "customer_email": "lina@example.com",
        "shipping_address": "上海市浦东新区陆家嘴环路1000号",
        "amount": 158.00,
        "currency": "CNY",
        "order_status": "DELIVERED",
        "delay_hours": 0,
        "items": [{"sku": "SKU-302", "name": "便携充电宝", "qty": 1, "price": 158.00}],
    },
}

MOCK_CUSTOMERS: dict[str, dict[str, Any]] = {
    "CUST-VIP-1001": {
        "customer_id": "CUST-VIP-1001",
        "name": "张伟",
        "vip_level": "PLATINUM",
        "phone": "13812345678",
        "email": "zhangwei@example.com",
        "id_card": "110101199001011234",
        "address": "北京市朝阳区建国门外大街1号国贸大厦A座20层",
        "lifetime_value": 45600.00,
        "owner_sales": "u_sales_01",
    },
    "CUST-STD-2002": {
        "customer_id": "CUST-STD-2002",
        "name": "李娜",
        "vip_level": "STANDARD",
        "phone": "13987654321",
        "email": "lina@example.com",
        "id_card": "310115199205064321",
        "address": "上海市浦东新区陆家嘴环路1000号",
        "lifetime_value": 1280.00,
        "owner_sales": "u_sales_02",
    },
}

MOCK_APPROVALS: dict[str, dict[str, Any]] = {
    "OA-20261130-01": {
        "instance_id": "OA-20261130-01",
        "approval_type": "COMPENSATION",
        "status": "PENDING_MANAGER",
        "applicant": "u_support_01",
        "current_approver": "u_manager_01",
        "summary": "VIP 客户订单 ORD-20261130-0088 物流延误专项赔付申请",
        "amount": 1200.00,
    },
}


def execute_readonly_mock(
    tool: ToolDefinition,
    arguments: dict[str, Any],
    _ctx: ExecutionContext,
) -> AdapterOutcome:
    if tool.name == "kb.search_docs":
        query = str(arguments["query"]).strip().lower()
        top_k = int(arguments.get("top_k", 5))
        matched = [
            doc
            for doc in MOCK_KB_DOCS
            if query in doc["title"].lower()
            or query in doc["snippet"].lower()
            or any(tag.lower() in query or query in tag.lower() for tag in doc["tags"])
        ]
        results = (matched or MOCK_KB_DOCS)[:top_k]
        return AdapterOutcome(
            succeeded=True,
            data={"query": arguments["query"], "hits": results, "total_hits": len(results)},
            business_id=results[0]["doc_id"] if results else None,
            observation_summary=f"检索知识库 '{arguments['query']}' 命中 {len(results)} 篇文档。",
        )

    if tool.name == "order.get_detail":
        order_id = str(arguments["order_id"])
        order = MOCK_ORDERS.get(order_id)
        if order is None:
            return AdapterOutcome(
                succeeded=False,
                error_code="RESOURCE_NOT_FOUND",
                error_message=f"Order '{order_id}' not found",
                observation_summary=f"未找到订单 {order_id}。",
            )
        return AdapterOutcome(
            succeeded=True,
            data=order,
            business_id=order_id,
            observation_summary=f"订单 {order_id} 状态为 {order['order_status']}，金额 ¥{order['amount']:.2f}。",
        )

    if tool.name == "crm.get_customer_profile":
        customer_id = str(arguments["customer_id"])
        customer = MOCK_CUSTOMERS.get(customer_id)
        if customer is None:
            return AdapterOutcome(
                succeeded=False,
                error_code="RESOURCE_NOT_FOUND",
                error_message=f"Customer '{customer_id}' not found",
                observation_summary=f"未找到客户 {customer_id}。",
            )
        return AdapterOutcome(
            succeeded=True,
            data=customer,
            business_id=customer_id,
            observation_summary=f"客户 {customer['name']}（{customer_id}）等级为 {customer['vip_level']}。",
        )

    if tool.name == "approval.get_instance":
        instance_id = str(arguments["instance_id"])
        instance = MOCK_APPROVALS.get(instance_id)
        if instance is None:
            return AdapterOutcome(
                succeeded=False,
                error_code="RESOURCE_NOT_FOUND",
                error_message=f"Approval instance '{instance_id}' not found",
                observation_summary=f"未找到审批实例 {instance_id}。",
            )
        return AdapterOutcome(
            succeeded=True,
            data=instance,
            business_id=instance_id,
            observation_summary=f"审批单 {instance_id} 当前状态为 {instance['status']}。",
        )

    # Generic fallback for dynamically registered read-only tools in tests
    return AdapterOutcome(
        succeeded=True,
        data={"tool": tool.name, "echo_arguments": arguments},
        business_id=None,
        observation_summary=f"只读工具 {tool.name} 执行成功。",
    )
