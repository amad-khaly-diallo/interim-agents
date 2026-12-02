"""Business logic of the public candidate portal.

A visitor may apply to an open mission, then follow **their** application with the token
received once. They may book an interview only after a human invited them
(`applications.set_booking_invitation`): no agent can open the booking.

What the candidate sees (`PortalStage`) hides internal decisions: a rejection is shown as
`received` (or `closed` if the person had been invited) until a human tells them.

The token is never logged, never part of an event, and only its SHA-256 is stored.
"""

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.models.application import Application, ApplicationStatus
from app.models.candidate import Candidate
from app.models.interview import BookedVia, Interview, InterviewStatus
from app.models.mission import Mission, MissionStatus
from app.models.portal_access import PortalAccess
from app.models.slot import Slot
from app.schemas.interview import InterviewCreate
from app.schemas.portal import (
    PortalAccessCreated,
    PortalApplicationCreate,
    PortalApplicationMission,
    PortalApplicationRead,
    PortalInterviewRead,
    PortalStage,
)
from app.services import applications as applications_service
from app.services import candidates as candidates_service
from app.services import interviews as interviews_service
from app.services import missions as missions_service
from app.services import slots as slots_service
from app.services.db_errors import FOREIGN_KEY_VIOLATION, sqlstate

PARIS = ZoneInfo("Europe/Paris")
TOKEN_LIFETIME = timedelta(days=30)
SLOTS_WINDOW = timedelta(days=14)
MAX_SLOTS = 100
CREATED_BY = "portal"


class InvalidPortalTokenError(Exception):
    """Missing, unknown or expired token: never distinguished (-> 401)."""


class PortalMissionNotOpenError(Exception):
    """Unknown, not open or finished mission: never distinguished (-> 409)."""


class BookingNotAllowedError(Exception):
    """No active human invitation, or the application can no longer be booked (-> 403)."""


class SlotUnavailableError(Exception):
    """Unknown, taken, past or too distant slot: never distinguished (-> 409)."""


def _today() -> date:
    return datetime.now(PARIS).date()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_token() -> tuple[str, datetime]:
    return secrets.token_urlsafe(32), datetime.now(UTC) + TOKEN_LIFETIME


def list_missions(db: Session, *, limit: int, offset: int) -> list[Mission]:
    return missions_service.list_(
        db, status=MissionStatus.OPEN, ending_from=_today(), limit=limit, offset=offset
    )


def apply(db: Session, data: PortalApplicationCreate) -> PortalAccessCreated:
    """Candidate, application and portal access are created by a single commit.

    An already known email raises `CandidateEmailTakenError`: the existing record is neither
    changed nor exposed (anyone can type someone else's email).
    """
    token, expires_at = _new_token()
    created = PortalAccessCreated(access_token=token, expires_at=expires_at)
    if data.website:  # honeypot: looks like a success, writes nothing
        return created

    # FOR SHARE: the mission cannot be closed between this check and our commit.
    mission = db.scalar(
        select(Mission).where(Mission.id == data.mission_id).with_for_update(read=True)
    )
    if mission is None or mission.status != MissionStatus.OPEN.value or mission.end_date < _today():
        db.rollback()
        raise PortalMissionNotOpenError

    try:
        candidate = candidates_service.build(db, data)
        db.flush()
        application = Application(
            candidate_id=candidate.id,
            mission_id=mission.id,
            status=ApplicationStatus.PENDING.value,
            created_by=CREATED_BY,
        )
        db.add(application)
        db.flush()
        db.add(
            PortalAccess(
                application_id=application.id, token_hash=_hash(token), expires_at=expires_at
            )
        )
        db.commit()
    except candidates_service.CandidateEmailTakenError:
        db.rollback()  # release the mission lock
        raise
    except IntegrityError as exc:
        db.rollback()
        if sqlstate(exc) == FOREIGN_KEY_VIOLATION:
            raise PortalMissionNotOpenError from None
        # Concurrent insert of the same email. `from None`: the original error quotes the row.
        raise candidates_service.CandidateEmailTakenError from None
    db.refresh(candidate)
    db.refresh(application)
    events.publish("candidates.created", candidates_service.event_payload(candidate))
    events.publish("applications.created", applications_service.event_payload(application))
    return created


