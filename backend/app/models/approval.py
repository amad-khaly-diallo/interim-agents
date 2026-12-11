"""Approval model (table `approvals`): a sensitive agent action waiting for a human decision."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"  # approved, but the action could not be executed (e.g. slot taken)


class ApprovalActionType(StrEnum):
    BOOK_INTERVIEW = "book_interview"
    SEND_CANDIDATE_MESSAGE = "send_candidate_message"
    PROPOSE_CANDIDATES_TO_CLIENT = "propose_candidates_to_client"
    ACCEPT_APPLICATION = "accept_application"
    REJECT_APPLICATION = "reject_application"  # an agent's recommendation to reject
    ROBOT_ANNOUNCE = "robot_announce"  # free text spoken by the reception kiosk


SUMMARY_MAX_LENGTH = 500
DECISION_NOTE_MAX_LENGTH = 500

_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in ApprovalStatus)
_ACTION_VALUES = ", ".join(f"'{s.value}'" for s in ApprovalActionType)


class Approval(TimestampMixin, Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint(f"action_type IN ({_ACTION_VALUES})", name="action_type_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(50), index=True)
    action_type: Mapped[str] = mapped_column(String(50))
    # Validated ids / text needed to execute the action once approved.
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Built by the server from database rows, never copied from agent free text.
    summary: Mapped[str] = mapped_column(String(SUMMARY_MAX_LENGTH))
    status: Mapped[str] = mapped_column(
        String(20),
        default=ApprovalStatus.PENDING.value,
        server_default=ApprovalStatus.PENDING.value,
        index=True,
    )
    decided_by: Mapped[str | None] = mapped_column(String(255))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
