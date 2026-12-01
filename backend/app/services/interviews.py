"""Business logic for interviews: booking a slot is a single transaction.

- create: locks the slot row (SELECT ... FOR UPDATE), refuses it if already booked, then marks
  the slot booked and moves the application to `interview`, all in one commit.
- cancel (PATCH status=cancelled) frees the slot; un-cancelling re-books it if still free.
- delete frees the slot if the interview was still holding it.
A partial unique index on interviews(slot_id) WHERE status <> 'cancelled' is the last line of
defense against double booking under concurrency.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application, ApplicationStatus
from app.models.interview import Interview, InterviewStatus
from app.models.slot import Slot
from app.schemas.interview import InterviewCreate, InterviewUpdate
from app.services import applications as applications_service
from app.services import slots as slots_service


class InterviewNotFoundError(Exception):
    """Raised when no interview matches the requested id."""


class InterviewReferenceNotFoundError(Exception):
    """Raised when the referenced application or slot does not exist (invalid input -> 422)."""

    def __init__(self, entity: str) -> None:
        super().__init__(f"{entity} not found")
        self.entity = entity


class SlotAlreadyBookedError(Exception):
    """Raised when the slot is already held by another interview."""


def _event_payload(interview: Interview) -> dict[str, Any]:
    return {
        "id": interview.id,
        "application_id": interview.application_id,
        "slot_id": interview.slot_id,
        "status": interview.status,
        "booked_via": interview.booked_via,
    }


def _lock_slot(db: Session, slot_id: int) -> Slot | None:
    return db.scalar(select(Slot).where(Slot.id == slot_id).with_for_update())


def _commit_booking(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # partial unique index on slot_id hit by a concurrent booking
        db.rollback()
        raise SlotAlreadyBookedError from exc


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


def create(db: Session, data: InterviewCreate) -> Interview:
    application = db.get(Application, data.application_id)
    if application is None:
        raise InterviewReferenceNotFoundError("Application")
    slot = _lock_slot(db, data.slot_id)
    if slot is None:
        raise InterviewReferenceNotFoundError("Slot")
    if slot.is_booked:
        db.rollback()  # release the row lock
        raise SlotAlreadyBookedError

    interview = Interview(
        application_id=application.id,
        slot_id=slot.id,
        status=InterviewStatus.SCHEDULED.value,
        booked_via=data.booked_via.value,
    )
    slot.is_booked = True
    application.status = ApplicationStatus.INTERVIEW.value
    db.add(interview)
    _commit_booking(db)
    for obj in (interview, slot, application):
        db.refresh(obj)

    events.publish("interviews.created", _event_payload(interview))
    events.publish("slots.updated", {**slots_service.event_payload(slot), "changed": ["is_booked"]})
    events.publish(
        "applications.updated",
        {**applications_service.event_payload(application), "changed": ["status"]},
    )
    return interview


def update(db: Session, interview_id: int, data: InterviewUpdate) -> Interview:
    interview = get(db, interview_id)
    changes = data.model_dump(exclude_unset=True)
    slot: Slot | None = None

    if "status" in changes:
        new_status = InterviewStatus(changes["status"]).value
        was_cancelled = interview.status == InterviewStatus.CANCELLED.value
        is_cancelled = new_status == InterviewStatus.CANCELLED.value
        if was_cancelled != is_cancelled:
            slot = _lock_slot(db, interview.slot_id)
            assert slot is not None  # FK guarantees it
            if is_cancelled:
                slot.is_booked = False  # cancellation frees the slot
            elif slot.is_booked:
                db.rollback()
                raise SlotAlreadyBookedError  # re-activating, but someone took the slot meanwhile
            else:
                slot.is_booked = True
        interview.status = new_status

    _commit_booking(db)
    db.refresh(interview)
    events.publish("interviews.updated", {**_event_payload(interview), "changed": sorted(changes)})
    if slot is not None:
        db.refresh(slot)
        events.publish(
            "slots.updated", {**slots_service.event_payload(slot), "changed": ["is_booked"]}
        )
    return interview


def delete(db: Session, interview_id: int) -> None:
    interview = get(db, interview_id)
    slot: Slot | None = None
    if interview.status != InterviewStatus.CANCELLED.value:
        slot = _lock_slot(db, interview.slot_id)
        if slot is not None:
            slot.is_booked = False
    db.delete(interview)
    db.commit()
    events.publish("interviews.deleted", {"id": interview_id})
    if slot is not None:
        db.refresh(slot)
        events.publish(
            "slots.updated", {**slots_service.event_payload(slot), "changed": ["is_booked"]}
        )
