"""Pydantic schemas for messages sent to a candidate (`/candidates/{id}/messages`)."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import CleanStr

MESSAGE_MAX_LENGTH = 1_000

MessageText = Annotated[CleanStr, Field(min_length=1, max_length=MESSAGE_MAX_LENGTH)]


class CandidateMessageCreate(BaseModel):
    text: MessageText


class CandidateMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    candidate_id: int
    text: str
    sent_by: str
    created_at: datetime
