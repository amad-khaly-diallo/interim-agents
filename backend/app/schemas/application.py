"""Pydantic schemas for the `applications` resource.

- A score always comes with a non-empty explanation (auditability of the agent's scoring).
- Creation is always `pending`; status changes go through PATCH and the transition table of
  `app.services.applications`.
"""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.application import ApplicationStatus
from app.schemas.common import CleanStr, reject_explicit_nulls

SCORE_EXPLANATION_MAX_LENGTH = 1_500
CREATED_BY_MAX_LENGTH = 50
# "human" or "agent:<name>" (lowercase). Will be derived from the authenticated identity later.
CREATED_BY_PATTERN = r"^(human|agent:[a-z][a-z0-9_-]*)$"

NON_NULLABLE_FIELDS = frozenset({"status"})
EXPLANATION_REQUIRED = "score_explanation is required when a score is given"
SCORE_REQUIRED = "score_explanation cannot be given without a score"

Score = Annotated[int, Field(ge=0, le=100)]
ScoreExplanation = Annotated[CleanStr, Field(min_length=1, max_length=SCORE_EXPLANATION_MAX_LENGTH)]
CreatedBy = Annotated[
    CleanStr, Field(min_length=1, max_length=CREATED_BY_MAX_LENGTH, pattern=CREATED_BY_PATTERN)
]


class ApplicationCreate(BaseModel):
    candidate_id: int
    mission_id: int
    score: Score | None = None
    score_explanation: ScoreExplanation | None = None
    created_by: CreatedBy = "human"

    @model_validator(mode="after")
    def _explanation_with_score(self) -> "ApplicationCreate":
        if self.score is not None and self.score_explanation is None:
            raise ValueError(EXPLANATION_REQUIRED)
        if self.score is None and self.score_explanation is not None:
            raise ValueError(SCORE_REQUIRED)
        return self


class ApplicationUpdate(BaseModel):
    """Partial update. candidate_id, mission_id and created_by are immutable.

    Setting a score requires an explanation in the same request. Clearing the score (`null`)
    also clears the explanation (done by the service).
    """

    score: Score | None = None
    score_explanation: ScoreExplanation | None = None
    status: ApplicationStatus | None = None

    @model_validator(mode="after")
    def _check(self) -> "ApplicationUpdate":
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        if self.score is not None and self.score_explanation is None:
            raise ValueError(EXPLANATION_REQUIRED)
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
