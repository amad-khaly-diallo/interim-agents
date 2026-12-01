"""HTTP routes for interview slots. No business logic here: delegate to `app.services.slots`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.slot import Slot
from app.schemas.slot import SlotCreate, SlotRead, SlotUpdate
from app.services import slots as service

router = APIRouter(prefix="/slots", tags=["slots"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Slot not found"
INVALID_TIMES = "ends_at must be after starts_at"
BOOKED = "Slot is booked: cancel the interview first"
HAS_INTERVIEWS = "Slot is referenced by past interviews"


def _get_or_404(db: Session, slot_id: int) -> Slot:
    try:
        return service.get(db, slot_id)
    except service.SlotNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.get("", response_model=list[SlotRead])
def list_slots(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: AwareDatetime | None = None,
    free_only: bool = False,
):
    """Slots starting at or after `from` and ending at or before `to`, sorted by start time."""
    return service.list_(db, from_=from_, to=to, free_only=free_only, limit=limit, offset=offset)


@router.get("/{slot_id}", response_model=SlotRead)
def get_slot(slot_id: int, db: DbSession):
    return _get_or_404(db, slot_id)


@router.post("", response_model=SlotRead, status_code=status.HTTP_201_CREATED)
def create_slot(payload: SlotCreate, db: DbSession):
    return service.create(db, payload)


@router.patch("/{slot_id}", response_model=SlotRead)
def update_slot(slot_id: int, payload: SlotUpdate, db: DbSession):
    try:
        return service.update(db, slot_id, payload)
    except service.SlotNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.InvalidSlotTimesError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_TIMES) from None
    except service.SlotBookedError:
        raise HTTPException(status.HTTP_409_CONFLICT, BOOKED) from None


@router.delete("/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_slot(slot_id: int, db: DbSession) -> Response:
    try:
        service.delete(db, slot_id)
    except service.SlotNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.SlotBookedError:
        raise HTTPException(status.HTTP_409_CONFLICT, BOOKED) from None
    except service.SlotHasInterviewsError:
        raise HTTPException(status.HTTP_409_CONFLICT, HAS_INTERVIEWS) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
