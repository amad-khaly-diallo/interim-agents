"""Business logic for applications. Routes stay thin and call these functions.

Status workflow (PATCH): see `ALLOWED_TRANSITIONS`.
- `interview` is only set by the interviews service (booking) and only left by cancelling
  the interview;
- `accepted` is only reachable from `interview`, and only by a human: an agent asking for it
  gets a pending approval instead (`app.services.approvals`), executed through `update` once
  a human approves it. `accepted` is final.

Events carry ids, status and score only: never the score explanation (it may quote the CV).
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application, ApplicationStatus
from app.models.candidate import Candidate
from app.models.interview import Interview, InterviewStatus
from app.models.mission import Mission
from app.schemas.application import ApplicationCreate, ApplicationUpdate
from app.services import erasure
from app.services.db_errors import FOREIGN_KEY_VIOLATION, sqlstate

S = ApplicationStatus
ALLOWED_TRANSITIONS: dict[ApplicationStatus, frozenset[ApplicationStatus]] = {
    S.PENDING: frozenset({S.SHORTLISTED, S.REJECTED}),
    S.SHORTLISTED: frozenset({S.REJECTED, S.PENDING}),
    S.REJECTED: frozenset({S.PENDING}),
    S.INTERVIEW: frozenset({S.ACCEPTED}),
    S.ACCEPTED: frozenset(),
}

# Statuses from which an interview can be booked (also used by the interviews service).
BOOKABLE_STATUSES = frozenset({S.PENDING.value, S.SHORTLISTED.value})

MSG_INTERVIEW_TARGET = "Status 'interview' is set by booking an interview (POST /interviews)"
MSG_ACCEPTED_TARGET = "Status 'accepted' requires an application in interview"
MSG_ACCEPTED_FINAL = "Application is accepted: its status can no longer change"
MSG_LEAVE_INTERVIEW = "Application is in interview: cancel the interview to change its status"


class ApplicationNotFoundError(Exception):
    """Raised when no application matches the requested id."""


class ApplicationReferenceNotFoundError(Exception):
    """Raised when the referenced candidate or mission does not exist (invalid input -> 422)."""

    def __init__(self, entity: str) -> None:
        super().__init__(f"{entity} not found")
        self.entity = entity


class ApplicationAlreadyExistsError(Exception):
    """Raised when the candidate already applied to this mission."""


class ApplicationHasInterviewsError(Exception):
    """Raised when deleting an application that still has interviews."""


class InvalidStatusTransitionError(Exception):
    """Raised when a status change is not allowed (-> 409, message is user-facing)."""


class BookingInvitationNotAllowedError(Exception):
    """Raised when inviting to book on an application that cannot be booked (-> 409)."""


class InvalidScoreError(Exception):
    """Raised when the update would leave a score without explanation (-> 422)."""


class ScoreAlreadySetError(Exception):
    """Raised when an agent tries to replace or clear an existing score (-> 409)."""


def event_payload(application: Application) -> dict[str, Any]:
    """Light payload (ids, status, score). Also used by the interviews service."""
    return {
        "id": application.id,
        "candidate_id": application.candidate_id,
        "mission_id": application.mission_id,
        "status": application.status,
        "score": application.score,
        "created_by": application.created_by,
    }


def check_transition(current: ApplicationStatus, target: ApplicationStatus) -> None:
    """Raise `InvalidStatusTransitionError` unless `current -> target` is allowed via PATCH."""
    if current == target:
        return
    if target == S.INTERVIEW:
        raise InvalidStatusTransitionError(MSG_INTERVIEW_TARGET)
    if target == S.ACCEPTED:
        if current != S.INTERVIEW:
            raise InvalidStatusTransitionError(MSG_ACCEPTED_TARGET)
        return
    if current == S.ACCEPTED:
        raise InvalidStatusTransitionError(MSG_ACCEPTED_FINAL)
    if current == S.INTERVIEW:
        raise InvalidStatusTransitionError(MSG_LEAVE_INTERVIEW)
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidStatusTransitionError(
            f"Status transition '{current.value}' -> '{target.value}' is not allowed"
        )


def list_(
    db: Session,
    *,
    mission_id: int | None = None,
    candidate_id: int | None = None,
    status: ApplicationStatus | None = None,
    min_score: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Application]:
    stmt = select(Application)
    if mission_id is not None:
        stmt = stmt.where(Application.mission_id == mission_id)
    if candidate_id is not None:
        stmt = stmt.where(Application.candidate_id == candidate_id)
    if status:
        stmt = stmt.where(Application.status == status.value)
    if min_score is not None:
        stmt = stmt.where(Application.score >= min_score)
    stmt = (
        stmt.order_by(Application.score.desc().nulls_last(), Application.id)
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt))


def get(db: Session, application_id: int, *, for_update: bool = False) -> Application:
    application = db.get(Application, application_id, with_for_update=for_update)
    if application is None:
        raise ApplicationNotFoundError
    return application


def create(db: Session, data: ApplicationCreate, *, created_by: str) -> Application:
    """`created_by` comes from the authenticated principal (`human` or `agent:<name>`)."""
    if db.get(Candidate, data.candidate_id) is None:
        raise ApplicationReferenceNotFoundError("Candidate")
    if db.get(Mission, data.mission_id) is None:
        raise ApplicationReferenceNotFoundError("Mission")
    duplicate = db.scalar(
        select(Application.id).where(
            Application.candidate_id == data.candidate_id,
            Application.mission_id == data.mission_id,
        )
    )
    if duplicate is not None:
        raise ApplicationAlreadyExistsError
    application = Application(**data.model_dump(), status=S.PENDING.value, created_by=created_by)
    db.add(application)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if sqlstate(exc) == FOREIGN_KEY_VIOLATION:  # candidate/mission deleted meanwhile
            raise ApplicationReferenceNotFoundError("Candidate or mission") from exc
        raise ApplicationAlreadyExistsError from exc  # concurrent duplicate insert
    db.refresh(application)
    events.publish("applications.created", event_payload(application))
    return application


def update(
    db: Session, application_id: int, data: ApplicationUpdate, *, may_replace_score: bool = True
) -> Application:
    """`may_replace_score=False` for agents: a trapped CV must not rewrite other people's scores."""
    application = get(db, application_id, for_update=True)
    changes = data.model_dump(exclude_unset=True)

    touches_score = not changes.keys().isdisjoint({"score", "score_explanation"})
    if touches_score and application.score is not None and not may_replace_score:
        db.rollback()  # release the row lock
        raise ScoreAlreadySetError

    if "status" in changes:
        target = S(changes["status"])
        try:
            check_transition(S(application.status), target)
        except InvalidStatusTransitionError:
            db.rollback()  # release the row lock
            raise
        changes["status"] = target.value

    if "score" in changes and changes["score"] is None:
        changes["score_explanation"] = None  # clearing the score clears its explanation
    score = changes.get("score", application.score)
    explanation = changes.get("score_explanation", application.score_explanation)
    if (score is None) != (explanation is None):
        db.rollback()
        raise InvalidScoreError(
            "score_explanation is required when a score is given"
            if score is not None
            else "score_explanation cannot be given without a score"
        )

    for field, value in changes.items():
        setattr(application, field, value)
    changed = sorted(changes)
    if changes.get("status") == S.REJECTED.value and consume_invitation(application):
        changed = sorted([*changed, *INVITATION_FIELDS])
    db.commit()
    db.refresh(application)
    events.publish("applications.updated", {**event_payload(application), "changed": changed})
    return application


