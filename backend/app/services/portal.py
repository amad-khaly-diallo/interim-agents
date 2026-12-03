"""Business logic of the public candidate portal.

A visitor may apply to a published mission, then follow **their** application with the token
received once. They may book an interview only after a human invited them
(`applications.set_booking_invitation`): no agent can open the booking.

Published = open, not finished **and created by a human**: a human publishes a mission by creating
it. A mission created by an agent works as usual in the dashboard but is never listed here,
nor accepted for an application or a booking (an agent must not publish anything publicly).

The invitation is single-use: see `applications.consume_invitation`.

What the candidate sees (`PortalStage`) hides internal decisions: a rejection is shown as
`received` (or `closed` if the person had been invited) until a human tells them, and `closed`
follows every interview once it is over, whatever was decided.

The token is never logged, never part of an event, and only its SHA-256 is stored.
"""

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.auth import HUMAN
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
CONSENT_VERSION = "2026-12-02"  # change it whenever the consent text of the form changes


class InvalidPortalTokenError(Exception):
    """Missing, unknown or expired token: never distinguished (-> 401)."""


class PortalMissionNotOpenError(Exception):
    """Unknown or unpublished mission: never distinguished (-> 409)."""


class BookingNotAllowedError(Exception):
    """No active human invitation, application not bookable or mission unpublished (-> 403)."""


class SlotUnavailableError(Exception):
    """Unknown, taken, past or too distant slot: never distinguished (-> 409)."""


def _today() -> date:
    return datetime.now(PARIS).date()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_token() -> tuple[str, datetime]:
    return secrets.token_urlsafe(32), datetime.now(UTC) + TOKEN_LIFETIME


def _is_published(mission: Mission | None) -> bool:
    """Same rule as `list_missions`."""
    return (
        mission is not None
        and mission.created_by == HUMAN
        and mission.status == MissionStatus.OPEN.value
        and mission.end_date >= _today()
    )


def list_missions(db: Session, *, limit: int, offset: int) -> list[Mission]:
    return missions_service.list_(
        db,
        status=MissionStatus.OPEN,
        ending_from=_today(),
        created_by=HUMAN,
        limit=limit,
        offset=offset,
    )


