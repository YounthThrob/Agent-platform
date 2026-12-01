import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.mcp import JsonRpcRequest, JsonRpcResponse
from app.services import mcp_service

router = APIRouter(tags=["mcp"])


@router.post("/mcp", response_model=JsonRpcResponse, response_model_exclude_none=True)
def mcp_streamable_http(
    payload: JsonRpcRequest,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> JsonRpcResponse:
    return mcp_service.handle_mcp_request(db, ctx, payload)


@router.get("/mcp/sse")
def mcp_sse_endpoint(
    ctx: ExecutionContext = Depends(get_execution_context),
) -> StreamingResponse:
    async def _event_stream():
        event_data = json.dumps(
            {"endpoint": "/mcp", "tenant_id": ctx.tenant_id, "protocol": "mcp-streamable-http"},
            ensure_ascii=False,
        )
        yield f"event: endpoint\ndata: {event_data}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")
