"""Public routes of the candidate portal. No business logic here: see `app.services.portal`.

Listed one by one in `permissions.PUBLIC_ROUTES`. `Authorization` is ignored on these routes: an
agent or a human sending one is an anonymous visitor like any other. The candidate's token
travels in the `X-Portal-Token` header, never in a URL (URLs end up in logs and history).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.portal import (
    PortalAccessCreated,
    PortalApplicationCreate,
    PortalApplicationRead,
    PortalInterviewCreate,
    PortalInterviewRead,
    PortalMissionRead,
    PortalSlotRead,
)
from app.services import interviews as interviews_service
from app.services import portal as service
from app.services import portal_limiter
from app.services.candidates import CandidateEmailTakenError

INVALID_TOKEN = "Invalid or expired portal access"
TOO_MANY_REQUESTS = "Too many requests: retry later"
MISSION_NOT_OPEN = "This mission is not open to applications"
CANNOT_APPLY = "This application cannot be submitted online: please contact the agency"
CANNOT_BOOK = "Booking an interview is not available for this application"
SLOT_UNAVAILABLE = "This slot is no longer available"
ALREADY_BOOKED = "An interview can no longer be booked for this application"

DbSession = Annotated[Session, Depends(get_db)]


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"  # token and personal data


router = APIRouter(prefix="/portal", tags=["portal"], dependencies=[Depends(_no_store)])


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _refuse_if(wait: int | None) -> None:
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            TOO_MANY_REQUESTS,
            headers={"Retry-After": str(wait)},
        )


def _invalid_token() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, INVALID_TOKEN, headers={"WWW-Authenticate": "PortalToken"}
    )


def limit_reads(request: Request) -> None:
    _refuse_if(portal_limiter.reads.hit(_ip(request)))


def portal_application_id(
    request: Request,
    db: DbSession,
    x_portal_token: Annotated[str | None, Header()] = None,
) -> int:
    """Application of the token. Too many failures block the IP, even with a valid token."""
    ip = _ip(request)
    _refuse_if(portal_limiter.token_failures.retry_after(ip))
    try:
        return service.resolve_token(db, x_portal_token)
    except service.InvalidPortalTokenError:
        portal_limiter.token_failures.record(ip)
        raise _invalid_token() from None


PortalApplicationId = Annotated[int, Depends(portal_application_id)]


@router.get(
    "/missions", response_model=list[PortalMissionRead], dependencies=[Depends(limit_reads)]
)
def list_open_missions(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Open missions not finished yet. Never the client nor the author."""
    return service.list_missions(db, limit=limit, offset=offset)


@router.post(
    "/applications", response_model=PortalAccessCreated, status_code=status.HTTP_201_CREATED
)
def submit_application(payload: PortalApplicationCreate, request: Request, db: DbSession):
    """The token is returned once and cannot be recovered.

    Only well-formed submissions count towards the limit: a typo must not lock someone out.
    """
    _refuse_if(portal_limiter.applications.hit(_ip(request)))
    try:
        return service.apply(db, payload)
    except service.PortalMissionNotOpenError:
        raise HTTPException(status.HTTP_409_CONFLICT, MISSION_NOT_OPEN) from None
    except CandidateEmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, CANNOT_APPLY) from None


@router.get(
    "/application", response_model=PortalApplicationRead, dependencies=[Depends(limit_reads)]
)
def get_my_application(application_id: PortalApplicationId, db: DbSession):
    try:
        return service.read_application(db, application_id)
    except service.InvalidPortalTokenError:
        raise _invalid_token() from None


@router.get("/slots", response_model=list[PortalSlotRead], dependencies=[Depends(limit_reads)])
def list_my_slots(application_id: PortalApplicationId, db: DbSession):
    """Free slots of the next 14 days (100 at most). 403 without an active invitation."""
    try:
        return service.list_slots(db, application_id)
    except service.InvalidPortalTokenError:
        raise _invalid_token() from None
    except service.BookingNotAllowedError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, CANNOT_BOOK) from None


@router.post("/interviews", response_model=PortalInterviewRead, status_code=status.HTTP_201_CREATED)
def book_my_interview(
    payload: PortalInterviewCreate,
    application_id: PortalApplicationId,
    request: Request,
    db: DbSession,
):
    """Books for the application of the token only. 403 without an active invitation."""
    _refuse_if(portal_limiter.bookings.hit(_ip(request)))
    try:
        return service.book(db, application_id, payload.slot_id)
    except service.InvalidPortalTokenError:
        raise _invalid_token() from None
    except service.BookingNotAllowedError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, CANNOT_BOOK) from None
    except service.SlotUnavailableError:
        raise HTTPException(status.HTTP_409_CONFLICT, SLOT_UNAVAILABLE) from None
    except (
        interviews_service.ApplicationNotBookableError,
        interviews_service.ApplicationAlreadyScheduledError,
        interviews_service.InterviewConflictError,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_BOOKED) from None