def _lock_mission(db: Session, mission_id: int) -> Mission | None:
    """FOR SHARE: the mission cannot be closed between our check and our commit."""
    return db.scalar(
        select(Mission)
        .where(Mission.id == mission_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )


def apply(
    db: Session,
    data: PortalApplicationCreate,
    on_created: Callable[[Application], None] | None = None,
) -> PortalAccessCreated:
    """Candidate, application and portal access are created by a single commit.

    An already known email raises `CandidateEmailTakenError`: the existing record is neither
    changed nor exposed (anyone can type someone else's email).
    `on_created` is called once the application is committed (never for the honeypot).
    """
    token, expires_at = _new_token()
    created = PortalAccessCreated(access_token=token, expires_at=expires_at)
    if data.website:  # honeypot: looks like a success, writes nothing
        return created

    mission = _lock_mission(db, data.mission_id)
    if mission is None or not _is_published(mission):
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
                application_id=application.id,
                token_hash=_hash(token),
                expires_at=expires_at,
                consent_at=datetime.now(UTC),
                consent_version=CONSENT_VERSION,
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
    if on_created is not None:
        on_created(application)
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


def _may_book(application: Application, mission: Mission | None) -> bool:
    return (
        application.booking_invited_at is not None
        and application.status in interviews_service.BOOKABLE_STATUSES
        and _is_published(mission)
    )


def _ensure_bookable(db: Session, application_id: int) -> None:
    application = _get_application(db, application_id)
    if not _may_book(application, db.get(Mission, application.mission_id)):
        raise BookingNotAllowedError


def _interviews(db: Session, application_id: int) -> tuple[PortalInterviewRead | None, bool]:
    """Return (the scheduled interview not over yet, is there another non-cancelled one?)."""
    rows = db.execute(
        select(Interview.status, Slot.starts_at, Slot.ends_at)
        .join(Slot, Slot.id == Interview.slot_id)
        .where(
            Interview.application_id == application_id,
            Interview.status != InterviewStatus.CANCELLED.value,
        )
    ).all()
    now = datetime.now(UTC)
    upcoming = None
    over = False
    for status, starts_at, ends_at in rows:
        if status == InterviewStatus.SCHEDULED.value and ends_at > now:
            upcoming = PortalInterviewRead(starts_at=starts_at, ends_at=ends_at)
        else:
            over = True
    return upcoming, over


def _stage(application: Application, *, upcoming: bool, over: bool) -> PortalStage:
    if upcoming:
        return PortalStage.BOOKED
    if over:  # whatever the internal status: the outcome is announced by a human
        return PortalStage.CLOSED
    invited = application.booking_invited_at is not None
    if application.status == ApplicationStatus.REJECTED.value:
        ever_invited = invited or application.booking_invitation_used_at is not None
        return PortalStage.CLOSED if ever_invited else PortalStage.RECEIVED
    if application.status not in interviews_service.BOOKABLE_STATUSES:
        return PortalStage.CLOSED  # interview done, then its row deleted
    return PortalStage.INVITED if invited else PortalStage.RECEIVED


def read_application(db: Session, application_id: int) -> PortalApplicationRead:
    application = _get_application(db, application_id)
    candidate = db.get_one(Candidate, application.candidate_id)
    mission = db.get_one(Mission, application.mission_id)
    interview, over = _interviews(db, application_id)
    return PortalApplicationRead(
        first_name=candidate.first_name,
        mission=PortalApplicationMission(
            title=mission.title, start_date=mission.start_date, end_date=mission.end_date
        ),
        stage=_stage(application, upcoming=interview is not None, over=over),
        can_book=_may_book(application, mission),
        interview=interview,
    )


def list_slots(db: Session, application_id: int) -> list[Slot]:
    _ensure_bookable(db, application_id)
    now = datetime.now(UTC)
    return slots_service.list_(
        db, from_=now, to=now + SLOTS_WINDOW, free_only=True, limit=MAX_SLOTS
    )


def _check_booking(db: Session, application: Application, slot: Slot) -> None:
    """Runs with application and slot locked (then the mission): nothing can change meanwhile."""
    if not _may_book(application, _lock_mission(db, application.mission_id)):
        raise BookingNotAllowedError
    now = datetime.now(UTC)
    if slot.starts_at < now or slot.ends_at > now + SLOTS_WINDOW:  # same window as `list_slots`
        raise SlotUnavailableError


def book(db: Session, application_id: int, slot_id: int) -> PortalInterviewRead:
    """`application_id` comes from the token, never from the request body."""
    # Checked first, so that someone not invited learns nothing about the slots.
    _ensure_bookable(db, application_id)
    try:
        interview = interviews_service.create(
            db,
            InterviewCreate(application_id=application_id, slot_id=slot_id),
            booked_via=BookedVia.PORTAL,
            check=partial(_check_booking, db),
        )
    except (
        interviews_service.SlotAlreadyBookedError,
        interviews_service.InterviewReferenceNotFoundError,
    ):
        raise SlotUnavailableError from None
    slot = slots_service.get(db, interview.slot_id)
    return PortalInterviewRead(starts_at=slot.starts_at, ends_at=slot.ends_at)


def count_expired(db: Session) -> int:
    expired = PortalAccess.expires_at <= datetime.now(UTC)
    return db.scalar(select(func.count()).select_from(PortalAccess).where(expired)) or 0


def purge_expired(db: Session) -> int:
    """Delete the expired accesses (`scripts/purge_portal.py`). Return how many."""
    result = db.execute(delete(PortalAccess).where(PortalAccess.expires_at <= datetime.now(UTC)))
    db.commit()
    return result.rowcount
