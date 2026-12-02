"""Business logic for candidates. Routes stay thin and call these functions."""

from typing import Any

from sqlalchemy import any_, func, literal, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application
from app.models.candidate import Candidate, CandidateStatus
from app.schemas.candidate import CandidateCreate, CandidateProfile, CandidateUpdate
from app.services import erasure


class CandidateNotFoundError(Exception):
    """Raised when no candidate matches the requested id."""


class CandidateEmailTakenError(Exception):
    """Raised when another candidate already uses this email."""


class CandidateHasApplicationsError(Exception):
    """Raised when deleting a candidate that still has applications."""


def event_payload(candidate: Candidate) -> dict[str, Any]:
    """Also used by the portal service."""
    # Keep events light: no cv_text / contact details pushed to the dashboard stream.
    return {
        "id": candidate.id,
        "first_name": candidate.first_name,
        "last_name": candidate.last_name,
        "city": candidate.city,
        "status": candidate.status,
    }


def _email_taken(db: Session, email: str, exclude_id: int | None = None) -> bool:
    stmt = select(Candidate.id).where(func.lower(Candidate.email) == email.lower())
    if exclude_id is not None:
        stmt = stmt.where(Candidate.id != exclude_id)
    return db.scalar(stmt) is not None


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # race between the pre-check and the insert/update
        db.rollback()
        raise CandidateEmailTakenError from exc


def list_(
    db: Session,
    *,
    city: str | None = None,
    skill: str | None = None,
    status: CandidateStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Candidate]:
    stmt = select(Candidate)
    if city:
        stmt = stmt.where(func.lower(Candidate.city) == city.lower())
    if skill:
        stmt = stmt.where(literal(skill) == any_(Candidate.skills))
    if status:
        stmt = stmt.where(Candidate.status == status.value)
    stmt = stmt.order_by(Candidate.id).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, candidate_id: int) -> Candidate:
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise CandidateNotFoundError
    return candidate


def build(
    db: Session, data: CandidateProfile, *, status: CandidateStatus = CandidateStatus.NEW
) -> Candidate:
    """Check the email and add the candidate to the session (no commit)."""
    if _email_taken(db, data.email):
        raise CandidateEmailTakenError
    values = data.model_dump(include=set(CandidateProfile.model_fields))
    values["email"] = data.email.lower()
    values["status"] = status.value
    candidate = Candidate(**values)
    db.add(candidate)
    return candidate


def create(db: Session, data: CandidateCreate) -> Candidate:
    candidate = build(db, data, status=data.status)
    _commit(db)
    db.refresh(candidate)
    events.publish("candidates.created", event_payload(candidate))
    return candidate


def update(db: Session, candidate_id: int, data: CandidateUpdate) -> Candidate:
    candidate = get(db, candidate_id)
    changes = data.model_dump(exclude_unset=True)
    if "email" in changes and _email_taken(db, changes["email"], exclude_id=candidate_id):
        raise CandidateEmailTakenError
    if "email" in changes:
        changes["email"] = changes["email"].lower()
    if "status" in changes:
        changes["status"] = CandidateStatus(changes["status"]).value
    for field, value in changes.items():
        setattr(candidate, field, value)
    _commit(db)
    db.refresh(candidate)
    events.publish("candidates.updated", {**event_payload(candidate), "changed": sorted(changes)})
    return candidate


def delete(db: Session, candidate_id: int) -> None:
    candidate = get(db, candidate_id)
    has_applications = db.scalar(
        select(Application.id).where(Application.candidate_id == candidate_id).limit(1)
    )
    if has_applications is not None:
        raise CandidateHasApplicationsError
    failed_approvals = erasure.anonymize_candidate_traces(db, candidate_id)
    db.delete(candidate)
    try:
        db.commit()
    except IntegrityError as exc:  # an application was created between the check and the delete
        db.rollback()
        raise CandidateHasApplicationsError from exc
    # Right to erasure: purge earlier events about this candidate (names, city...) from the
    # in-memory history, then announce the deletion with the id only.
    events.forget(
        lambda event: event.type.startswith("candidates.") and event.data.get("id") == candidate_id
    )
    erasure.purge_events(candidate_id)
    events.publish("candidates.deleted", {"id": candidate_id})
    for approval in failed_approvals:
        events.publish(
            "approvals.failed",
            {
                "id": approval.id,
                "agent": approval.agent,
                "action_type": approval.action_type,
                "status": approval.status,
                "summary": approval.summary,
                "candidate_ids": [],
            },
        )
