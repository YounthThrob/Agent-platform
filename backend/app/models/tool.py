from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class RiskLevel(str, Enum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


RISK_LEVEL_ORDER: dict[RiskLevel, int] = {
    RiskLevel.L0: 0,
    RiskLevel.L1: 1,
    RiskLevel.L2: 2,
    RiskLevel.L3: 3,
}


class ToolStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    DEPRECATED = "DEPRECATED"
    DISABLED = "DISABLED"


class ToolProtocol(str, Enum):
    HTTP_REST = "http_rest"
    MCP_STREAMABLE_HTTP = "mcp_streamable_http"
    MCP_SSE = "mcp_sse"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ToolDefinition(Base):
    __tablename__ = "tools"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_tools_name_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    input_schema: Mapped[dict] = mapped_column(JSON, nullable=False)
    output_schema: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    protocol: Mapped[str] = mapped_column(String(32), nullable=False, default=ToolProtocol.HTTP_REST.value)
    endpoint_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    risk_level: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    is_read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    supports_prepare: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_compensatable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=5000)
    owner_team: Mapped[str] = mapped_column(String(64), nullable=False, default="platform")
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ToolStatus.ACTIVE.value, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
