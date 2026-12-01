"""Business logic for interview slots. Routes stay thin and call these functions.

`is_booked` is only changed by the interviews service (booking / cancellation).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.interview import Interview
from app.models.slot import Slot
from app.schemas.slot import SlotCreate, SlotUpdate


class SlotNotFoundError(Exception):
    """Raised when no slot matches the requested id."""


class InvalidSlotTimesError(Exception):
    """Raised when, after a partial update, ends_at would not be after starts_at."""


class SlotBookedError(Exception):
    """Raised when deleting or moving a booked slot."""


class SlotHasInterviewsError(Exception):
    """Raised when deleting a free slot still referenced by (cancelled) interviews."""


def event_payload(slot: Slot) -> dict[str, Any]:
    """Light payload. Also used by the interviews service."""
    return {
        "id": slot.id,
        "starts_at": slot.starts_at.isoformat(),
        "ends_at": slot.ends_at.isoformat(),
        "recruiter": slot.recruiter,
        "is_booked": slot.is_booked,
    }


def list_(
    db: Session,
    *,
    from_: datetime | None = None,
    to: datetime | None = None,
    free_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[Slot]:
    stmt = select(Slot)
    if from_ is not None:
        stmt = stmt.where(Slot.starts_at >= from_)
    if to is not None:
        stmt = stmt.where(Slot.ends_at <= to)
    if free_only:
        stmt = stmt.where(Slot.is_booked.is_(False))
    stmt = stmt.order_by(Slot.starts_at, Slot.id).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, slot_id: int, *, for_update: bool = False) -> Slot:
    # for_update: SELECT ... FOR UPDATE, so that is_booked cannot change (concurrent booking)
    # between our check and our write.
    slot = db.get(Slot, slot_id, with_for_update=for_update)
    if slot is None:
        raise SlotNotFoundError
    return slot


def create(db: Session, data: SlotCreate) -> Slot:
    slot = Slot(**data.model_dump(), is_booked=False)
    db.add(slot)
    db.commit()
    db.refresh(slot)
    events.publish("slots.created", event_payload(slot))
    return slot


def update(db: Session, slot_id: int, data: SlotUpdate) -> Slot:
    slot = get(db, slot_id, for_update=True)
    changes = data.model_dump(exclude_unset=True)
    starts_at = changes.get("starts_at", slot.starts_at)
    ends_at = changes.get("ends_at", slot.ends_at)
    if ends_at <= starts_at:
        db.rollback()  # release the row lock
        raise InvalidSlotTimesError
    moved = starts_at != slot.starts_at or ends_at != slot.ends_at
    if slot.is_booked and moved:
        # Moving a booked slot would silently reschedule an interview: cancel and rebook instead.
        db.rollback()
        raise SlotBookedError
    for field, value in changes.items():
        setattr(slot, field, value)
    db.commit()
    db.refresh(slot)
    events.publish("slots.updated", {**event_payload(slot), "changed": sorted(changes)})
    return slot


def delete(db: Session, slot_id: int) -> None:
    slot = get(db, slot_id, for_update=True)
    if slot.is_booked:
        db.rollback()
        raise SlotBookedError
    if db.scalar(select(Interview.id).where(Interview.slot_id == slot_id).limit(1)) is not None:
        db.rollback()
        raise SlotHasInterviewsError
    db.delete(slot)
    try:
        db.commit()
    except IntegrityError as exc:  # an interview references the slot (FK)
        db.rollback()
        raise SlotHasInterviewsError from exc
    events.publish("slots.deleted", {"id": slot_id})
