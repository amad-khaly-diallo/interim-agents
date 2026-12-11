"""Business logic of the reception kiosk commands (table `robot_commands`).

- The text displayed / spoken is **composed here** from a validated payload (fixed sentences
  for `greet` and `guide`, empty for `idle`). Only `announce` carries free text: a human may
  create it directly, an agent only through a `robot_announce` approval
  (`app.services.approvals.request_robot_announce`).
- `greet`: agents may only give an `interview_id` (an interview of today, Europe/Paris, not
  cancelled); the first name is read from the database (first word of `first_name`, same filter
  as a typed name; if it does not pass, the greeting has no name). `payload_json` then keeps
  `{"interview_id"}` only, never the name. Humans may also type a `name`.
- Quota: at most `AGENT_HOURLY_LIMIT` commands per agent per sliding hour, counted in the
  database (commands created directly by the agent + `robot_announce` approvals it requested,
  whatever their outcome). Best effort: two simultaneous requests may both pass the last slot.
- Freshness: a command still `pending` after `PENDING_TTL` becomes `expired` (nobody wants to be
  greeted an hour after arriving). Expiry is applied lazily, before every read and before a
  status change. Times are compared with the database clock (`now()`), like `created_at`.
- Retention (GDPR): finished commands (`done` / `failed` / `expired`) older than
  `RETENTION` lose their payload (`{}`) and text (`[effacé]`); the agent journal rows of the
  `robot_command` tool (or of `POST /robot/commands`) older than `RETENTION` lose their input and
  output (the row, agent, status code and dates stay). Run at startup (`app.main`) and lazily
  with `expire_stale`, at most once per `PURGE_INTERVAL_SECONDS`. Matching events are also
  removed from the in-memory SSE history.
- Events on the main bus: `robot_commands.created` (minimal kiosk fields + `created_by` and
  `approval_id` for the dashboard), `robot_commands.updated` (id, command, status) and
  `robot_commands.purged` (count).
"""

import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, null, or_, select, update
from sqlalchemy.orm import Session

from app import events
from app.auth import Principal
from app.models.agent_action import AgentAction
from app.models.application import Application
from app.models.approval import Approval, ApprovalActionType
from app.models.candidate import Candidate
from app.models.interview import Interview, InterviewStatus
from app.models.robot_command import RobotCommand, RobotCommandStatus, RobotCommandType
from app.models.slot import Slot
from app.schemas.common import clean_text
from app.schemas.robot_command import (
    AnnounceCommand,
    GreetCommand,
    GuideCommand,
    IdleCommand,
    KioskCommandRead,
    RobotDestination,
    first_name_or_none,
)

PENDING_TTL = timedelta(minutes=10)
AGENT_HOURLY_LIMIT = 20
QUOTA_WINDOW = timedelta(hours=1)
KIOSK_BATCH = 20
PARIS = ZoneInfo("Europe/Paris")

RETENTION = timedelta(hours=24)
PURGE_INTERVAL_SECONDS = 60.0
ERASED_TEXT = "[effacé]"
PURGED_ACTION_MARKER = {"_purged": "robot command retention 24h"}
ROBOT_TOOL = "robot_command"
ROBOT_PATHS = ("/robot/commands", "/robot/commands/")
FINISHED = (
    RobotCommandStatus.DONE.value,
    RobotCommandStatus.FAILED.value,
    RobotCommandStatus.EXPIRED.value,
)

CREATED = "robot_commands.created"
UPDATED = "robot_commands.updated"
PURGED = "robot_commands.purged"
# The only fields of `robot_commands.created` forwarded to the kiosk (`/kiosk/stream`).
KIOSK_FIELDS = ("id", "command", "text", "destination", "created_at")

DESTINATION_LABELS: dict[RobotDestination, str] = {
    RobotDestination.ACCUEIL: "l'accueil",
    RobotDestination.SALLE_ATTENTE: "la salle d'attente",
    RobotDestination.SALLE_ENTRETIEN_1: "la salle d'entretien 1",
    RobotDestination.SALLE_ENTRETIEN_2: "la salle d'entretien 2",
    RobotDestination.BUREAU_RECRUTEMENT: "le bureau du recrutement",
}

GREET_TEXT = "Bonjour {name}, bienvenue chez I-Interim. Installez-vous, un conseiller arrive."
GREET_TEXT_NO_NAME = "Bonjour, bienvenue chez I-Interim. Installez-vous, un conseiller arrive."
GUIDE_TEXT = "Suivez-moi, je vous accompagne vers {label}."

AnyCommand = GreetCommand | GuideCommand | AnnounceCommand | IdleCommand


class RobotCommandNotFoundError(Exception):
    """No command with this id (-> 404)."""


class RobotCommandNotPendingError(Exception):
    """Only a `pending` command can be marked done / failed (-> 409)."""


class AgentQuotaExceededError(Exception):
    """The agent already asked for AGENT_HOURLY_LIMIT commands this hour (-> 429)."""


class AgentGreetByNameError(Exception):
    """An agent may only greet by `interview_id`, never by a typed name (-> 403)."""


class InterviewNotFoundError(Exception):
    """`greet.interview_id` matches no interview (-> 404)."""


