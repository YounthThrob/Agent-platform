from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.confirmation import ConfirmationResponse
from app.services import operation_service

router = APIRouter(prefix="/v1/confirmations", tags=["confirmations"])


@router.post("/{confirm_token}/confirm", response_model=ConfirmationResponse)
def confirm_operation(
    confirm_token: str,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> ConfirmationResponse:
    return operation_service.confirm_by_token(
        db,
        ctx=ctx,
        confirm_token=confirm_token,
    )
