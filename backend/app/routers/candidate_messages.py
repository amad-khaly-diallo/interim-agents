"""Messages to a candidate. Agent callers get a pending approval (202) instead of sending."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.routers.common import PENDING_APPROVAL_RESPONSE, pending_approval_response
from app.schemas.candidate_message import CandidateMessageCreate, CandidateMessageRead
from app.services import approvals as approvals_service
from app.services import candidate_messages as service
from app.services.candidates import CandidateNotFoundError

router = APIRouter(prefix="/candidates", tags=["candidate-messages"])

DbSession = Annotated[Session, Depends(get_db)]

CANDIDATE_NOT_FOUND = "Candidate not found"
DUPLICATE_MESSAGE = "The same message to this candidate is already waiting for approval"
TOO_MANY_PENDING = (
    f"{approvals_service.MAX_PENDING_MESSAGES} messages to this candidate already wait for approval"
)


@router.get("/{candidate_id}/messages", response_model=list[CandidateMessageRead])
def list_candidate_messages(
    candidate_id: int,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Most recent first."""
    try:
        return service.list_(db, candidate_id, limit=limit, offset=offset)
    except CandidateNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, CANDIDATE_NOT_FOUND) from None


@router.post(
    "/{candidate_id}/messages",
    response_model=CandidateMessageRead,
    status_code=status.HTTP_201_CREATED,
    responses=PENDING_APPROVAL_RESPONSE,
)
def send_candidate_message(
    candidate_id: int,
    payload: CandidateMessageCreate,
    db: DbSession,
    principal: CurrentPrincipal,
    request: Request,
):
    """Human: the message is sent (stored, demo). Agent: 202 + pending approval.

    Agent limits: an identical pending message, or 3 pending messages for this candidate -> 409.
    """
    try:
        if approvals_service.requires_approval(principal):
            approval = approvals_service.request_candidate_message(
                db, principal, candidate_id, payload
            )
            return pending_approval_response(request, approval)
        return service.send(db, candidate_id, payload.text, sent_by=principal.actor)
    except CandidateNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, CANDIDATE_NOT_FOUND) from None
    except approvals_service.DuplicatePendingApprovalError:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_MESSAGE) from None
    except approvals_service.TooManyPendingMessagesError:
        raise HTTPException(status.HTTP_409_CONFLICT, TOO_MANY_PENDING) from None
