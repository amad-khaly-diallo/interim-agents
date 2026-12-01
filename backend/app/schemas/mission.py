"""Pydantic schemas for the `missions` resource."""

from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.models.client import Sector
from app.models.mission import MissionStatus
from app.schemas.common import CleanStr, TagList, reject_explicit_nulls

TITLE_MAX_LENGTH = 150
POSITIONS_MAX = 1000  # sanity bound for an interim mission

NON_NULLABLE_FIELDS = frozenset(
    {
        "client_id",
        "title",
        "sector",
        "start_date",
        "end_date",
        "positions",
        "required_skills",
        "status",
    }
)

Title = Annotated[CleanStr, Field(min_length=1, max_length=TITLE_MAX_LENGTH)]
Positions = Annotated[int, Field(ge=1, le=POSITIONS_MAX)]


class MissionCreate(BaseModel):
    client_id: int
    title: Title
    sector: Sector
    start_date: date
    end_date: date
    positions: Positions = 1
    required_skills: TagList = Field(default_factory=list)
    status: MissionStatus = MissionStatus.OPEN

    @model_validator(mode="after")
    def _check_dates(self) -> "MissionCreate":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class MissionUpdate(BaseModel):
    """Partial update. Date ordering is checked by the service against the stored values."""

    client_id: int | None = None
    title: Title | None = None
    sector: Sector | None = None
    start_date: date | None = None
    end_date: date | None = None
    positions: Positions | None = None
    required_skills: TagList | None = None
    status: MissionStatus | None = None

    @model_validator(mode="after")
    def _reject_null_on_required(self) -> "MissionUpdate":
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        return self


class MissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    title: str
    sector: Sector
    start_date: date
    end_date: date
    positions: int
    required_skills: list[str]
    status: MissionStatus
    created_by: str
    created_at: datetime
    updated_at: datetime


PROPOSAL_MAX_CANDIDATES = 10


def _dedupe_ids(ids: list[int]) -> list[int]:
    return list(dict.fromkeys(ids))


class MissionProposalCreate(BaseModel):
    """`POST /missions/{id}/proposals`: candidates to propose to the mission's client."""

    candidate_ids: Annotated[
        list[Annotated[int, Field(ge=1)]],
        Field(min_length=1, max_length=PROPOSAL_MAX_CANDIDATES),
        AfterValidator(_dedupe_ids),
    ]


class ProposalOutcome(BaseModel):
    candidate_id: int
    # created | shortlisted | unchanged | candidate_not_found
    outcome: str
    application_id: int | None = None
    status: str | None = None


class MissionProposalResult(BaseModel):
    mission_id: int
    applications: list[ProposalOutcome]
