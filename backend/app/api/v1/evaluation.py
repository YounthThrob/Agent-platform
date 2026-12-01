from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.context import ExecutionContext, get_execution_context
from app.core.database import get_db
from app.schemas.evaluation import (
    EvalCaseCreate,
    EvalCaseFromAuditRequest,
    EvalCaseResponse,
    EvalRunRequest,
    EvalRunResponse,
    PlatformMetricsResponse,
)
from app.services import evaluation_service

router = APIRouter(prefix="/v1/eval", tags=["evaluation"])


@router.post("/cases", response_model=EvalCaseResponse, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: EvalCaseCreate,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> EvalCaseResponse:
    case = evaluation_service.create_eval_case(db, tenant_id=ctx.tenant_id, payload=payload)
    return EvalCaseResponse.model_validate(case)


@router.post("/cases/from-audit/{audit_id}", response_model=EvalCaseResponse, status_code=status.HTTP_201_CREATED)
def create_case_from_audit(
    audit_id: str,
    payload: EvalCaseFromAuditRequest | None = None,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> EvalCaseResponse:
    case = evaluation_service.create_eval_case_from_audit(
        db,
        tenant_id=ctx.tenant_id,
        audit_id=audit_id,
        payload=payload,
    )
    return EvalCaseResponse.model_validate(case)


@router.get("/cases", response_model=list[EvalCaseResponse])
def list_cases(
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> list[EvalCaseResponse]:
    items = evaluation_service.list_eval_cases(db, tenant_id=ctx.tenant_id)
    return [EvalCaseResponse.model_validate(item) for item in items]


@router.post("/runs", response_model=EvalRunResponse, status_code=status.HTTP_201_CREATED)
def run_replay(
    payload: EvalRunRequest | None = None,
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> EvalRunResponse:
    run = evaluation_service.run_deterministic_replay(
        db,
        tenant_id=ctx.tenant_id,
        payload=payload or EvalRunRequest(),
    )
    return EvalRunResponse.model_validate(run)


@router.get("/runs", response_model=list[EvalRunResponse])
def list_runs(
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> list[EvalRunResponse]:
    items = evaluation_service.list_eval_runs(db, tenant_id=ctx.tenant_id)
    return [EvalRunResponse.model_validate(item) for item in items]


@router.get("/metrics", response_model=PlatformMetricsResponse)
def get_metrics(
    ctx: ExecutionContext = Depends(get_execution_context),
    db: Session = Depends(get_db),
) -> PlatformMetricsResponse:
    return evaluation_service.compute_platform_metrics(db, tenant_id=ctx.tenant_id)