INVITATION_FIELDS = ["booking_invitation_used_at", "booking_invited_at", "booking_invited_by"]


def consume_invitation(application: Application) -> bool:
    """Single use: clear an active invitation and remember when (no commit, row locked).

    Called when an interview is booked (by anyone) and when the application is rejected, so that
    cancelling the interview or reopening the application never reopens booking by itself.
    """
    if application.booking_invited_at is None:
        return False
    application.booking_invited_at = None
    application.booking_invited_by = None
    application.booking_invitation_used_at = datetime.now(UTC)
    return True


def _publish_invitation(application: Application) -> None:
    changed = ["booking_invited_at", "booking_invited_by"]
    events.publish("applications.updated", {**event_payload(application), "changed": changed})


def set_booking_invitation(db: Session, application_id: int, *, invited_by: str) -> Application:
    """Let the candidate book an interview on the portal. Called by a human-only route.

    Idempotent: inviting again keeps the first date and author, without a new event.
    """
    application = get(db, application_id, for_update=True)
    scheduled = db.scalar(
        select(Interview.id).where(
            Interview.application_id == application_id,
            Interview.status == InterviewStatus.SCHEDULED.value,
        )
    )
    if application.status not in BOOKABLE_STATUSES or scheduled is not None:
        db.rollback()  # release the row lock
        raise BookingInvitationNotAllowedError
    if application.booking_invited_at is not None:
        db.rollback()
        return get(db, application_id)
    application.booking_invited_at = datetime.now(UTC)
    application.booking_invited_by = invited_by
    db.commit()
    db.refresh(application)
    _publish_invitation(application)
    return application


def clear_booking_invitation(db: Session, application_id: int) -> None:
    """Withdraw the invitation (idempotent). An interview already booked is not cancelled."""
    application = get(db, application_id, for_update=True)
    if application.booking_invited_at is None:
        db.rollback()
        return
    application.booking_invited_at = None
    application.booking_invited_by = None
    db.commit()
    db.refresh(application)
    _publish_invitation(application)


def delete(db: Session, application_id: int) -> None:
    application = get(db, application_id)
    has_interviews = db.scalar(
        select(Interview.id).where(Interview.application_id == application_id).limit(1)
    )
    if has_interviews is not None:
        raise ApplicationHasInterviewsError
    # Now, not when the candidate is deleted: the link application -> candidate is lost after this.
    erasure.anonymize_application_traces(db, application_id)
    db.delete(application)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApplicationHasInterviewsError from exc
    events.publish("applications.deleted", {"id": application_id})
