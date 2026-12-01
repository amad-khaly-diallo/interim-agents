"""Slot model (table `slots`): an interview time slot offered by a recruiter."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Slot(TimestampMixin, Base):
    __tablename__ = "slots"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="times_ordered"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recruiter: Mapped[str] = mapped_column(String(100))
    # Managed by the interviews service only (booking / cancellation), never set by clients.
    is_booked: Mapped[bool] = mapped_column(default=False, server_default=false(), index=True)