class InterviewNotGreetableError(Exception):
    """The interview is cancelled or not scheduled today, Europe/Paris (-> 422)."""


# --- composition ----------------------------------------------------------------------------


def _today_paris() -> datetime:
    return datetime.now(PARIS)


def first_name_of_interview(db: Session, interview_id: int) -> str | None:
    """First name of the candidate of a today's, non-cancelled interview (None if unusable).

    Raises `InterviewNotFoundError` / `InterviewNotGreetableError`.
    """
    row = db.execute(
        select(Interview.status, Slot.starts_at, Candidate.first_name)
        .join(Slot, Slot.id == Interview.slot_id)
        .join(Application, Application.id == Interview.application_id)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .where(Interview.id == interview_id)
    ).first()
    if row is None:
        raise InterviewNotFoundError
    status, starts_at, first_name = row
    if status == InterviewStatus.CANCELLED.value:
        raise InterviewNotGreetableError("This interview is cancelled")
    if starts_at.astimezone(PARIS).date() != _today_paris().date():
        raise InterviewNotGreetableError("This interview is not scheduled today")
    words = clean_text(first_name or "").split()
    return first_name_or_none(words[0]) if words else None


def compose(db: Session, data: AnyCommand) -> tuple[dict[str, Any], str]:
    """(payload_json, text) of a validated command. The text never comes from the caller,
    except the body of an `announce` (validated, single line, 200 characters at most)."""
    match data:
        case GreetCommand(payload=payload) if payload.interview_id is not None:
            name = first_name_of_interview(db, payload.interview_id)
            text = GREET_TEXT.format(name=name) if name else GREET_TEXT_NO_NAME
            return {"interview_id": payload.interview_id}, text
        case GreetCommand(payload=payload):
            return {"name": payload.name}, GREET_TEXT.format(name=payload.name)
        case GuideCommand(payload=payload):
            label = DESTINATION_LABELS[payload.destination]
            return {"destination": payload.destination.value}, GUIDE_TEXT.format(label=label)
        case AnnounceCommand(payload=payload):
            return {"text": payload.text}, payload.text
        case IdleCommand():
            return {}, ""
    raise TypeError(f"Unknown robot command: {data!r}")  # pragma: no cover


def destination_of(command: RobotCommand) -> str | None:
    if command.command != RobotCommandType.GUIDE.value:
        return None
    destination = (command.payload_json or {}).get("destination")
    return destination if isinstance(destination, str) else None


def kiosk_view(command: RobotCommand) -> KioskCommandRead:
    return KioskCommandRead(
        id=command.id,
        command=RobotCommandType(command.command),
        text=command.text,
        destination=destination_of(command),
        created_at=command.created_at,
    )


# --- events ---------------------------------------------------------------------------------


def _created_payload(command: RobotCommand) -> dict[str, Any]:
    return {
        **kiosk_view(command).model_dump(mode="json"),
        "status": command.status,
        "created_by": command.created_by,
        "approval_id": command.approval_id,
    }


def _updated_payload(command_id: int, command: str, status: str) -> dict[str, Any]:
    return {"id": command_id, "command": command, "status": status}


def kiosk_event(event: events.Event) -> events.Event | None:
    """Projection of the main bus for the kiosk: `robot_commands.created` only, minimal fields."""
    if event.type != CREATED:
        return None
    data = {key: event.data.get(key) for key in KIOSK_FIELDS}
    return events.Event(id=event.id, type=event.type, data=data, at=event.at)


# --- quota ----------------------------------------------------------------------------------


def agent_usage(db: Session, principal: Principal) -> int:
    """Commands created directly by this agent + `robot_announce` it requested, last hour."""
    since = func.now() - QUOTA_WINDOW
    direct = db.scalar(
        select(func.count(RobotCommand.id)).where(
            RobotCommand.created_by == principal.actor,
            RobotCommand.approval_id.is_(None),
            RobotCommand.created_at > since,
        )
    )
    requested = db.scalar(
        select(func.count(Approval.id)).where(
            Approval.agent == principal.name,
            Approval.action_type == ApprovalActionType.ROBOT_ANNOUNCE.value,
            Approval.created_at > since,
        )
    )
    return (direct or 0) + (requested or 0)


def check_agent_quota(db: Session, principal: Principal) -> None:
    """Humans are not limited. Raises `AgentQuotaExceededError`."""
    if principal.is_agent and agent_usage(db, principal) >= AGENT_HOURLY_LIMIT:
        raise AgentQuotaExceededError


# --- retention (GDPR) -----------------------------------------------------------------------

_purge_lock = threading.Lock()
_last_purge: float | None = None


