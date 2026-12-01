"""HTTP routes for clients. No business logic here: delegate to `app.services.clients`."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.client import Client, Sector
from app.schemas.client import ClientCreate, ClientRead, ClientUpdate
from app.services import clients as service

router = APIRouter(prefix="/clients", tags=["clients"])

DbSession = Annotated[Session, Depends(get_db)]

NOT_FOUND = "Client not found"
HAS_MISSIONS = "Client has missions: delete them first"


def _get_or_404(db: Session, client_id: int) -> Client:
    try:
        return service.get(db, client_id)
    except service.ClientNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.get("", response_model=list[ClientRead])
def list_clients(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    sector: Sector | None = None,
):
    return service.list_(db, sector=sector, limit=limit, offset=offset)


@router.get("/{client_id}", response_model=ClientRead)
def get_client(client_id: int, db: DbSession):
    return _get_or_404(db, client_id)


@router.post("", response_model=ClientRead, status_code=status.HTTP_201_CREATED)
def create_client(payload: ClientCreate, db: DbSession):
    return service.create(db, payload)


@router.patch("/{client_id}", response_model=ClientRead)
def update_client(client_id: int, payload: ClientUpdate, db: DbSession):
    try:
        return service.update(db, client_id, payload)
    except service.ClientNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None


@router.delete("/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_client(client_id: int, db: DbSession) -> Response:
    try:
        service.delete(db, client_id)
    except service.ClientNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.ClientHasMissionsError:
        raise HTTPException(status.HTTP_409_CONFLICT, HAS_MISSIONS) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
