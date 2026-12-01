"""Pydantic schemas for the `approvals` resource (human validation queue)."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.approval import DECISION_NOTE_MAX_LENGTH, ApprovalActionType, ApprovalStatus
from app.schemas.common import CleanStr

DecisionNote = Annotated[CleanStr, Field(max_length=DECISION_NOTE_MAX_LENGTH)]


class ApprovalDecision(BaseModel):
    """Body of `POST /approvals/{id}/approve|reject` (optional)."""

    note: DecisionNote | None = None


class ApprovalPending(BaseModel):
    """Answer (202 Accepted) to an agent whose action now waits for a human decision."""

    approval_id: int
    status: Literal["pending"] = "pending"


class ApprovalRead(BaseModel):
    """`payload_json` may contain agent-written text (a message): display it as plain text."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    agent: str
    action_type: ApprovalActionType
    payload_json: dict[str, Any]
    summary: str
    status: ApprovalStatus
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None
    result_json: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
