from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.tool import RiskLevel, ToolDefinition, ToolStatus
from app.schemas.tool import ToolCreateRequest, parse_semver


def register_tool(db: Session, payload: ToolCreateRequest) -> ToolDefinition:
    existing = db.scalar(
        select(ToolDefinition).where(
            ToolDefinition.name == payload.name,
            ToolDefinition.version == payload.version,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "TOOL_VERSION_EXISTS",
                "message": f"Tool '{payload.name}' version '{payload.version}' already exists",
            },
        )

    tool = ToolDefinition(
        name=payload.name,
        domain=payload.domain,
        version=payload.version,
        description=payload.description,
        input_schema=payload.input_schema,
        output_schema=payload.output_schema,
        protocol=payload.protocol.value,
        endpoint_config=payload.endpoint_config,
        risk_level=payload.risk_level.value,
        is_read_only=payload.is_read_only,
        supports_prepare=payload.supports_prepare,
        is_compensatable=payload.is_compensatable,
        default_timeout_ms=payload.default_timeout_ms,
        owner_team=payload.owner_team,
        tags=payload.tags,
        status=payload.status.value,
    )
    db.add(tool)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "TOOL_VERSION_EXISTS",
                "message": f"Tool '{payload.name}' version '{payload.version}' already exists",
            },
        ) from exc
    db.refresh(tool)
    return tool


def list_tools(
    db: Session,
    *,
    domain: str | None = None,
    risk_level: RiskLevel | None = None,
    tool_status: ToolStatus | None = None,
    name: str | None = None,
) -> list[ToolDefinition]:
    stmt = select(ToolDefinition)
    if domain:
        stmt = stmt.where(ToolDefinition.domain == domain)
    if risk_level:
        stmt = stmt.where(ToolDefinition.risk_level == risk_level.value)
    if tool_status:
        stmt = stmt.where(ToolDefinition.status == tool_status.value)
    if name:
        stmt = stmt.where(ToolDefinition.name == name)
    stmt = stmt.order_by(ToolDefinition.name.asc(), ToolDefinition.created_at.desc())
    return list(db.scalars(stmt).all())


def get_tool_by_id(db: Session, tool_id: str) -> ToolDefinition:
    tool = db.get(ToolDefinition, tool_id)
    if tool is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "TOOL_NOT_FOUND",
                "message": f"Tool '{tool_id}' not found",
            },
        )
    return tool


def update_tool_status(db: Session, tool_id: str, new_status: ToolStatus) -> ToolDefinition:
    tool = get_tool_by_id(db, tool_id)
    tool.status = new_status.value
    db.commit()
    db.refresh(tool)
    return tool


def select_latest_active_versions(tools: list[ToolDefinition]) -> list[ToolDefinition]:
    latest_by_name: dict[str, ToolDefinition] = {}
    for tool in tools:
        if tool.status != ToolStatus.ACTIVE.value:
            continue
        current = latest_by_name.get(tool.name)
        if current is None or parse_semver(tool.version) > parse_semver(current.version):
            latest_by_name[tool.name] = tool
    return [latest_by_name[name] for name in sorted(latest_by_name.keys())]
