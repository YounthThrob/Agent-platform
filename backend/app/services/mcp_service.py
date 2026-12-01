import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.context import ExecutionContext
from app.models.tool import RiskLevel, ToolStatus
from app.schemas.execution import ExecutionStatus, RequestContextMetadata, ToolExecuteRequest
from app.schemas.mcp import JsonRpcError, JsonRpcRequest, JsonRpcResponse
from app.services import gateway_service, policy_service, registry_service

MCP_PROTOCOL_VERSION = "2025-03-26"


def handle_mcp_request(
    db: Session,
    ctx: ExecutionContext,
    request: JsonRpcRequest,
) -> JsonRpcResponse:
    method = request.method

    if method == "initialize":
        return JsonRpcResponse(
            id=request.id,
            result={
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": settings.app_name,
                    "version": settings.app_version,
                },
            },
        )

    if method == "ping":
        return JsonRpcResponse(id=request.id, result={})

    if method == "tools/list":
        active_tools = registry_service.list_tools(db, tool_status=ToolStatus.ACTIVE)
        latest_active = registry_service.select_latest_active_versions(active_tools)
        visible_tools = policy_service.filter_visible_tools(db, ctx, latest_active)

        mcp_tools: list[dict[str, Any]] = []
        for tool in visible_tools:
            mcp_tools.append(
                {
                    "name": tool.name,
                    "description": f"[{tool.risk_level}] {tool.description}",
                    "inputSchema": tool.input_schema,
                    "annotations": {
                        "readOnlyHint": tool.is_read_only,
                        "destructiveHint": (not tool.is_read_only)
                        and tool.risk_level in (RiskLevel.L2.value, RiskLevel.L3.value),
                        "idempotentHint": tool.is_read_only,
                        "riskLevel": tool.risk_level,
                    },
                }
            )
        return JsonRpcResponse(id=request.id, result={"tools": mcp_tools})

    if method == "tools/call":
        params = request.params or {}
        tool_name = params.get("name")
        if not tool_name or not isinstance(tool_name, str):
            return JsonRpcResponse(
                id=request.id,
                error=JsonRpcError(code=-32602, message="Invalid params: 'name' must be a non-empty string"),
            )

        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return JsonRpcResponse(
                id=request.id,
                error=JsonRpcError(code=-32602, message="Invalid params: 'arguments' must be an object"),
            )

        meta = params.get("_meta") or {}
        if not isinstance(meta, dict):
            meta = {}

        exec_req = ToolExecuteRequest(
            phase=meta.get("phase", "auto"),
            tool_name=tool_name,
            tool_version=meta.get("tool_version"),
            arguments=arguments,
            idempotency_key=meta.get("idempotency_key"),
            operation_id=meta.get("operation_id"),
            confirm_token=meta.get("confirm_token"),
            approval_id=meta.get("approval_id"),
            context=RequestContextMetadata(
                session_id=meta.get("session_id"),
                checkpoint_id=meta.get("checkpoint_id"),
                app_id=meta.get("app_id") or ctx.app_id or "mcp_client",
                trace_id=meta.get("trace_id"),
            ),
        )

        try:
            http_status, exec_result = gateway_service.execute_tool(db, ctx, exec_req)
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
            return JsonRpcResponse(
                id=request.id,
                result={
                    "content": [{"type": "text", "text": json.dumps(detail, ensure_ascii=False)}],
                    "structuredContent": detail,
                    "isError": True,
                },
            )

        structured = exec_result.model_dump(mode="json")
        is_error = http_status >= 400 or exec_result.status == ExecutionStatus.FAILED
        return JsonRpcResponse(
            id=request.id,
            result={
                "content": [
                    {
                        "type": "text",
                        "text": exec_result.observation_summary,
                    }
                ],
                "structuredContent": structured,
                "isError": is_error,
            },
        )

    return JsonRpcResponse(
        id=request.id,
        error=JsonRpcError(code=-32601, message=f"Method not found: {method}"),
    )
