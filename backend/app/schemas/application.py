"""Pydantic schemas for the `applications` resource."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.application import ApplicationStatus
from app.schemas.common import CleanStr, reject_explicit_nulls

SCORE_EXPLANATION_MAX_LENGTH = 5_000
CREATED_BY_MAX_LENGTH = 50
# "human" or "agent:<name>" (lowercase). Will be derived from the authenticated identity later.
CREATED_BY_PATTERN = r"^(human|agent:[a-z][a-z0-9_-]*)$"

NON_NULLABLE_FIELDS = frozenset({"status"})

Score = Annotated[int, Field(ge=0, le=100)]
ScoreExplanation = Annotated[CleanStr, Field(max_length=SCORE_EXPLANATION_MAX_LENGTH)]
CreatedBy = Annotated[
    CleanStr, Field(min_length=1, max_length=CREATED_BY_MAX_LENGTH, pattern=CREATED_BY_PATTERN)
]


class ApplicationCreate(BaseModel):
    candidate_id: int
    mission_id: int
    score: Score | None = None
    score_explanation: ScoreExplanation | None = None
    status: ApplicationStatus = ApplicationStatus.PENDING
    created_by: CreatedBy = "human"


class ApplicationUpdate(BaseModel):
    """Partial update. candidate_id, mission_id and created_by are immutable."""

    score: Score | None = None
    score_explanation: ScoreExplanation | None = None
    status: ApplicationStatus | None = None

    @model_validator(mode="after")
    def _reject_null_on_required(self) -> "ApplicationUpdate":
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        return self


class ApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    candidate_id: int
    mission_id: int
    score: int | None
    score_explanation: str | None
    status: ApplicationStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
