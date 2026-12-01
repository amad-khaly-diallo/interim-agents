"""Candidate model (table `candidates`)."""

from datetime import date
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class CandidateStatus(StrEnum):
    NEW = "new"
    SCREENED = "screened"
    SHORTLISTED = "shortlisted"
    INTERVIEW = "interview"
    PLACED = "placed"
    REJECTED = "rejected"


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in CandidateStatus)


class Candidate(TimestampMixin, Base):
    __tablename__ = "candidates"
    __table_args__ = (CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(30))
    city: Mapped[str | None] = mapped_column(String(100), index=True)
    skills: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default="{}")
    certifications: Mapped[list[str]] = mapped_column(
        ARRAY(String), default=list, server_default="{}"
    )
    availability: Mapped[date | None] = mapped_column(Date)
    cv_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(
        String(20), default=CandidateStatus.NEW.value, server_default=CandidateStatus.NEW.value
    )
