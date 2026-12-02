"""Pydantic schemas of the public candidate portal.

Output schemas are written field by field, never derived from the internal `*Read` schemas: a new
internal column must not become public by accident (exact key sets are tested).
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.models.client import Sector
from app.schemas.candidate import CandidateProfile, CvText

WEBSITE_MAX_LENGTH = 500
DbId = Annotated[int, Field(ge=1, le=2**31 - 1)]  # PostgreSQL integer range


def _exactly_true(value: Any) -> Any:
    if value is not True:  # `Literal[True]` alone also accepts 1
        raise ValueError("consent must be true")
    return value


Consent = Annotated[Literal[True], BeforeValidator(_exactly_true)]


class PortalStage(StrEnum):
    """What the candidate sees; deliberately coarser than the internal status."""

    RECEIVED = "received"
    INVITED = "invited"
    BOOKED = "booked"
    CLOSED = "closed"


class PortalMissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    sector: Sector
    start_date: date
    end_date: date
    positions: int
    required_skills: list[str]


class PortalApplicationCreate(CandidateProfile):
    """Same limits and cleaning as `CandidateCreate` (shared base), without any status."""

    mission_id: DbId
    cv_text: Annotated[CvText, Field(min_length=1)]
    consent: Consent
    # Honeypot: hidden from humans by the form, filled by naive bots.
    website: Annotated[str, Field(max_length=WEBSITE_MAX_LENGTH)] | None = None


class PortalAccessCreated(BaseModel):
    """The only response ever containing the token."""

    access_token: str
    expires_at: datetime


class PortalApplicationMission(BaseModel):
    title: str
    start_date: date
    end_date: date


class PortalInterviewRead(BaseModel):
    starts_at: datetime
    ends_at: datetime


class PortalApplicationRead(BaseModel):
    first_name: str
    mission: PortalApplicationMission
    stage: PortalStage
    can_book: bool
    interview: PortalInterviewRead | None


class PortalSlotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    starts_at: datetime
    ends_at: datetime


class PortalInterviewCreate(BaseModel):
    slot_id: DbId
