"""HTTP routes for interviews. No business logic here: delegate to `app.services.interviews`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.interview import Interview, InterviewStatus
from app.schemas.interview import InterviewCreate, InterviewRead, InterviewUpdate
from app.services import interviews as service

router = APIRouter(prefix="/interviews", tags=["interviews"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Interview not found"
SLOT_TAKEN = "Slot already booked"
NOT_BOOKABLE = "Application must be pending or shortlisted to book an interview"
ALREADY_SCHEDULED = "Application already has a scheduled interview"
CONFLICT = "Interview conflicts with existing data"


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail)


def _get_or_404(db: Session, interview_id: int) -> Interview:
    try:
        return service.get(db, interview_id)
    except service.InterviewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.get("", response_model=list[InterviewRead])
def list_interviews(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    application_id: int | None = None,
    status_: Annotated[InterviewStatus | None, Query(alias="status")] = None,
):
    return service.list_(
        db, application_id=application_id, status=status_, limit=limit, offset=offset
    )


@router.get("/{interview_id}", response_model=InterviewRead)
def get_interview(interview_id: int, db: DbSession):
    return _get_or_404(db, interview_id)


@router.post("", response_model=InterviewRead, status_code=status.HTTP_201_CREATED)
def create_interview(payload: InterviewCreate, db: DbSession):
    """Books the slot and moves the application to `interview` in one transaction."""
    try:
        return service.create(db, payload)
    except service.InterviewReferenceNotFoundError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except service.SlotAlreadyBookedError:
        raise _conflict(SLOT_TAKEN) from None
    except service.ApplicationNotBookableError:
        raise _conflict(NOT_BOOKABLE) from None
    except service.ApplicationAlreadyScheduledError:
        raise _conflict(ALREADY_SCHEDULED) from None
    except service.InterviewConflictError:
        raise _conflict(CONFLICT) from None


@router.patch("/{interview_id}", response_model=InterviewRead)
def update_interview(interview_id: int, payload: InterviewUpdate, db: DbSession):
    """`status=cancelled` frees the slot and puts the application back to `shortlisted`.

    Allowed: scheduled -> done|no_show|cancelled, done <-> no_show. Cancelled is final.
    """
    try:
        return service.update(db, interview_id, payload)
    except service.InterviewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.InvalidInterviewTransitionError as exc:
        raise _conflict(str(exc)) from None
    except service.InterviewConflictError:
        raise _conflict(CONFLICT) from None


@router.delete("/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interview(interview_id: int, db: DbSession) -> Response:
    try:
        service.delete(db, interview_id)
    except service.InterviewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.InterviewConflictError:
        raise _conflict(CONFLICT) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
