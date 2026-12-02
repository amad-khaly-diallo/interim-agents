"""Business logic for interviews: booking a slot is a single transaction.

Locks are always taken in the same order (application, then slot) to avoid deadlocks.
- create: locks the application (must be `pending` or `shortlisted`, without another scheduled
  interview) and the slot (must be free), then marks the slot booked and moves the
  application to `interview` and consumes the booking invitation, all in one commit.
- status workflow: see `ALLOWED_TRANSITIONS`. Cancelling a scheduled interview frees the slot
  and puts the application back to `shortlisted`; a cancelled interview is final (book a new
  one instead).
- delete: same side effects as a cancellation if the interview was still scheduled.
Two partial unique indexes back these rules under concurrency:
`uq_interviews_slot_id_active` (one non-cancelled interview per slot) and
`uq_interviews_application_id_scheduled` (one scheduled interview per application).
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application, ApplicationStatus
from app.models.interview import BookedVia, Interview, InterviewStatus
from app.models.slot import Slot
from app.schemas.interview import InterviewCreate, InterviewUpdate
from app.services import applications as applications_service
from app.services import erasure
from app.services import slots as slots_service
from app.services.db_errors import FOREIGN_KEY_VIOLATION, constraint_name, sqlstate

SLOT_CONSTRAINT = "uq_interviews_slot_id_active"
APPLICATION_CONSTRAINT = "uq_interviews_application_id_scheduled"

BOOKABLE_STATUSES = applications_service.BOOKABLE_STATUSES

IS = InterviewStatus
ALLOWED_TRANSITIONS: dict[InterviewStatus, frozenset[InterviewStatus]] = {
    IS.SCHEDULED: frozenset({IS.DONE, IS.NO_SHOW, IS.CANCELLED}),
    IS.DONE: frozenset({IS.NO_SHOW}),  # correction of the outcome
    IS.NO_SHOW: frozenset({IS.DONE}),
    IS.CANCELLED: frozenset(),
}


class InterviewNotFoundError(Exception):
    """Raised when no interview matches the requested id."""


class InterviewReferenceNotFoundError(Exception):
    """Raised when the referenced application or slot does not exist (invalid input -> 422)."""

    def __init__(self, entity: str) -> None:
        super().__init__(f"{entity} not found")
        self.entity = entity


class SlotAlreadyBookedError(Exception):
    """Raised when the slot is already held by another interview."""


class ApplicationNotBookableError(Exception):
    """Raised when the application status does not allow booking an interview."""


class ApplicationAlreadyScheduledError(Exception):
    """Raised when the application already has a scheduled interview."""


class InvalidInterviewTransitionError(Exception):
    """Raised when an interview status change is not allowed (-> 409)."""


class InterviewConflictError(Exception):
    """Any other integrity conflict (-> 409, generic message)."""


def _event_payload(db: Session, interview: Interview) -> dict[str, Any]:
    """Includes the candidate id so that a GDPR erasure can purge these events."""
    application = db.get(Application, interview.application_id)
    return {
        "id": interview.id,
        "candidate_id": application.candidate_id if application else None,
        "application_id": interview.application_id,
        "slot_id": interview.slot_id,
        "status": interview.status,
        "booked_via": interview.booked_via,
    }


def _lock(db: Session, model: type[Application] | type[Slot], row_id: int) -> Any:
    # populate_existing: a row already loaded by this session would otherwise keep the values it
    # had before we waited for the lock.
    return db.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _commit(db: Session) -> None:
    """Commit, translating a constraint violation into the matching business error."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        name = constraint_name(exc)
        if name == SLOT_CONSTRAINT:
            raise SlotAlreadyBookedError from exc
        if name == APPLICATION_CONSTRAINT:
            raise ApplicationAlreadyScheduledError from exc
        if sqlstate(exc) == FOREIGN_KEY_VIOLATION:
            raise InterviewReferenceNotFoundError("Application or slot") from exc
        raise InterviewConflictError from exc


def _publish_side_effects(
    slot: Slot | None, application: Application | None, *, invitation_used: bool = False
) -> None:
    if slot is not None:
        events.publish(
            "slots.updated", {**slots_service.event_payload(slot), "changed": ["is_booked"]}
        )
    if application is not None:
        changed = ["status"]
        if invitation_used:
            changed = [*applications_service.INVITATION_FIELDS, "status"]
        events.publish(
            "applications.updated",
            {**applications_service.event_payload(application), "changed": changed},
        )


def _release(db: Session, interview: Interview) -> tuple[Slot | None, Application | None]:
    """Free the slot and put the application back to `shortlisted` (scheduled interview)."""
    application = _lock(db, Application, interview.application_id)
    slot = _lock(db, Slot, interview.slot_id)
    if slot is not None:
        slot.is_booked = False
    if application is not None and application.status == ApplicationStatus.INTERVIEW.value:
        application.status = ApplicationStatus.SHORTLISTED.value
    else:
        application = None  # unchanged: no event
    return slot, application


