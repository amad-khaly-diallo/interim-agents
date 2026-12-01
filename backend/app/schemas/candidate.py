"""Pydantic schemas for the `candidates` resource."""

import re
import unicodedata
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, model_validator

from app.models.candidate import CandidateStatus

NON_NULLABLE_FIELDS = frozenset(
    {"first_name", "last_name", "email", "skills", "certifications", "cv_text", "status"}
)

CV_TEXT_MAX_LENGTH = 20_000
NAME_MAX_LENGTH = 100
PHONE_MAX_LENGTH = 30
TAG_MAX_ITEMS = 30
TAG_MAX_LENGTH = 80

# Characters that can hide text from a human reviewer while still being read by an LLM:
# zero-width (U+200B-U+200F), word joiner (U+2060), BOM (U+FEFF), bidi controls
# (U+202A-U+202E, U+2066-U+2069).
_INVISIBLE_RE = re.compile("[​-‏⁠﻿‪-‮⁦-⁩]")
_KEPT_CONTROLS = {"\n", "\t"}


def sanitize_text(value: Any) -> Any:
    """Remove invisible, bidi and control characters (except newline and tab).

    Non-string values are returned unchanged so that Pydantic reports the type error.
    """
    if not isinstance(value, str):
        return value
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = _INVISIBLE_RE.sub("", value)
    return "".join(ch for ch in value if ch in _KEPT_CONTROLS or unicodedata.category(ch) != "Cc")


# Sanitization runs *before* the length constraints, so they apply to the cleaned text.
CleanStr = Annotated[str, BeforeValidator(sanitize_text)]
Name = Annotated[CleanStr, Field(min_length=1, max_length=NAME_MAX_LENGTH)]
City = Annotated[CleanStr, Field(max_length=NAME_MAX_LENGTH)]
Phone = Annotated[CleanStr, Field(max_length=PHONE_MAX_LENGTH)]
Tag = Annotated[CleanStr, Field(min_length=1, max_length=TAG_MAX_LENGTH)]
TagList = Annotated[list[Tag], Field(max_length=TAG_MAX_ITEMS)]
CvText = Annotated[CleanStr, Field(max_length=CV_TEXT_MAX_LENGTH)]


class CandidateCreate(BaseModel):
    first_name: Name
    last_name: Name
    email: EmailStr
    phone: Phone | None = None
    city: City | None = None
    skills: TagList = Field(default_factory=list)
    certifications: TagList = Field(default_factory=list)
    availability: date | None = None
    cv_text: CvText = ""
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
        # Omitting a field leaves it unchanged; sending `null` explicitly is only
        # allowed for nullable columns (phone, city, availability).
        for name in NON_NULLABLE_FIELDS & self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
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
