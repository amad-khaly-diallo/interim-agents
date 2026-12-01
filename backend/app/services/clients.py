"""Business logic for clients. Routes stay thin and call these functions."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.client import Client, Sector
from app.models.mission import Mission
from app.schemas.client import ClientCreate, ClientUpdate


class ClientNotFoundError(Exception):
    """Raised when no client matches the requested id."""


class ClientHasMissionsError(Exception):
    """Raised when deleting a client that still has missions."""


def _event_payload(client: Client) -> dict[str, Any]:
    return {"id": client.id, "name": client.name, "sector": client.sector}


def list_(
    db: Session,
    *,
    sector: Sector | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Client]:
    stmt = select(Client)
    if sector:
        stmt = stmt.where(Client.sector == sector.value)
    stmt = stmt.order_by(Client.id).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, client_id: int) -> Client:
    client = db.get(Client, client_id)
    if client is None:
        raise ClientNotFoundError
    return client


def create(db: Session, data: ClientCreate) -> Client:
    values = data.model_dump()
    values["sector"] = data.sector.value
    client = Client(**values)
    db.add(client)
    db.commit()
    db.refresh(client)
    events.publish("clients.created", _event_payload(client))
    return client


def update(db: Session, client_id: int, data: ClientUpdate) -> Client:
    client = get(db, client_id)
    changes = data.model_dump(exclude_unset=True)
    if "sector" in changes:
        changes["sector"] = Sector(changes["sector"]).value
    for field, value in changes.items():
        setattr(client, field, value)
    db.commit()
    db.refresh(client)
    events.publish("clients.updated", {**_event_payload(client), "changed": sorted(changes)})
    return client


def delete(db: Session, client_id: int) -> None:
    client = get(db, client_id)
    if db.scalar(select(Mission.id).where(Mission.client_id == client_id).limit(1)) is not None:
        raise ClientHasMissionsError
    db.delete(client)
    try:
        db.commit()
    except IntegrityError as exc:  # a mission was created between the check and the delete
        db.rollback()
        raise ClientHasMissionsError from exc
    events.publish("clients.deleted", {"id": client_id})
