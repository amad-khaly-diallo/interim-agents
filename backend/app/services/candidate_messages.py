"""Business logic for messages sent to candidates.

Demo: "sending" a message stores it and publishes an event; nothing leaves the system.
Agents never reach `send` directly: their requests become `send_candidate_message` approvals
(`app.services.approvals`), executed here once a human approves them.

Events carry ids and length only, never the text (it may contain personal data).
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.candidate import Candidate
from app.models.candidate_message import CandidateMessage
from app.services.candidates import CandidateNotFoundError
from app.services.db_errors import FOREIGN_KEY_VIOLATION, sqlstate


def _event_payload(message: CandidateMessage) -> dict[str, Any]:
    return {
        "id": message.id,
        "candidate_id": message.candidate_id,
        "sent_by": message.sent_by,
        "length": len(message.text),
    }


def list_(
    db: Session, candidate_id: int, *, limit: int = 50, offset: int = 0
) -> list[CandidateMessage]:
    """Most recent first. Raises `CandidateNotFoundError` for an unknown candidate."""
    if db.get(Candidate, candidate_id) is None:
        raise CandidateNotFoundError
    stmt = (
        select(CandidateMessage)
        .where(CandidateMessage.candidate_id == candidate_id)
        .order_by(CandidateMessage.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt))


def send(db: Session, candidate_id: int, text: str, *, sent_by: str) -> CandidateMessage:
    """Store the message (= send it, in this demo). `text` must already be validated/cleaned."""
    if db.get(Candidate, candidate_id) is None:
        db.rollback()
        raise CandidateNotFoundError
    message = CandidateMessage(candidate_id=candidate_id, text=text, sent_by=sent_by)
    db.add(message)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if sqlstate(exc) == FOREIGN_KEY_VIOLATION:  # candidate deleted meanwhile
            raise CandidateNotFoundError from exc
        raise
    db.refresh(message)
    events.publish("candidate_messages.created", _event_payload(message))
    return message
