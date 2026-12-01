"""Human validation queue. Humans only: no agent may read or decide approvals."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import HumanPrincipal, require_human
from app.db import get_db
from app.models.approval import Approval, ApprovalActionType, ApprovalStatus
from app.schemas.approval import ApprovalDecision, ApprovalRead
from app.services import approvals as service

router = APIRouter(prefix="/approvals", tags=["approvals"], dependencies=[Depends(require_human)])

DbSession = Annotated[Session, Depends(get_db)]
Decision = Annotated[ApprovalDecision | None, Body()]

NOT_FOUND = "Approval not found"
ALREADY_DECIDED = "Approval already decided"


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)


@router.get("", response_model=list[ApprovalRead])
def list_approvals(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
    agent: Annotated[str | None, Query(max_length=50)] = None,
    action_type: ApprovalActionType | None = None,
):
    """Most recent first."""
    return service.list_(
        db, status=status_, agent=agent, action_type=action_type, limit=limit, offset=offset
    )


@router.get("/{approval_id}", response_model=ApprovalRead)
def get_approval(approval_id: int, db: DbSession):
    try:
        return service.get(db, approval_id)
    except service.ApprovalNotFoundError:
        raise _not_found() from None


@router.post("/{approval_id}/approve", response_model=ApprovalRead)
def approve_approval(
    approval_id: int, db: DbSession, principal: HumanPrincipal, payload: Decision = None
) -> Approval:
    """Executes the action. 409 if already decided, or if execution failed (approval `failed`,
    reason in `result_json`)."""
    note = payload.note if payload else None
    try:
        return service.approve(db, approval_id, principal, note)
    except service.ApprovalNotFoundError:
        raise _not_found() from None
    except service.ApprovalAlreadyDecidedError:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_DECIDED) from None
    except service.ApprovalExecutionFailedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Approval failed: {exc.reason}") from None


@router.post("/{approval_id}/reject", response_model=ApprovalRead)
def reject_approval(
    approval_id: int, db: DbSession, principal: HumanPrincipal, payload: Decision = None
) -> Approval:
    note = payload.note if payload else None
    try:
        return service.reject(db, approval_id, principal, note)
    except service.ApprovalNotFoundError:
        raise _not_found() from None
    except service.ApprovalAlreadyDecidedError:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_DECIDED) from None
