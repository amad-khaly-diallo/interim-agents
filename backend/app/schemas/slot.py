"""Pydantic schemas for the `slots` resource.

`is_booked` is read-only: it is driven by the interviews service (booking / cancellation).
"""

from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import CleanStr, reject_explicit_nulls

RECRUITER_MAX_LENGTH = 100

NON_NULLABLE_FIELDS = frozenset({"starts_at", "ends_at", "recruiter"})

Recruiter = Annotated[CleanStr, Field(min_length=1, max_length=RECRUITER_MAX_LENGTH)]


class SlotCreate(BaseModel):
    # AwareDatetime: a naive datetime is ambiguous (which timezone?) and is rejected with 422.
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    recruiter: Recruiter

    @model_validator(mode="after")
    def _check_times(self) -> "SlotCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class SlotUpdate(BaseModel):
    """Partial update. Time ordering is checked by the service against the stored values."""

    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    recruiter: Recruiter | None = None

    @model_validator(mode="after")
    def _reject_null_on_required(self) -> "SlotUpdate":
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        return self


class SlotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    starts_at: datetime
    ends_at: datetime
    recruiter: str
    is_booked: bool
    created_at: datetime
    updated_at: datetime
