"""HTTP routes for missions. No business logic here: delegate to `app.services.missions`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.client import Sector
from app.models.mission import Mission, MissionStatus
from app.schemas.mission import MissionCreate, MissionRead, MissionUpdate
from app.services import missions as service

router = APIRouter(prefix="/missions", tags=["missions"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Mission not found"
CLIENT_NOT_FOUND = "Client not found"
INVALID_DATES = "end_date must be on or after start_date"
HAS_APPLICATIONS = "Mission has applications: delete them first"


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
def create_mission(payload: MissionCreate, db: DbSession):
    try:
        return service.create(db, payload)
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
