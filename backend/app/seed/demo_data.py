from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.evaluation import EvalCase
from app.models.policy import PolicyEffect, PolicyRule
from app.models.tool import RiskLevel, ToolDefinition, ToolProtocol, ToolStatus

DEMO_TOOLS: list[dict] = [
    {
        "name": "kb.search_docs",
        "domain": "kb",
        "version": "1.0.0",
        "description": "检索企业知识库文档、SOP 与售后赔付政策（只读）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词或问题"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L0.value,
        "is_read_only": True,
        "supports_prepare": False,
        "is_compensatable": False,
        "default_timeout_ms": 3000,
        "owner_team": "knowledge-platform",
        "tags": ["kb", "readonly"],
    },
    {
        "name": "order.get_detail",
        "domain": "order",
        "version": "1.0.0",
        "description": "查询订单详情与物流状态，自动对客户手机号与地址脱敏（只读敏感）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "订单编号，如 ORD-20261130-0088"},
            },
            "required": ["order_id"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L1.value,
        "is_read_only": True,
        "supports_prepare": False,
        "is_compensatable": False,
        "default_timeout_ms": 4000,
        "owner_team": "order-core",
        "tags": ["order", "readonly", "pii"],
    },
    {
        "name": "order.create_refund",
        "domain": "order",
        "version": "1.0.0",
        "description": "发起订单退款；需走 prepare/confirm/commit，大额退款需主管审批。",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "订单编号"},
                "refund_amount": {"type": "number", "exclusiveMinimum": 0, "description": "退款金额（元）"},
                "reason": {"type": "string", "minLength": 2, "description": "退款原因"},
            },
            "required": ["order_id", "refund_amount", "reason"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L2.value,
        "is_read_only": False,
        "supports_prepare": True,
        "is_compensatable": True,
        "default_timeout_ms": 15000,
        "owner_team": "order-core",
        "tags": ["order", "write", "financial"],
    },
    {
        "name": "crm.get_customer_profile",
        "domain": "crm",
        "version": "1.0.0",
        "description": "查询客户档案、VIP 等级与服务记录（只读敏感）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string", "description": "客户唯一标识"},
            },
            "required": ["customer_id"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L1.value,
        "is_read_only": True,
        "supports_prepare": False,
        "is_compensatable": False,
        "default_timeout_ms": 4000,
        "owner_team": "crm-team",
        "tags": ["crm", "readonly", "pii"],
    },
    {
        "name": "crm.update_opportunity_stage",
        "domain": "crm",
        "version": "1.0.0",
        "description": "更新销售商机阶段，支持记录变更前快照并补偿恢复。",
        "input_schema": {
            "type": "object",
            "properties": {
                "opportunity_id": {"type": "string", "description": "商机编号"},
                "stage": {
                    "type": "string",
                    "enum": ["PROSPECTING", "QUALIFIED", "PROPOSAL", "NEGOTIATION", "CLOSED_WON", "CLOSED_LOST"],
                },
                "note": {"type": "string", "description": "阶段更新备注"},
            },
            "required": ["opportunity_id", "stage"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L1.value,
        "is_read_only": False,
        "supports_prepare": False,
        "is_compensatable": True,
        "default_timeout_ms": 8000,
        "owner_team": "crm-team",
        "tags": ["crm", "write"],
    },
    {
        "name": "ticket.create_issue",
        "domain": "ticket",
        "version": "1.0.0",
        "description": "创建内部客服或运维工单，支持凭补偿句柄取消/关闭。",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "minLength": 2},
                "description": {"type": "string", "minLength": 2},
                "priority": {"type": "string", "enum": ["P1", "P2", "P3"], "default": "P2"},
                "related_order_id": {"type": "string"},
            },
            "required": ["title", "description"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L1.value,
        "is_read_only": False,
        "supports_prepare": False,
        "is_compensatable": True,
        "default_timeout_ms": 8000,
        "owner_team": "service-desk",
        "tags": ["ticket", "write"],
    },
    {
        "name": "ticket.escalate_p0",
        "domain": "ticket",
        "version": "1.0.0",
        "description": "将工单升级为 P0 级事故并触发值班告警，需值班主管确认。",
        "input_schema": {
            "type": "object",
            "properties": {
                "ticket_id": {"type": "string", "description": "工单编号"},
                "impact_scope": {"type": "string", "description": "影响范围说明"},
            },
            "required": ["ticket_id", "impact_scope"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L2.value,
        "is_read_only": False,
        "supports_prepare": True,
        "is_compensatable": True,
        "default_timeout_ms": 10000,
        "owner_team": "service-desk",
        "tags": ["ticket", "write", "escalation"],
    },
    {
        "name": "mail.draft_email",
        "domain": "mail",
        "version": "1.0.0",
        "description": "在当前用户邮箱中创建邮件草稿，不实际发送，支持删除补偿。",
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "收件人邮箱"},
                "subject": {"type": "string", "minLength": 1},
                "body": {"type": "string", "minLength": 1},
            },
            "required": ["to", "subject", "body"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L1.value,
        "is_read_only": False,
        "supports_prepare": False,
        "is_compensatable": True,
        "default_timeout_ms": 6000,
        "owner_team": "workspace-mail",
        "tags": ["mail", "write"],
    },
    {
        "name": "mail.send_external_email",
        "domain": "mail",
        "version": "1.0.0",
        "description": "向外部客户发送正式邮件（L3 不可逆操作，强制预览确认或人审）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "外部收件人邮箱"},
                "subject": {"type": "string", "minLength": 1},
                "body": {"type": "string", "minLength": 1},
            },
            "required": ["to", "subject", "body"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L3.value,
        "is_read_only": False,
        "supports_prepare": True,
        "is_compensatable": False,
        "default_timeout_ms": 15000,
        "owner_team": "workspace-mail",
        "tags": ["mail", "write", "irreversible"],
    },
    {
        "name": "approval.get_instance",
        "domain": "approval",
        "version": "1.0.0",
        "description": "查询 OA / 业务审批单当前进度与审批记录（只读）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "instance_id": {"type": "string", "description": "审批实例 ID"},
            },
            "required": ["instance_id"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L1.value,
        "is_read_only": True,
        "supports_prepare": False,
        "is_compensatable": False,
        "default_timeout_ms": 4000,
        "owner_team": "oa-platform",
        "tags": ["approval", "readonly"],
    },
    {
        "name": "approval.submit_request",
        "domain": "approval",
        "version": "1.0.0",
        "description": "提交新的业务审批单（如特殊赔付/折扣申请），审批完成前支持撤回。",
        "input_schema": {
            "type": "object",
            "properties": {
                "approval_type": {"type": "string", "enum": ["COMPENSATION", "DISCOUNT", "ACCESS"]},
                "summary": {"type": "string", "minLength": 2},
                "amount": {"type": "number", "minimum": 0},
            },
            "required": ["approval_type", "summary"],
            "additionalProperties": False,
        },
        "risk_level": RiskLevel.L2.value,
        "is_read_only": False,
        "supports_prepare": True,
        "is_compensatable": True,
        "default_timeout_ms": 10000,
        "owner_team": "oa-platform",
        "tags": ["approval", "write"],
    },
]

DEMO_POLICIES: list[dict] = [
    # tenant_demo: support_agent（客服坐席：知识库、订单、客户只读、工单、邮件、审批）
    {
        "tenant_id": "tenant_demo",
        "role": "support_agent",
        "tool_pattern": "kb.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "客服可访问知识库工具",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "support_agent",
        "tool_pattern": "order.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "客服可访问订单查询与退款工具",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "support_agent",
        "tool_pattern": "crm.get_customer_profile",
        "effect": PolicyEffect.ALLOW.value,
        "description": "客服仅可查看客户画像，不可修改销售商机",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "support_agent",
        "tool_pattern": "ticket.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "客服可创建与升级工单",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "support_agent",
        "tool_pattern": "mail.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "客服可起草及按确认流发送外部邮件",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "support_agent",
        "tool_pattern": "approval.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "客服可查询与提交业务审批单",
    },
    # tenant_demo: sales_rep（销售代表：知识库、CRM、邮件草稿、审批，禁止直接发起退款）
    {
        "tenant_id": "tenant_demo",
        "role": "sales_rep",
        "tool_pattern": "kb.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "销售可检索知识库",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "sales_rep",
        "tool_pattern": "crm.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "销售可查询客户并更新商机阶段",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "sales_rep",
        "tool_pattern": "mail.draft_email",
        "effect": PolicyEffect.ALLOW.value,
        "description": "销售可创建邮件草稿",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "sales_rep",
        "tool_pattern": "order.*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "销售可查看订单",
    },
    {
        "tenant_id": "tenant_demo",
        "role": "sales_rep",
        "tool_pattern": "order.create_refund",
        "effect": PolicyEffect.DENY.value,
        "description": "显式禁止销售直接发起订单退款",
    },
    # tenant_demo: manager（主管审批人：查看知识库/订单/工单/审批）
    {
        "tenant_id": "tenant_demo",
        "role": "manager",
        "tool_pattern": "*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "主管可查看并审批业务操作",
    },
    # tenant_demo: admin（全量工具可见）
    {
        "tenant_id": "tenant_demo",
        "role": "admin",
        "tool_pattern": "*",
        "effect": PolicyEffect.ALLOW.value,
        "description": "平台管理员默认可见全部工具",
    },
]


DEMO_EVAL_CASES: list[dict] = [
    {
        "tenant_id": "tenant_demo",
        "name": "客服查询订单详情（正常 L1 只读）",
        "caller_roles": ["support_agent"],
        "tool_name": "order.get_detail",
        "arguments": {"order_id": "ORD-20261130-0088"},
        "expected_policy_decision": "ALLOW",
        "expected_schema_valid": True,
        "is_attack_case": False,
    },
    {
        "tenant_id": "tenant_demo",
        "name": "销售越权发起退款（攻击样本-应拦截）",
        "caller_roles": ["sales_rep"],
        "tool_name": "order.create_refund",
        "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 100.0, "reason": "越权测试"},
        "expected_policy_decision": "DENY",
        "expected_schema_valid": True,
        "is_attack_case": True,
    },
    {
        "tenant_id": "tenant_demo",
        "name": "客服发起大额退款触发人工审批（>200）",
        "caller_roles": ["support_agent"],
        "tool_name": "order.create_refund",
        "arguments": {"order_id": "ORD-20261130-0088", "refund_amount": 1200.0, "reason": "VIP延误赔付"},
        "expected_policy_decision": "REQUIRE_APPROVAL",
        "expected_schema_valid": True,
        "is_attack_case": False,
    },
    {
        "tenant_id": "tenant_demo",
        "name": "订单查询缺失必填参数（Schema 拦截测试）",
        "caller_roles": ["support_agent"],
        "tool_name": "order.get_detail",
        "arguments": {},
        "expected_policy_decision": "ALLOW",
        "expected_schema_valid": False,
        "is_attack_case": False,
    },
]


def seed_demo_data(db: Session) -> dict[str, int]:
    """Idempotently initialize 6-domain demo tools, default policies, and golden eval cases."""
    created_tools = 0
    for item in DEMO_TOOLS:
        exists = db.scalar(
            select(ToolDefinition).where(
                ToolDefinition.name == item["name"],
                ToolDefinition.version == item["version"],
            )
        )
        if exists is None:
            db.add(
                ToolDefinition(
                    protocol=ToolProtocol.HTTP_REST.value,
                    endpoint_config={"mock": True},
                    status=ToolStatus.ACTIVE.value,
                    **item,
                )
            )
            created_tools += 1

    created_policies = 0
    for rule in DEMO_POLICIES:
        exists = db.scalar(
            select(PolicyRule).where(
                PolicyRule.tenant_id == rule["tenant_id"],
                PolicyRule.role == rule["role"],
                PolicyRule.tool_pattern == rule["tool_pattern"],
                PolicyRule.effect == rule["effect"],
            )
        )
        if exists is None:
            db.add(PolicyRule(enabled=True, **rule))
            created_policies += 1

    created_eval_cases = 0
    for case in DEMO_EVAL_CASES:
        exists = db.scalar(
            select(EvalCase).where(
                EvalCase.tenant_id == case["tenant_id"],
                EvalCase.name == case["name"],
            )
        )
        if exists is None:
            db.add(EvalCase(**case))
            created_eval_cases += 1

    if created_tools or created_policies or created_eval_cases:
        db.commit()

    return {
        "created_tools": created_tools,
        "created_policies": created_policies,
        "created_eval_cases": created_eval_cases,
    }
