"""Pydantic schemas for the `interviews` resource.

Rescheduling is not a PATCH: cancel the interview (which frees the slot) and create a new one.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.interview import BookedVia, InterviewStatus
from app.schemas.common import reject_explicit_nulls

NON_NULLABLE_FIELDS = frozenset({"status"})


class InterviewCreate(BaseModel):
    application_id: int
    slot_id: int
    booked_via: BookedVia = BookedVia.HUMAN


class InterviewUpdate(BaseModel):
    status: InterviewStatus | None = None

    @model_validator(mode="after")
    def _reject_null_on_required(self) -> "InterviewUpdate":
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        return self


class InterviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    slot_id: int
    status: InterviewStatus
    booked_via: BookedVia
    created_at: datetime
    updated_at: datetime
