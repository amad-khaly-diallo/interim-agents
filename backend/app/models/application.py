"""Application model (table `applications`): a candidate applying to a mission."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ApplicationStatus(StrEnum):
    PENDING = "pending"
    SHORTLISTED = "shortlisted"
    REJECTED = "rejected"
    INTERVIEW = "interview"
    ACCEPTED = "accepted"


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in ApplicationStatus)


class Application(TimestampMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("candidate_id", "mission_id"),
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # No separate index: the (candidate_id, mission_id) unique constraint already covers it.
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"))
    mission_id: Mapped[int] = mapped_column(ForeignKey("missions.id"), index=True)
    score: Mapped[int | None]
    score_explanation: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20),
        default=ApplicationStatus.PENDING.value,
        server_default=ApplicationStatus.PENDING.value,
        index=True,
    )
    # "human" or "agent:<name>" (from the authenticated principal), or "portal" (public form).
    # Never client input.
    created_by: Mapped[str] = mapped_column(String(50), default="human", server_default="human")
    # A human opened interview booking on the candidate portal (null = not invited). Only written
    # by `applications.set_booking_invitation`, behind a human-only route.
    booking_invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    booking_invited_by: Mapped[str | None] = mapped_column(String(255))
    # An invitation is single-use: booking or rejecting clears the two columns above and keeps the
    # date of the last consumption here.
    booking_invitation_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
