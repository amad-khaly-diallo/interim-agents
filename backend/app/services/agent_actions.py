"""Read access to the agent journal. Writing is done by `app.audit` (middleware)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent_action import AgentAction, AgentActionStatus


class AgentActionNotFoundError(Exception):
    """Raised when no agent action matches the requested id."""


def list_(
    db: Session,
    *,
    agent: str | None = None,
    status: AgentActionStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AgentAction]:
    stmt = select(AgentAction)
    if agent:
        stmt = stmt.where(AgentAction.agent == agent)
    if status:
        stmt = stmt.where(AgentAction.status == status.value)
    stmt = stmt.order_by(AgentAction.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, action_id: int) -> AgentAction:
    action = db.get(AgentAction, action_id)
    if action is None:
        raise AgentActionNotFoundError
    return action
