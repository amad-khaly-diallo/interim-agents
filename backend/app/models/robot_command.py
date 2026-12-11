"""RobotCommand model (table `robot_commands`): what the reception kiosk must say or do.

`text` is always composed by the server (`app.services.robot_commands`) from a validated
payload: an agent never chooses the sentence spoken by the kiosk, except for `announce`, which
needs a human approval when an agent asks for it.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RobotCommandType(StrEnum):
    GREET = "greet"
    ANNOUNCE = "announce"
    GUIDE = "guide"
    IDLE = "idle"


class RobotCommandStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"
    EXPIRED = "expired"  # never executed in time (see `robot_commands.PENDING_TTL`)


TEXT_MAX_LENGTH = 300

_COMMAND_VALUES = ", ".join(f"'{c.value}'" for c in RobotCommandType)
_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in RobotCommandStatus)


class RobotCommand(Base):
    __tablename__ = "robot_commands"
    __table_args__ = (
        CheckConstraint(f"command IN ({_COMMAND_VALUES})", name="command_valid"),
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        # Hourly quota per agent (`created_by`, `created_at`).
        Index("ix_robot_commands_created_by_created_at", "created_by", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    command: Mapped[str] = mapped_column(String(20))
    # Validated payload ({"name"}, {"destination"}, {"text"} or {}).
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Final sentence displayed / spoken, composed by the server ("" for `idle`).
    text: Mapped[str] = mapped_column(String(TEXT_MAX_LENGTH))
    status: Mapped[str] = mapped_column(
        String(20),
        default=RobotCommandStatus.PENDING.value,
        server_default=RobotCommandStatus.PENDING.value,
        index=True,
    )
    created_by: Mapped[str] = mapped_column(String(50))  # "human" or "agent:<name>"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the command results from an approved `robot_announce` approval.
    approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("approvals.id", ondelete="SET NULL"), index=True
    )
