"""Business logic for missions. Routes stay thin and call these functions."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application
from app.models.client import Client, Sector
from app.models.mission import Mission, MissionStatus
from app.schemas.mission import MissionCreate, MissionUpdate


class MissionNotFoundError(Exception):
    """Raised when no mission matches the requested id."""


class MissionClientNotFoundError(Exception):
    """Raised when the referenced client does not exist (invalid input -> 422)."""


class InvalidMissionDatesError(Exception):
    """Raised when, after a partial update, end_date would be before start_date."""


class MissionHasApplicationsError(Exception):
    """Raised when deleting a mission that still has applications."""


class DuplicateMissionError(Exception):
    """Raised when an agent creates a mission that already exists (409)."""


class AgentMissionQuotaError(Exception):
    """Raised when an agent created too many missions recently (409)."""


# An agent that reads CVs could be manipulated into flooding the mission list.
MAX_AGENT_MISSIONS_PER_DAY = 10
_AGENT_CREATION_LOCK = 7_301  # arbitrary pg advisory lock key


def _event_payload(mission: Mission) -> dict[str, Any]:
    return {
        "id": mission.id,
        "client_id": mission.client_id,
        "title": mission.title,
        "sector": mission.sector,
        "status": mission.status,
        "created_by": mission.created_by,
    }


def _ensure_client(db: Session, client_id: int) -> None:
    if db.get(Client, client_id) is None:
        raise MissionClientNotFoundError


def list_(
    db: Session,
    *,
    sector: Sector | None = None,
    status: MissionStatus | None = None,
    client_id: int | None = None,
    ending_from: date | None = None,
    created_by: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Mission]:
    stmt = select(Mission)
    if sector:
        stmt = stmt.where(Mission.sector == sector.value)
    if status:
        stmt = stmt.where(Mission.status == status.value)
    if client_id is not None:
        stmt = stmt.where(Mission.client_id == client_id)
    if created_by is not None:
        stmt = stmt.where(Mission.created_by == created_by)
    if ending_from is not None:
        stmt = stmt.where(Mission.end_date >= ending_from)
    stmt = stmt.order_by(Mission.id).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, mission_id: int) -> Mission:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise MissionNotFoundError
    return mission


def check_agent_creation(db: Session, data: MissionCreate, *, created_by: str) -> None:
    """Server-side brake on agents. The advisory lock is held until `create` commits, so two
    simultaneous calls cannot both pass."""
    db.execute(select(func.pg_advisory_xact_lock(_AGENT_CREATION_LOCK)))
    duplicate = db.scalar(
        select(Mission.id)
        .where(
            Mission.client_id == data.client_id,
            func.lower(Mission.title) == data.title.lower(),
            Mission.start_date == data.start_date,
            Mission.end_date == data.end_date,
            Mission.status != MissionStatus.CLOSED.value,
        )
        .limit(1)
    )
    if duplicate is not None:
        raise DuplicateMissionError
    recent = db.scalar(
        select(func.count())
        .select_from(Mission)
        .where(
            Mission.created_by == created_by,
            Mission.created_at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    if recent >= MAX_AGENT_MISSIONS_PER_DAY:
        raise AgentMissionQuotaError


def create(db: Session, data: MissionCreate, *, created_by: str) -> Mission:
    """`created_by` comes from the authenticated principal (`human` or `agent:<name>`)."""
    _ensure_client(db, data.client_id)
    values = data.model_dump()
    values["sector"] = data.sector.value
    values["status"] = data.status.value
    mission = Mission(**values, created_by=created_by)
    db.add(mission)
    try:
        db.commit()
    except IntegrityError as exc:  # client deleted between the check and the insert
        db.rollback()
        raise MissionClientNotFoundError from exc
    db.refresh(mission)
    events.publish("missions.created", _event_payload(mission))
    return mission


def update(db: Session, mission_id: int, data: MissionUpdate) -> Mission:
    mission = get(db, mission_id)
    changes = data.model_dump(exclude_unset=True)
    if "client_id" in changes:
        _ensure_client(db, changes["client_id"])
    start = changes.get("start_date", mission.start_date)
    end = changes.get("end_date", mission.end_date)
    if end < start:
        raise InvalidMissionDatesError
    if "sector" in changes:
        changes["sector"] = Sector(changes["sector"]).value
    if "status" in changes:
        changes["status"] = MissionStatus(changes["status"]).value
    for field, value in changes.items():
        setattr(mission, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise MissionClientNotFoundError from exc
    db.refresh(mission)
    events.publish("missions.updated", {**_event_payload(mission), "changed": sorted(changes)})
    return mission


def delete(db: Session, mission_id: int) -> None:
    mission = get(db, mission_id)
    has_applications = db.scalar(
        select(Application.id).where(Application.mission_id == mission_id).limit(1)
    )
    if has_applications is not None:
        raise MissionHasApplicationsError
    db.delete(mission)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise MissionHasApplicationsError from exc
    events.publish("missions.deleted", {"id": mission_id})
