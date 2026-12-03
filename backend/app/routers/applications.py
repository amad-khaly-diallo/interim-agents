"""HTTP routes for applications. No business logic here: delegate to the service."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal, HumanPrincipal
from app.db import get_db
from app.models.application import Application, ApplicationStatus
from app.routers.common import PENDING_APPROVAL_RESPONSE, pending_approval_response
from app.schemas.application import ApplicationCreate, ApplicationRead, ApplicationUpdate
from app.services import applications as service
from app.services import approvals as approvals_service

router = APIRouter(prefix="/applications", tags=["applications"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Application not found"
ALREADY_EXISTS = "Candidate already applied to this mission"
HAS_INTERVIEWS = "Application has interviews: delete them first"
AGENT_STATUS_FORBIDDEN = (
    "Agents may only set status shortlisted (accepted / rejected require approval)"
)
REQUEST_ALONE = "Requesting 'accepted' or 'rejected' must be the only change of the request"
CANNOT_INVITE = (
    "Application must be pending or shortlisted, without a scheduled interview, to invite to book"
)
ALREADY_SCORED = "This application already has a score: only a human may change or clear it"
REQUEST_PENDING = "This status change is already waiting for approval"


def _get_or_404(db: Session, application_id: int) -> Application:
    try:
        return service.get(db, application_id)
    except service.ApplicationNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.get("", response_model=list[ApplicationRead])
def list_applications(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    mission_id: int | None = None,
    candidate_id: int | None = None,
    status_: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
):
    """Sorted by score (best first, unscored last), then by id."""
    return service.list_(
        db,
        mission_id=mission_id,
        candidate_id=candidate_id,
        status=status_,
        min_score=min_score,
        limit=limit,
        offset=offset,
    )


@router.get("/{application_id}", response_model=ApplicationRead)
def get_application(application_id: int, db: DbSession):
    return _get_or_404(db, application_id)


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate, db: DbSession, principal: CurrentPrincipal):
    """`created_by` is derived from the caller (`human` or `agent:<name>`)."""
    try:
        return service.create(db, payload, created_by=principal.actor)
    except service.ApplicationReferenceNotFoundError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except service.ApplicationAlreadyExistsError:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_EXISTS) from None


@router.patch(
    "/{application_id}", response_model=ApplicationRead, responses=PENDING_APPROVAL_RESPONSE
)
def update_application(
    application_id: int,
    payload: ApplicationUpdate,
    db: DbSession,
    principal: CurrentPrincipal,
    request: Request,
):
    """Status changes follow a transition table (409 otherwise); a score needs an explanation.

    `accepted` (from `interview` only) and `rejected`: applied for a human; for an agent,
    202 + pending approval. Agents may otherwise only set `shortlisted` (403), and never replace
    an existing score (409).
    """
    try:
        approval = approvals_service.gate_application_update(db, principal, application_id, payload)
        if approval is not None:
            return pending_approval_response(request, approval)
        return service.update(db, application_id, payload, may_replace_score=not principal.is_agent)
    except approvals_service.AgentStatusNotAllowedError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, AGENT_STATUS_FORBIDDEN) from None
    except approvals_service.StatusRequestNotAloneError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, REQUEST_ALONE) from None
    except approvals_service.DuplicatePendingApprovalError:
        raise HTTPException(status.HTTP_409_CONFLICT, REQUEST_PENDING) from None
    except service.ApplicationNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.ScoreAlreadySetError:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_SCORED) from None
    except service.InvalidScoreError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except service.InvalidStatusTransitionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(application_id: int, db: DbSession) -> Response:
    try:
        service.delete(db, application_id)
    except service.ApplicationNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.ApplicationHasInterviewsError:
        raise HTTPException(status.HTTP_409_CONFLICT, HAS_INTERVIEWS) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{application_id}/booking-invitation", response_model=ApplicationRead)
def invite_to_book(application_id: int, db: DbSession, principal: HumanPrincipal):
    """Humans only. Opens interview booking on the candidate portal (idempotent).

    `booking_invited_by` is `human`, not the admin email: agents can read applications.
    """
    try:
        return service.set_booking_invitation(db, application_id, invited_by=principal.actor)
    except service.ApplicationNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.BookingInvitationNotAllowedError:
        raise HTTPException(status.HTTP_409_CONFLICT, CANNOT_INVITE) from None


@router.delete("/{application_id}/booking-invitation", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_booking_invitation(
    application_id: int, db: DbSession, _principal: HumanPrincipal
) -> Response:
    """Humans only. Idempotent; an interview already booked is not cancelled."""
    try:
        service.clear_booking_invitation(db, application_id)
    except service.ApplicationNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
