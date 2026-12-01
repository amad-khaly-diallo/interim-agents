"""Client model (table `clients`): companies the agency staffs missions for."""

from enum import StrEnum

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Sector(StrEnum):
    """Business sectors of the agency (shared by clients and missions)."""

    AIRPORT = "airport"
    LOGISTICS = "logistics"
    HEALTHCARE = "healthcare"


SECTOR_VALUES = ", ".join(f"'{s.value}'" for s in Sector)


class Client(TimestampMixin, Base):
    __tablename__ = "clients"
    __table_args__ = (CheckConstraint(f"sector IN ({SECTOR_VALUES})", name="sector_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    sector: Mapped[str] = mapped_column(String(20), index=True)
    address: Mapped[str | None] = mapped_column(String(255))
    contact_name: Mapped[str | None] = mapped_column(String(150))
