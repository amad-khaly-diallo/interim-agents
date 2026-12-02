"""HTTP routes for missions. No business logic here: delegate to `app.services.missions`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models.client import Sector
from app.models.mission import Mission, MissionStatus
from app.routers.common import PENDING_APPROVAL_RESPONSE, pending_approval_response
from app.schemas.mission import (
    MissionCreate,
    MissionProposalCreate,
    MissionProposalResult,
    MissionRead,
    MissionUpdate,
)
from app.services import approvals as approvals_service
from app.services import missions as service

router = APIRouter(prefix="/missions", tags=["missions"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Mission not found"
CLIENT_NOT_FOUND = "Client not found"
INVALID_DATES = "end_date must be on or after start_date"
HAS_APPLICATIONS = "Mission has applications: delete them first"
DUPLICATE_MISSION = "The same mission (client, title, dates) already exists"
AGENT_QUOTA = (
    f"Agents may create {service.MAX_AGENT_MISSIONS_PER_DAY} missions per 24 h: ask a human"
)
NOT_OPEN = "Candidates can only be proposed for an open mission"
PROPOSAL_PENDING = "A proposal for this mission is already waiting for approval"
PROPOSAL_REJECTED = "A candidate was already rejected for this mission"
PROPOSAL_CONFLICT = "Applications changed meanwhile: retry"


def _get_or_404(db: Session, mission_id: int) -> Mission:
    try:
        return service.get(db, mission_id)
    except service.MissionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.get("", response_model=list[MissionRead])
def list_missions(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    sector: Sector | None = None,
    status_: Annotated[MissionStatus | None, Query(alias="status")] = None,
    client_id: int | None = None,
):
    return service.list_(
        db, sector=sector, status=status_, client_id=client_id, limit=limit, offset=offset
    )


@router.get("/{mission_id}", response_model=MissionRead)
def get_mission(mission_id: int, db: DbSession):
    return _get_or_404(db, mission_id)


@router.post("", response_model=MissionRead, status_code=status.HTTP_201_CREATED)
def create_mission(payload: MissionCreate, db: DbSession, principal: CurrentPrincipal):
    """`created_by` is derived from the caller (`human` or `agent:<name>`).

    Agent limits: an identical mission not closed yet, or too many missions in 24 h -> 409.
    """
    try:
        if principal.is_agent:
            service.check_agent_creation(db, payload, created_by=principal.actor)
        return service.create(db, payload, created_by=principal.actor)
    except service.DuplicateMissionError:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_MISSION) from None
    except service.AgentMissionQuotaError:
        raise HTTPException(status.HTTP_409_CONFLICT, AGENT_QUOTA) from None
    except service.MissionClientNotFoundError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, CLIENT_NOT_FOUND) from None


@router.patch("/{mission_id}", response_model=MissionRead)
def update_mission(mission_id: int, payload: MissionUpdate, db: DbSession):
    try:
        return service.update(db, mission_id, payload)
    except service.MissionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.MissionClientNotFoundError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, CLIENT_NOT_FOUND) from None
    except service.InvalidMissionDatesError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_DATES) from None


@router.delete("/{mission_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mission(mission_id: int, db: DbSession) -> Response:
    try:
        service.delete(db, mission_id)
    except service.MissionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.MissionHasApplicationsError:
        raise HTTPException(status.HTTP_409_CONFLICT, HAS_APPLICATIONS) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{mission_id}/proposals",
    response_model=MissionProposalResult,
    responses=PENDING_APPROVAL_RESPONSE,
)
def propose_candidates(
    mission_id: int,
    payload: MissionProposalCreate,
    db: DbSession,
    principal: CurrentPrincipal,
    request: Request,
):
    """Propose candidates to the mission's client (shortlists their applications).

    Human: executed now (200). Agent: 202 + pending approval, executed once a human approves.
    """
    try:
        if approvals_service.requires_approval(principal):
            approval = approvals_service.request_proposal(db, principal, mission_id, payload)
            return pending_approval_response(request, approval)
        return approvals_service.propose_now(db, principal, mission_id, payload)
    except service.MissionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except approvals_service.MissionNotOpenError:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_OPEN) from None
    except approvals_service.ProposalCandidatesNotFoundError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except approvals_service.ProposalRejectedCandidateError:
        raise HTTPException(status.HTTP_409_CONFLICT, PROPOSAL_REJECTED) from None
    except approvals_service.DuplicatePendingApprovalError:
        raise HTTPException(status.HTTP_409_CONFLICT, PROPOSAL_PENDING) from None
    except approvals_service.ProposalConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, PROPOSAL_CONFLICT) from None
