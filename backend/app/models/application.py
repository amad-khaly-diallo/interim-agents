"""Application model (table `applications`): a candidate applying to a mission."""

from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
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
    # "human" or "agent:<name>", derived from the authenticated principal (never client input).
    created_by: Mapped[str] = mapped_column(String(50), default="human", server_default="human")
