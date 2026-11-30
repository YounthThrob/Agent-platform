from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.models.tool import RiskLevel, ToolStatus
from app.schemas.tool import (
    OpenAIFunctionSpec,
    OpenAIFunctionTool,
    ToolCreateRequest,
    ToolDiscoveryResponse,
    ToolResponse,
    ToolStatusUpdateRequest,
)
from app.services import policy_service, registry_service

router = APIRouter(prefix="/v1/tools", tags=["tools"])


@router.post("", response_model=ToolResponse, status_code=status.HTTP_201_CREATED)
def register_tool(payload: ToolCreateRequest, db: Session = Depends(get_db)) -> ToolResponse:
    tool = registry_service.register_tool(db, payload)
    return ToolResponse.model_validate(tool)


@router.get("", response_model=list[ToolResponse])
def list_tools(
    domain: str | None = Query(default=None),
    risk_level: RiskLevel | None = Query(default=None),
    tool_status: ToolStatus | None = Query(default=None, alias="status"),
    name: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ToolResponse]:
    tools = registry_service.list_tools(
        db,
        domain=domain,
        risk_level=risk_level,
        tool_status=tool_status,
        name=name,
    )
    return [ToolResponse.model_validate(tool) for tool in tools]


@router.get("/schemas", response_model=ToolDiscoveryResponse)
def discover_tool_schemas(
    name_format: Literal["canonical", "openai"] = Query(default="canonical"),
    domain: str | None = Query(default=None),
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> ToolDiscoveryResponse:
    active_tools = registry_service.list_tools(db, domain=domain, tool_status=ToolStatus.ACTIVE)
    latest_active = registry_service.select_latest_active_versions(active_tools)
    visible_tools = policy_service.filter_visible_tools(db, ctx, latest_active)

    projected: list[OpenAIFunctionTool] = []
    for tool in visible_tools:
        fn_name = tool.name.replace(".", "__") if name_format == "openai" else tool.name
        projected.append(
            OpenAIFunctionTool(
                type="function",
                function=OpenAIFunctionSpec(
                    name=fn_name,
                    description=f"[{tool.risk_level}] {tool.description}",
                    parameters=tool.input_schema,
                ),
            )
        )

    return ToolDiscoveryResponse(
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        roles=list(ctx.roles),
        total=len(projected),
        tools=projected,
    )


@router.get("/{tool_id}", response_model=ToolResponse)
def get_tool(tool_id: str, db: Session = Depends(get_db)) -> ToolResponse:
    tool = registry_service.get_tool_by_id(db, tool_id)
    return ToolResponse.model_validate(tool)


@router.patch("/{tool_id}/status", response_model=ToolResponse)
def update_tool_status(
    tool_id: str,
    payload: ToolStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> ToolResponse:
    tool = registry_service.update_tool_status(db, tool_id, payload.status)
    return ToolResponse.model_validate(tool)