def list_(
    db: Session,
    *,
    application_id: int | None = None,
    status: InterviewStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Interview]:
    stmt = select(Interview)
    if application_id is not None:
        stmt = stmt.where(Interview.application_id == application_id)
    if status:
        stmt = stmt.where(Interview.status == status.value)
    stmt = stmt.order_by(Interview.id).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, interview_id: int) -> Interview:
    interview = db.get(Interview, interview_id)
    if interview is None:
        raise InterviewNotFoundError
    return interview


def _get_row(db: Session, model: type[Application] | type[Slot], row_id: int, lock: bool) -> Any:
    return _lock(db, model, row_id) if lock else db.get(model, row_id)


def check_bookable(db: Session, data: InterviewCreate, *, lock: bool = False) -> tuple[Any, Any]:
    """Validate a booking request; return (application, slot) or raise the business error.

    `lock=True` (actual booking) takes the row locks, application first. `lock=False` is the
    pre-check done before creating an approval: the booking itself re-checks everything.
    The transaction is rolled back before raising (releases the locks).
    """
    application: Application | None = _get_row(db, Application, data.application_id, lock)
    if application is None:
        db.rollback()
        raise InterviewReferenceNotFoundError("Application")
    if application.status not in BOOKABLE_STATUSES:
        db.rollback()
        raise ApplicationNotBookableError
    already_scheduled = db.scalar(
        select(Interview.id).where(
            Interview.application_id == application.id,
            Interview.status == InterviewStatus.SCHEDULED.value,
        )
    )
    if already_scheduled is not None:
        db.rollback()
        raise ApplicationAlreadyScheduledError
    slot: Slot | None = _get_row(db, Slot, data.slot_id, lock)
    if slot is None:
        db.rollback()
        raise InterviewReferenceNotFoundError("Slot")
    if slot.is_booked:
        db.rollback()
        raise SlotAlreadyBookedError
    return application, slot


def create(
    db: Session,
    data: InterviewCreate,
    *,
    booked_via: BookedVia,
    check: Callable[[Application, Slot], None] | None = None,
) -> Interview:
    """`booked_via` comes from the caller: `human`, `agent` (approved request) or `portal`.

    `check`: extra rules of the caller, run with both rows locked; whatever it raises cancels
    the booking.
    """
    application, slot = check_bookable(db, data, lock=True)
    if check is not None:
        try:
            check(application, slot)
        except Exception:
            db.rollback()  # release the row locks
            raise

    interview = Interview(
        application_id=application.id,
        slot_id=slot.id,
        status=InterviewStatus.SCHEDULED.value,
        booked_via=booked_via.value,
    )
    slot.is_booked = True
    application.status = ApplicationStatus.INTERVIEW.value
    invitation_used = applications_service.consume_invitation(application)
    db.add(interview)
    _commit(db)
    for obj in (interview, slot, application):
        db.refresh(obj)

    events.publish("interviews.created", _event_payload(db, interview))
    _publish_side_effects(slot, application, invitation_used=invitation_used)
    return interview


def update(db: Session, interview_id: int, data: InterviewUpdate) -> Interview:
    interview = get(db, interview_id)
    changes = data.model_dump(exclude_unset=True)
    slot: Slot | None = None
    application: Application | None = None

    if "status" in changes:
        current, target = InterviewStatus(interview.status), InterviewStatus(changes["status"])
        if current != target and target not in ALLOWED_TRANSITIONS[current]:
            raise InvalidInterviewTransitionError(
                f"Interview status transition '{current.value}' -> '{target.value}' is not allowed"
            )
        if current == IS.SCHEDULED and target == IS.CANCELLED:
            slot, application = _release(db, interview)
        interview.status = target.value

    _commit(db)
    db.refresh(interview)
    events.publish(
        "interviews.updated", {**_event_payload(db, interview), "changed": sorted(changes)}
    )
    for obj in (slot, application):
        if obj is not None:
            db.refresh(obj)
    _publish_side_effects(slot, application)
    return interview


def delete(db: Session, interview_id: int) -> None:
    interview = get(db, interview_id)
    slot: Slot | None = None
    application: Application | None = None
    if interview.status == InterviewStatus.SCHEDULED.value:
        slot, application = _release(db, interview)
    erasure.anonymize_interview_traces(db, interview_id)
    db.delete(interview)
    _commit(db)
    events.publish("interviews.deleted", {"id": interview_id})
    for obj in (slot, application):
        if obj is not None:
            db.refresh(obj)
    _publish_side_effects(slot, application)
