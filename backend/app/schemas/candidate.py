"""Pydantic schemas for the `candidates` resource."""

from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.models.candidate import CandidateStatus
from app.schemas.common import (
    TAG_MAX_ITEMS,
    TAG_MAX_LENGTH,
    CleanStr,
    TagList,
    reject_explicit_nulls,
    sanitize_text,
)

# Re-exported for backward compatibility (tests and callers import them from here).
__all__ = [
    "CV_TEXT_MAX_LENGTH",
    "TAG_MAX_ITEMS",
    "TAG_MAX_LENGTH",
    "CandidateCreate",
    "CandidateProfile",
    "CandidateRead",
    "CandidateUpdate",
    "sanitize_text",
]

NON_NULLABLE_FIELDS = frozenset(
    {"first_name", "last_name", "email", "skills", "certifications", "cv_text", "status"}
)

CV_TEXT_MAX_LENGTH = 20_000
NAME_MAX_LENGTH = 100
PHONE_MAX_LENGTH = 30

Name = Annotated[CleanStr, Field(min_length=1, max_length=NAME_MAX_LENGTH)]
City = Annotated[CleanStr, Field(max_length=NAME_MAX_LENGTH)]
Phone = Annotated[CleanStr, Field(max_length=PHONE_MAX_LENGTH)]
CvText = Annotated[CleanStr, Field(max_length=CV_TEXT_MAX_LENGTH)]


class CandidateProfile(BaseModel):
    """What a person declares about themselves: shared by the API and the public portal."""

    first_name: Name
    last_name: Name
    email: EmailStr
    phone: Phone | None = None
    city: City | None = None
    skills: TagList = Field(default_factory=list)
    certifications: TagList = Field(default_factory=list)
    availability: date | None = None
    cv_text: CvText = ""


class CandidateCreate(CandidateProfile):
    status: CandidateStatus = CandidateStatus.NEW


class CandidateUpdate(BaseModel):
    """Partial update: only fields explicitly sent are applied."""

    first_name: Name | None = None
    last_name: Name | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    city: City | None = None
    skills: TagList | None = None
    certifications: TagList | None = None
    availability: date | None = None
    cv_text: CvText | None = None
    status: CandidateStatus | None = None

    @model_validator(mode="after")
    def _reject_null_on_required(self) -> "CandidateUpdate":
        # Nullable columns: phone, city, availability.
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        return self


class CandidateRead(BaseModel):
    """Output schema: mirrors the stored row as-is (input constraints are not re-applied)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    email: str
    phone: str | None
    city: str | None
    skills: list[str]
    certifications: list[str]
    availability: date | None
    cv_text: str
    status: CandidateStatus
    created_at: datetime
    updated_at: datetime
