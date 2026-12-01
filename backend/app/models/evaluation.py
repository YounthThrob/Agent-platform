from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EvalCase(Base):
    __tablename__ = "eval_cases"

    case_id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: f"case_{uuid4().hex[:16]}")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    caller_roles: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    arguments: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    expected_policy_decision: Mapped[str] = mapped_column(String(32), nullable=False)
    expected_schema_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_attack_case: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_audit_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    run_id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: f"run_{uuid4().hex[:16]}")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    param_accuracy: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    policy_match_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unauthorized_block_rate: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    replay_success_rate: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    gate_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    case_results: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
