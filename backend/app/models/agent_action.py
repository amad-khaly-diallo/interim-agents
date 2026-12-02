"""AgentAction model (table `agent_actions`): journal of every API call made by an agent."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AgentActionStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    PENDING_APPROVAL = "pending_approval"


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in AgentActionStatus)


class AgentAction(Base):
    """Append-only: written by `app.audit`, never updated except by a GDPR erasure."""

    __tablename__ = "agent_actions"
    __table_args__ = (CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Agent name, or "unknown" for a rejected credential (401).
    agent: Mapped[str] = mapped_column(String(50), index=True)
    # MCP tool name (X-Agent-Tool header) or "<METHOD> <route template>".
    tool: Mapped[str] = mapped_column(String(200))
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(500))
    input_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    output_json: Mapped[Any | None] = mapped_column(JSONB)
    status_code: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), index=True)
    duration_ms: Mapped[int]
    tokens: Mapped[int | None]
    approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("approvals.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
