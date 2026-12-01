"""Mission model (table `missions`): a staffing need of a client."""

from datetime import date
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.client import SECTOR_VALUES


class MissionStatus(StrEnum):
    DRAFT = "draft"
    OPEN = "open"
    FILLED = "filled"
    CLOSED = "closed"


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in MissionStatus)


class Mission(TimestampMixin, Base):
    __tablename__ = "missions"
    __table_args__ = (
        CheckConstraint(f"sector IN ({SECTOR_VALUES})", name="sector_valid"),
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint("end_date >= start_date", name="dates_ordered"),
        CheckConstraint("positions >= 1", name="positions_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # No ON DELETE CASCADE: deleting a client with missions is refused (409) by the service.
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    sector: Mapped[str] = mapped_column(String(20), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    positions: Mapped[int]
    required_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String), default=list, server_default="{}"
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default=MissionStatus.OPEN.value,
        server_default=MissionStatus.OPEN.value,
        index=True,
    )
    # "human" or "agent:<name>", derived from the authenticated principal (never client input).
    # A title written by an agent is never quoted in approval summaries.
    created_by: Mapped[str] = mapped_column(String(50), default="human", server_default="human")
