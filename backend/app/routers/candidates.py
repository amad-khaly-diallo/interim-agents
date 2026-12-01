"""HTTP routes for candidates. No business logic here: delegate to `app.services.candidates`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.candidate import Candidate, CandidateStatus
from app.schemas.candidate import CandidateCreate, CandidateRead, CandidateUpdate
from app.services import candidates as service

router = APIRouter(prefix="/candidates", tags=["candidates"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Candidate not found"
EMAIL_TAKEN = "Email already used by another candidate"
HAS_APPLICATIONS = "Candidate has applications: delete them first"


def _get_or_404(db: Session, candidate_id: int) -> Candidate:
    try:
        return service.get(db, candidate_id)
    except service.CandidateNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.get("", response_model=list[CandidateRead])
def list_candidates(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    city: str | None = None,
    skill: str | None = None,
    status_: Annotated[CandidateStatus | None, Query(alias="status")] = None,
):
    return service.list_(db, city=city, skill=skill, status=status_, limit=limit, offset=offset)


@router.get("/{candidate_id}", response_model=CandidateRead)
def get_candidate(candidate_id: int, db: DbSession):
    return _get_or_404(db, candidate_id)


@router.post("", response_model=CandidateRead, status_code=status.HTTP_201_CREATED)
def create_candidate(payload: CandidateCreate, db: DbSession):
    try:
        return service.create(db, payload)
    except service.CandidateEmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN) from None


@router.patch("/{candidate_id}", response_model=CandidateRead)
def update_candidate(candidate_id: int, payload: CandidateUpdate, db: DbSession):
    try:
        return service.update(db, candidate_id, payload)
    except service.CandidateNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.CandidateEmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN) from None


@router.delete("/{candidate_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_candidate(candidate_id: int, db: DbSession) -> Response:
    try:
        service.delete(db, candidate_id)
    except service.CandidateNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.CandidateHasApplicationsError:
        raise HTTPException(status.HTTP_409_CONFLICT, HAS_APPLICATIONS) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
