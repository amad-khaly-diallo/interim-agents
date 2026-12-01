"""Agent journal (read-only, humans only). Rows are written by `app.audit`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import require_human
from app.db import get_db
from app.models.agent_action import AgentActionStatus
from app.schemas.agent_action import AgentActionRead
from app.services import agent_actions as service

router = APIRouter(
    prefix="/agent-actions", tags=["agent-actions"], dependencies=[Depends(require_human)]
)

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Agent action not found"


@router.get("", response_model=list[AgentActionRead])
def list_agent_actions(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    agent: Annotated[str | None, Query(max_length=50)] = None,
    status_: Annotated[AgentActionStatus | None, Query(alias="status")] = None,
):
    """Most recent first."""
    return service.list_(db, agent=agent, status=status_, limit=limit, offset=offset)


@router.get("/{action_id}", response_model=AgentActionRead)
def get_agent_action(action_id: int, db: DbSession):
    try:
        return service.get(db, action_id)
    except service.AgentActionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