def resolve_token(db: Session, token: str | None) -> int:
    """Return the id of the only application this token gives access to."""
    if not token:
        raise InvalidPortalTokenError
    access = db.scalar(select(PortalAccess).where(PortalAccess.token_hash == _hash(token)))
    if access is None or access.expires_at <= datetime.now(UTC):
        raise InvalidPortalTokenError
    return access.application_id


def _get_application(db: Session, application_id: int) -> Application:
    try:
        return applications_service.get(db, application_id)
    except applications_service.ApplicationNotFoundError:  # deleted since the token check
        raise InvalidPortalTokenError from None


def _may_book(application: Application) -> bool:
    return (
        application.booking_invited_at is not None
        and application.status in interviews_service.BOOKABLE_STATUSES
    )


def _current_interview(db: Session, application_id: int) -> tuple[Interview, Slot] | None:
    """The scheduled interview if any, else the latest one that took place (never cancelled)."""
    row = db.execute(
        select(Interview, Slot)
        .join(Slot, Slot.id == Interview.slot_id)
        .where(
            Interview.application_id == application_id,
            Interview.status != InterviewStatus.CANCELLED.value,
        )
        .order_by((Interview.status == InterviewStatus.SCHEDULED.value).desc(), Interview.id.desc())
        .limit(1)
    ).first()
    return (row[0], row[1]) if row else None


def _stage(application: Application, *, upcoming: bool) -> PortalStage:
    invited = application.booking_invited_at is not None
    if application.status == ApplicationStatus.REJECTED.value:
        return PortalStage.CLOSED if invited else PortalStage.RECEIVED
    if application.status == ApplicationStatus.ACCEPTED.value:
        # Same stage as a rejection after an invitation: the outcome is announced by a human.
        # An appointment still to come stays visible.
        return PortalStage.BOOKED if upcoming else PortalStage.CLOSED
    if application.status == ApplicationStatus.INTERVIEW.value:
        return PortalStage.BOOKED
    return PortalStage.INVITED if invited else PortalStage.RECEIVED


def read_application(db: Session, application_id: int) -> PortalApplicationRead:
    application = _get_application(db, application_id)
    candidate = db.get_one(Candidate, application.candidate_id)
    mission = db.get_one(Mission, application.mission_id)
    current = _current_interview(db, application_id)
    upcoming = (
        current is not None
        and current[0].status == InterviewStatus.SCHEDULED.value
        and current[1].ends_at > datetime.now(UTC)
    )
    stage = _stage(application, upcoming=upcoming)
    interview = None
    if stage == PortalStage.BOOKED and current is not None:
        interview = PortalInterviewRead(starts_at=current[1].starts_at, ends_at=current[1].ends_at)
    return PortalApplicationRead(
        first_name=candidate.first_name,
        mission=PortalApplicationMission(
            title=mission.title, start_date=mission.start_date, end_date=mission.end_date
        ),
        stage=stage,
        can_book=_may_book(application),
        interview=interview,
    )


def list_slots(db: Session, application_id: int) -> list[Slot]:
    if not _may_book(_get_application(db, application_id)):
        raise BookingNotAllowedError
    now = datetime.now(UTC)
    return slots_service.list_(
        db, from_=now, to=now + SLOTS_WINDOW, free_only=True, limit=MAX_SLOTS
    )


def _check_booking(application: Application, slot: Slot) -> None:
    """Runs with both rows locked: the invitation cannot be withdrawn meanwhile."""
    if not _may_book(application):
        raise BookingNotAllowedError
    now = datetime.now(UTC)
    if slot.starts_at < now or slot.ends_at > now + SLOTS_WINDOW:  # same window as `list_slots`
        raise SlotUnavailableError


def book(db: Session, application_id: int, slot_id: int) -> PortalInterviewRead:
    """`application_id` comes from the token, never from the request body."""
    # Checked first, so that someone not invited learns nothing about the slots.
    if not _may_book(_get_application(db, application_id)):
        raise BookingNotAllowedError
    try:
        interview = interviews_service.create(
            db,
            InterviewCreate(application_id=application_id, slot_id=slot_id),
            booked_via=BookedVia.PORTAL,
            check=_check_booking,
        )
    except (
        interviews_service.SlotAlreadyBookedError,
        interviews_service.InterviewReferenceNotFoundError,
    ):
        raise SlotUnavailableError from None
    slot = slots_service.get(db, interview.slot_id)
    return PortalInterviewRead(starts_at=slot.starts_at, ends_at=slot.ends_at)
