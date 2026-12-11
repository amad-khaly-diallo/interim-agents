"""Reception kiosk commands, from the dashboard (humans) or the orchestrator agent.

Business logic in `app.services.robot_commands`. The kiosk itself uses `/kiosk/...`.
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal, require_human
from app.db import get_db
from app.models.robot_command import RobotCommandStatus
from app.routers.common import PENDING_APPROVAL_RESPONSE, pending_approval_response
from app.schemas.robot_command import AnnounceCommand, RobotCommandCreate, RobotCommandRead
from app.services import approvals as approvals_service
from app.services import robot_commands as service

router = APIRouter(prefix="/robot", tags=["robot"])

DbSession = Annotated[Session, Depends(get_db)]

QUOTA_EXCEEDED = f"Robot command quota reached ({service.AGENT_HOURLY_LIMIT} per hour): retry later"
DUPLICATE_ANNOUNCE = "The same announcement is already waiting for approval"
AGENT_GREET_BY_NAME = "Agents must greet by interview_id, not by name"
INTERVIEW_NOT_FOUND = "Interview not found"


@router.post(
    "/commands",
    response_model=RobotCommandRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        **PENDING_APPROVAL_RESPONSE,
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Agent: hourly quota reached"},
    },
)
def create_robot_command(
    payload: Annotated[RobotCommandCreate, Body()],
    db: DbSession,
    principal: CurrentPrincipal,
    request: Request,
):
    """Human: created directly. Agent (orchestrator only): `greet` (by `interview_id` only,
    403 with `name`) / `guide` / `idle` created directly, `announce` -> 202 + pending
    `robot_announce` approval. 20 per agent per hour.

    `greet.interview_id`: 404 if unknown, 422 if cancelled or not scheduled today (Paris)."""
    try:
        if approvals_service.requires_approval(principal) and isinstance(payload, AnnounceCommand):
            approval = approvals_service.request_robot_announce(db, principal, payload)
            return pending_approval_response(request, approval)
        return service.create_direct(db, principal, payload)
    except service.AgentQuotaExceededError:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, QUOTA_EXCEEDED) from None
    except approvals_service.DuplicatePendingApprovalError:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_ANNOUNCE) from None
    except service.AgentGreetByNameError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, AGENT_GREET_BY_NAME) from None
    except service.InterviewNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, INTERVIEW_NOT_FOUND) from None
    except service.InterviewNotGreetableError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None


@router.get(
    "/commands",
    response_model=list[RobotCommandRead],
    dependencies=[Depends(require_human)],
)
def list_robot_commands(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_: Annotated[RobotCommandStatus | None, Query(alias="status")] = None,
):
    """Humans only. Most recent first; stale pending commands are expired first."""
    return service.list_(db, status=status_, limit=limit, offset=offset)
