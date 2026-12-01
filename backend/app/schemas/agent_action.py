"""Pydantic schemas for the `agent_actions` journal (read-only)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.agent_action import AgentActionStatus


class AgentActionRead(BaseModel):
    """`input_json` / `output_json` are agent-controlled data: display them as plain text."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    agent: str
    tool: str
    method: str
    path: str
    input_json: dict[str, Any] | None
    output_json: Any | None
    status_code: int
    status: AgentActionStatus
    duration_ms: int
    tokens: int | None
    approval_id: int | None
    created_at: datetime
