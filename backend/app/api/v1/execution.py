from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.execution import ToolExecuteRequest, ToolExecutionResult
from app.services import gateway_service

router = APIRouter(prefix="/v1/tools", tags=["execution"])


@router.post("/execute", response_model=ToolExecutionResult)
def execute_tool(
    payload: ToolExecuteRequest,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> JSONResponse:
    http_status, result = gateway_service.execute_tool(db, ctx, payload)
    return JSONResponse(status_code=http_status, content=result.model_dump(mode="json"))
