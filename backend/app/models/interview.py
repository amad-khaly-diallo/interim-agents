"""Interview model (table `interviews`): an application booked on a slot."""

from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class InterviewStatus(StrEnum):
    SCHEDULED = "scheduled"
    DONE = "done"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class BookedVia(StrEnum):
    PORTAL = "portal"
    AGENT = "agent"
    HUMAN = "human"


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in InterviewStatus)
_BOOKED_VIA_VALUES = ", ".join(f"'{s.value}'" for s in BookedVia)


class Interview(TimestampMixin, Base):
    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint(f"booked_via IN ({_BOOKED_VIA_VALUES})", name="booked_via_valid"),
        # One slot = one interview. Partial unique index: a cancelled interview keeps its history
        # row but no longer holds the slot, so the freed slot can be booked again.
        Index(
            "uq_interviews_slot_id_active",
            "slot_id",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
        # At most one scheduled interview per application at a time.
        Index(
            "uq_interviews_application_id_scheduled",
            "application_id",
            unique=True,
            postgresql_where=text("status = 'scheduled'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("slots.id"), index=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default=InterviewStatus.SCHEDULED.value,
        server_default=InterviewStatus.SCHEDULED.value,
        index=True,
    )
    booked_via: Mapped[str] = mapped_column(String(10))
