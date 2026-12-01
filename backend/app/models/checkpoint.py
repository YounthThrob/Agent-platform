from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentCheckpoint(Base):
    __tablename__ = "agent_checkpoints"

    checkpoint_id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: f"ckpt_{uuid4().hex[:16]}")
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    state_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    waiting_operation_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    waiting_approval_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="SUSPENDED", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