def purge_expired_data(db: Session) -> int:
    """Erase the payload and text of finished commands older than RETENTION, and the content of
    the matching agent journal rows. Returns the number of commands erased (commits)."""
    erased = db.scalars(
        update(RobotCommand)
        .where(
            RobotCommand.status.in_(FINISHED),
            RobotCommand.created_at < func.now() - RETENTION,
            or_(RobotCommand.text != ERASED_TEXT, RobotCommand.payload_json != {}),
        )
        .values(payload_json={}, text=ERASED_TEXT)
        .returning(RobotCommand.id)
        .execution_options(synchronize_session="fetch")
    ).all()
    db.execute(
        update(AgentAction)
        .where(
            or_(AgentAction.tool == ROBOT_TOOL, AgentAction.path.in_(ROBOT_PATHS)),
            AgentAction.created_at < func.now() - RETENTION,
            or_(
                AgentAction.input_json.is_(None),
                ~AgentAction.input_json.contains(PURGED_ACTION_MARKER),
                AgentAction.output_json.is_not(None),
            ),
        )
        .values(input_json=dict(PURGED_ACTION_MARKER), output_json=null())
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if erased:
        ids = set(erased)
        events.forget(lambda e: e.type.startswith("robot_commands.") and e.data.get("id") in ids)
        events.publish(PURGED, {"count": len(ids)})
    return len(erased)


def purge_if_due(db: Session, *, force: bool = False) -> int:
    """`purge_expired_data` at most once per PURGE_INTERVAL_SECONDS (per process)."""
    global _last_purge
    now = time.monotonic()
    with _purge_lock:
        if not force and _last_purge is not None and now - _last_purge < PURGE_INTERVAL_SECONDS:
            return 0
        _last_purge = now
    return purge_expired_data(db)


def reset_purge_clock() -> None:
    """Tests only: the next `purge_if_due` runs."""
    global _last_purge
    with _purge_lock:
        _last_purge = None


# --- expiry ---------------------------------------------------------------------------------


def expire_stale(db: Session) -> int:
    """Mark `expired` every command pending for more than PENDING_TTL (then run the retention
    purge if due). Returns the number of commands expired."""
    purge_if_due(db)
    rows = db.execute(
        update(RobotCommand)
        .where(
            RobotCommand.status == RobotCommandStatus.PENDING.value,
            RobotCommand.created_at < func.now() - PENDING_TTL,
        )
        .values(status=RobotCommandStatus.EXPIRED.value)
        .returning(RobotCommand.id, RobotCommand.command)
        .execution_options(synchronize_session="fetch")
    ).all()
    if not rows:
        return 0
    db.commit()
    for command_id, command in rows:
        events.publish(
            UPDATED, _updated_payload(command_id, command, RobotCommandStatus.EXPIRED.value)
        )
    return len(rows)


# --- commands -------------------------------------------------------------------------------


def create(
    db: Session, data: AnyCommand, *, created_by: str, approval_id: int | None = None
) -> RobotCommand:
    """Store a validated command (`pending`) and publish `robot_commands.created`."""
    payload, text = compose(db, data)
    command = RobotCommand(
        command=data.command,
        payload_json=payload,
        text=text,
        status=RobotCommandStatus.PENDING.value,
        created_by=created_by,
        approval_id=approval_id,
    )
    db.add(command)
    db.commit()
    db.refresh(command)
    events.publish(CREATED, _created_payload(command))
    return command


def create_direct(db: Session, principal: Principal, data: AnyCommand) -> RobotCommand:
    """Human (any command) or agent (never `announce`: see `approvals.request_robot_announce`;
    `greet` by `interview_id` only)."""
    if principal.is_agent and isinstance(data, AnnounceCommand):
        raise ValueError("An agent's announce must go through an approval")
    if principal.is_agent and isinstance(data, GreetCommand) and data.payload.name is not None:
        raise AgentGreetByNameError
    check_agent_quota(db, principal)
    return create(db, data, created_by=principal.actor)


def list_(
    db: Session,
    *,
    status: RobotCommandStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[RobotCommand]:
    """Most recent first (stale pending commands are expired first)."""
    expire_stale(db)
    stmt = select(RobotCommand)
    if status:
        stmt = stmt.where(RobotCommand.status == status.value)
    stmt = stmt.order_by(RobotCommand.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def pending_for_kiosk(db: Session) -> list[KioskCommandRead]:
    """Oldest pending first, at most KIOSK_BATCH, after expiring the stale ones."""
    expire_stale(db)
    stmt = (
        select(RobotCommand)
        .where(RobotCommand.status == RobotCommandStatus.PENDING.value)
        .order_by(RobotCommand.created_at, RobotCommand.id)
        .limit(KIOSK_BATCH)
    )
    return [kiosk_view(command) for command in db.scalars(stmt)]


def complete(db: Session, command_id: int, status: RobotCommandStatus) -> RobotCommand:
    """Kiosk report: `pending` -> `done` | `failed`. A stale command is expired instead (409)."""
    if status not in (RobotCommandStatus.DONE, RobotCommandStatus.FAILED):
        raise ValueError(f"Unsupported kiosk status: {status}")
    expire_stale(db)
    command = db.get(RobotCommand, command_id, with_for_update=True, populate_existing=True)
    if command is None:
        db.rollback()
        raise RobotCommandNotFoundError
    if command.status != RobotCommandStatus.PENDING.value:
        db.rollback()  # release the row lock
        raise RobotCommandNotPendingError
    command.status = status.value
    command.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(command)
    events.publish(UPDATED, _updated_payload(command.id, command.command, command.status))
    return command
