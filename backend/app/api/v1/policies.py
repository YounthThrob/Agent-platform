from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.policy import PolicyCreateRequest, PolicyResponse
from app.services import policy_service

router = APIRouter(prefix="/v1/policies", tags=["policies"])


@router.post("", response_model=PolicyResponse, status_code=status.HTTP_201_CREATED)
def create_policy(payload: PolicyCreateRequest, db: Session = Depends(get_db)) -> PolicyResponse:
    rule = policy_service.create_policy(db, payload)
    return PolicyResponse.model_validate(rule)


@router.get("", response_model=list[PolicyResponse])
def list_policies(
    tenant_id: str | None = Query(default=None),
    role: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[PolicyResponse]:
    rules = policy_service.list_policies(db, tenant_id=tenant_id, role=role, enabled=enabled)
    return [PolicyResponse.model_validate(rule) for rule in rules]
