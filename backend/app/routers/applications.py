"""HTTP routes for applications. No business logic here: delegate to the service."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.application import Application, ApplicationStatus
from app.schemas.application import ApplicationCreate, ApplicationRead, ApplicationUpdate
from app.services import applications as service

router = APIRouter(prefix="/applications", tags=["applications"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Application not found"
ALREADY_EXISTS = "Candidate already applied to this mission"
HAS_INTERVIEWS = "Application has interviews: delete them first"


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
def create_application(payload: ApplicationCreate, db: DbSession):
    try:
        return service.create(db, payload)
    except service.ApplicationReferenceNotFoundError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except service.ApplicationAlreadyExistsError:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_EXISTS) from None


@router.patch("/{application_id}", response_model=ApplicationRead)
def update_application(application_id: int, payload: ApplicationUpdate, db: DbSession):
    """Status changes follow a transition table (409 otherwise); a score needs an explanation."""
    try:
        return service.update(db, application_id, payload)
    except service.ApplicationNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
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
