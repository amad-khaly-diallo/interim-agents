"""Business logic for applications. Routes stay thin and call these functions.

Events carry ids, status and score only: never the score explanation (it may quote the CV).
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application, ApplicationStatus
from app.models.candidate import Candidate
from app.models.interview import Interview
from app.models.mission import Mission
from app.schemas.application import ApplicationCreate, ApplicationUpdate


class ApplicationNotFoundError(Exception):
    """Raised when no application matches the requested id."""


class ApplicationReferenceNotFoundError(Exception):
    """Raised when the referenced candidate or mission does not exist (invalid input -> 422)."""

    def __init__(self, entity: str) -> None:
        super().__init__(f"{entity} not found")
        self.entity = entity


class ApplicationAlreadyExistsError(Exception):
    """Raised when the candidate already applied to this mission."""


class ApplicationHasInterviewsError(Exception):
    """Raised when deleting an application that still has interviews."""


def event_payload(application: Application) -> dict[str, Any]:
    """Light payload (ids, status, score). Also used by the interviews service."""
    return {
        "id": application.id,
        "candidate_id": application.candidate_id,
        "mission_id": application.mission_id,
        "status": application.status,
        "score": application.score,
        "created_by": application.created_by,
    }


def list_(
    db: Session,
    *,
    mission_id: int | None = None,
    candidate_id: int | None = None,
    status: ApplicationStatus | None = None,
    min_score: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Application]:
    stmt = select(Application)
    if mission_id is not None:
        stmt = stmt.where(Application.mission_id == mission_id)
    if candidate_id is not None:
        stmt = stmt.where(Application.candidate_id == candidate_id)
    if status:
        stmt = stmt.where(Application.status == status.value)
    if min_score is not None:
        stmt = stmt.where(Application.score >= min_score)
    stmt = (
        stmt.order_by(Application.score.desc().nulls_last(), Application.id)
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt))


def get(db: Session, application_id: int) -> Application:
    application = db.get(Application, application_id)
    if application is None:
        raise ApplicationNotFoundError
    return application


def create(db: Session, data: ApplicationCreate) -> Application:
    if db.get(Candidate, data.candidate_id) is None:
        raise ApplicationReferenceNotFoundError("Candidate")
    if db.get(Mission, data.mission_id) is None:
        raise ApplicationReferenceNotFoundError("Mission")
    duplicate = db.scalar(
        select(Application.id).where(
            Application.candidate_id == data.candidate_id,
            Application.mission_id == data.mission_id,
        )
    )
    if duplicate is not None:
        raise ApplicationAlreadyExistsError
    values = data.model_dump()
    values["status"] = data.status.value
    application = Application(**values)
    db.add(application)
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent duplicate insert
        db.rollback()
        raise ApplicationAlreadyExistsError from exc
    db.refresh(application)
    events.publish("applications.created", event_payload(application))
    return application


def update(db: Session, application_id: int, data: ApplicationUpdate) -> Application:
    application = get(db, application_id)
    changes = data.model_dump(exclude_unset=True)
    if "status" in changes:
        changes["status"] = ApplicationStatus(changes["status"]).value
    for field, value in changes.items():
        setattr(application, field, value)
    db.commit()
    db.refresh(application)
    events.publish(
        "applications.updated", {**event_payload(application), "changed": sorted(changes)}
    )
    return application


def delete(db: Session, application_id: int) -> None:
    application = get(db, application_id)
    has_interviews = db.scalar(
        select(Interview.id).where(Interview.application_id == application_id).limit(1)
    )
    if has_interviews is not None:
        raise ApplicationHasInterviewsError
    db.delete(application)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApplicationHasInterviewsError from exc
    events.publish("applications.deleted", {"id": application_id})
