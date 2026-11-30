from fnmatch import fnmatchcase

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext
from app.models.policy import PolicyEffect, PolicyRule
from app.models.tool import RISK_LEVEL_ORDER, RiskLevel, ToolDefinition
from app.schemas.policy import PolicyCreateRequest


def create_policy(db: Session, payload: PolicyCreateRequest) -> PolicyRule:
    rule = PolicyRule(
        tenant_id=payload.tenant_id,
        role=payload.role,
        tool_pattern=payload.tool_pattern,
        effect=payload.effect.value,
        max_risk_level=payload.max_risk_level.value if payload.max_risk_level else None,
        description=payload.description,
        enabled=payload.enabled,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


def list_policies(
    db: Session,
    *,
    tenant_id: str | None = None,
    role: str | None = None,
    enabled: bool | None = None,
) -> list[PolicyRule]:
    stmt = select(PolicyRule)
    if tenant_id:
        stmt = stmt.where(PolicyRule.tenant_id == tenant_id)
    if role:
        stmt = stmt.where(PolicyRule.role == role)
    if enabled is not None:
        stmt = stmt.where(PolicyRule.enabled == enabled)
    stmt = stmt.order_by(PolicyRule.tenant_id.asc(), PolicyRule.role.asc(), PolicyRule.created_at.asc())
    return list(db.scalars(stmt).all())


def _rule_matches_tool(rule: PolicyRule, tool: ToolDefinition) -> bool:
    if not fnmatchcase(tool.name, rule.tool_pattern):
        return False
    if rule.max_risk_level is not None:
        tool_risk = RISK_LEVEL_ORDER[RiskLevel(tool.risk_level)]
        max_risk = RISK_LEVEL_ORDER[RiskLevel(rule.max_risk_level)]
        if tool_risk > max_risk:
            return False
    return True


def is_tool_visible(tool: ToolDefinition, rules: list[PolicyRule]) -> bool:
    """Default Deny policy evaluation where any matching explicit DENY overrides ALLOW."""
    allowed = False
    for rule in rules:
        if not _rule_matches_tool(rule, tool):
            continue
        if rule.effect == PolicyEffect.DENY.value:
            return False
        if rule.effect == PolicyEffect.ALLOW.value:
            allowed = True
    return allowed


def filter_visible_tools(
    db: Session,
    ctx: ExecutionContext,
    candidates: list[ToolDefinition],
) -> list[ToolDefinition]:
    if not candidates or not ctx.roles:
        return []

    stmt = select(PolicyRule).where(
        PolicyRule.tenant_id == ctx.tenant_id,
        PolicyRule.role.in_(list(ctx.roles)),
        PolicyRule.enabled.is_(True),
    )
    rules = list(db.scalars(stmt).all())
    if not rules:
        return []

    return [tool for tool in candidates if is_tool_visible(tool, rules)]
