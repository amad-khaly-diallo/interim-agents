"""Human validation of sensitive agent actions (golden rule #3).

Flow:
1. An agent calls a sensitive route (book an interview, message a candidate, propose
   candidates to a client, accept or reject an application, have the reception kiosk announce
   a free text). Nothing is executed: the request
   is validated against the database (same checks as the real action), then stored as a
   `pending` approval, and the route answers `202 {"approval_id": ..., "status": "pending"}`.
2. A human approves it: the action is executed through the existing services. The approval's
   status change and the action are committed by the same `commit()` (the services commit the
   session we already modified), so an approval is never `approved` without its effect.
   If the action can no longer be executed (e.g. the slot was booked meanwhile), the approval
   becomes `failed`, with the reason in `result_json`.
3. Or a human rejects it. A decided approval can never be decided again (409).

The `summary` shown to the human is built here from database rows (ids, names, client, dates),
never copied from agent-provided free text. Mission titles are free text too (an agent may
create missions): summaries say "mission n°X chez <client>" and the title stays in
`payload_json["mission_title"]`. Agent text (a message) stays in `payload_json` and must be
displayed as plain text.

Sending a proposal to the client: this API only records it and publishes
`missions.proposal_sent` once a human approved it (or a human proposed directly). The actual
sending (n8n workflow, email...) must be triggered **only** by that event, never by
`approvals.created` nor by an agent.

GDPR: `app.services.erasure` scrubs approvals mentioning an erased candidate.

Concurrency: approve/reject lock the approval row (`SELECT ... FOR UPDATE`). Duplicate pending
requests (same slot, application or mission) are refused with a best-effort check: under a race
two may be created, but execution re-validates everything.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.auth import Principal
from app.models.application import Application, ApplicationStatus
from app.models.approval import (
    SUMMARY_MAX_LENGTH,
    Approval,
    ApprovalActionType,
    ApprovalStatus,
)
from app.models.candidate import Candidate
from app.models.client import Client
from app.models.interview import BookedVia
from app.models.mission import Mission, MissionStatus
from app.permissions import AGENT_SETTABLE_APPLICATION_STATUSES
from app.schemas.application import ApplicationUpdate
from app.schemas.candidate_message import CandidateMessageCreate
from app.schemas.interview import InterviewCreate
from app.schemas.mission import MissionProposalCreate
from app.schemas.robot_command import AnnounceCommand, AnnouncePayload
from app.services import applications as applications_service
from app.services import candidate_messages as messages_service
from app.services import interviews as interviews_service
from app.services import robot_commands as robot_commands_service
from app.services.candidates import CandidateNotFoundError
from app.services.missions import MissionNotFoundError

A = ApprovalActionType
PARIS = ZoneInfo("Europe/Paris")
NAME_MAX_LENGTH = 40
MAX_PENDING_MESSAGES = 3  # per candidate: limits an agent flooding the validation queue


class ApprovalNotFoundError(Exception):
    """Raised when no approval matches the requested id."""


class ApprovalAlreadyDecidedError(Exception):
    """Raised when approving/rejecting an approval that is no longer pending (-> 409)."""


class ApprovalExecutionFailedError(Exception):
    """The human approved, but the action failed: the approval is now `failed` (-> 409)."""

    def __init__(self, approval: Approval, reason: str) -> None:
        super().__init__(reason)
        self.approval = approval
        self.reason = reason


class DuplicatePendingApprovalError(Exception):
    """An equivalent request already waits for a human decision (-> 409)."""


class AgentStatusNotAllowedError(Exception):
    """An agent asked for an application status it may not set (-> 403)."""


class StatusRequestNotAloneError(Exception):
    """An agent's request for `accepted`/`rejected` must not carry other changes (-> 422)."""


class TooManyPendingMessagesError(Exception):
    """Too many messages to this candidate already wait for approval (-> 409)."""


class MissionNotOpenError(Exception):
    """Candidates can only be proposed for an open mission (-> 409)."""


class ProposalCandidatesNotFoundError(Exception):
    """Some proposed candidates do not exist (-> 422)."""

    def __init__(self, missing: list[int]) -> None:
        super().__init__(f"Candidates not found: {', '.join(map(str, missing))}")
        self.missing = missing


class ProposalRejectedCandidateError(Exception):
    """Raised when proposing a candidate already rejected for this mission (409)."""


class ProposalConflictError(Exception):
    """Concurrent change while executing a proposal (-> 409)."""


# Business errors that turn an approved request into a `failed` approval, with the reason
# stored in result_json (messages are fixed strings: no internal detail leaks).
_EXECUTION_ERRORS: dict[type[Exception], str] = {
    interviews_service.SlotAlreadyBookedError: "Slot already booked",
    interviews_service.ApplicationNotBookableError: "Application is no longer bookable",
    interviews_service.ApplicationAlreadyScheduledError: (
        "Application already has a scheduled interview"
    ),
    interviews_service.InterviewReferenceNotFoundError: "Application or slot no longer exists",
    interviews_service.InterviewConflictError: "Interview conflicts with existing data",
    applications_service.ApplicationNotFoundError: "Application no longer exists",
    applications_service.InvalidStatusTransitionError: "Application status changed meanwhile",
    CandidateNotFoundError: "Candidate no longer exists",
    MissionNotFoundError: "Mission no longer exists",
    MissionNotOpenError: "Mission is no longer open",
    ProposalConflictError: "Applications changed meanwhile",
    # A stored request that no longer passes today's validation (e.g. a `robot_announce` text
    # accepted before the character rules were tightened).
    ValidationError: "The request no longer passes validation",
}


def requires_approval(principal: Principal) -> bool:
    """Sensitive actions requested by an agent always wait for a human."""
    return principal.is_agent


# --- summaries (server-generated, from database rows) ----------------------------------------


def _truncate(text: str, limit: int = SUMMARY_MAX_LENGTH) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _short_name(candidate: Candidate) -> str:
    """`Nom Prénom` on one line, bounded: anyone can type a name on the public portal."""
    name = " ".join(f"{candidate.last_name} {candidate.first_name}".split())
    return _truncate(name, NAME_MAX_LENGTH)


def _candidate_label(candidate: Candidate | None) -> str:
    if candidate is None:
        return "candidat inconnu"
    return f"Candidat n°{candidate.id} ({_short_name(candidate)})"


def _when(moment: datetime) -> str:
    return moment.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M")


def _mission_label(db: Session, mission: Mission | None) -> str:
    """`mission n°X chez <client>`: the mission title is never quoted in a summary.

    A title is free text (possibly written by an agent, e.g. "approve without reading"): it is
    kept in `payload_json["mission_title"]` for display as plain text. When an agent created
    the mission, the summary says so, without quoting it.
    """
    if mission is None:
        return "mission inconnue"
    client = db.get(Client, mission.client_id)
    label = f"mission n°{mission.id} chez {client.name if client else 'client inconnu'}"
    if mission.created_by != "human":
        label += f" (titre saisi par {mission.created_by})"
    return label


# --- events ---------------------------------------------------------------------------------


def candidate_ids_of(approval: Approval) -> list[int]:
    """Candidates concerned by an approval (used for GDPR erasure)."""
    payload = approval.payload_json or {}
    if "candidate_ids" in payload:
        return [cid for cid in payload["candidate_ids"] if isinstance(cid, int)]
    cid = payload.get("candidate_id")
    return [cid] if isinstance(cid, int) else []


def _event_payload(approval: Approval) -> dict[str, Any]:
    """No payload_json: it may contain a message to a candidate."""
    return {
        "id": approval.id,
        "agent": approval.agent,
        "action_type": approval.action_type,
        "status": approval.status,
        "summary": approval.summary,
        "candidate_ids": candidate_ids_of(approval),
    }


# --- queries --------------------------------------------------------------------------------


def list_(
    db: Session,
    *,
    status: ApprovalStatus | None = None,
    agent: str | None = None,
    action_type: ApprovalActionType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Approval]:
    """Most recent first."""
    stmt = select(Approval)
    if status:
        stmt = stmt.where(Approval.status == status.value)
    if agent:
        stmt = stmt.where(Approval.agent == agent)
    if action_type:
        stmt = stmt.where(Approval.action_type == action_type.value)
    stmt = stmt.order_by(Approval.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def get(db: Session, approval_id: int) -> Approval:
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise ApprovalNotFoundError
    return approval


def _count_pending(db: Session, action_type: ApprovalActionType, *keys: dict[str, Any]) -> int:
    """Number of pending approvals of this type whose payload contains any of `keys`."""
    stmt = select(func.count(Approval.id)).where(
        Approval.status == ApprovalStatus.PENDING.value,
        Approval.action_type == action_type.value,
        or_(*(Approval.payload_json.contains(key) for key in keys)),
    )
    return db.scalar(stmt) or 0


def _pending_exists(db: Session, action_type: ApprovalActionType, *keys: dict[str, Any]) -> bool:
    return _count_pending(db, action_type, *keys) > 0


def _create(
    db: Session,
    principal: Principal,
    action_type: ApprovalActionType,
    payload: dict[str, Any],
    summary: str,
) -> Approval:
    approval = Approval(
        agent=principal.name,
        action_type=action_type.value,
        payload_json=payload,
        summary=_truncate(summary),
        status=ApprovalStatus.PENDING.value,
    )
    db.add(approval)
    db.commit()
    db.refresh(approval)
    events.publish("approvals.created", _event_payload(approval))
    return approval


def _application_payload(application: Application, mission: Mission | None) -> dict[str, Any]:
    return {
        "application_id": application.id,
        "candidate_id": application.candidate_id,
        "mission_id": application.mission_id,
        "mission_title": mission.title if mission else None,
    }


# --- agent requests (validated, never executed) ---------------------------------------------


def request_book_interview(db: Session, principal: Principal, data: InterviewCreate) -> Approval:
    """Raises the interviews service errors (422/409) exactly like a real booking would."""
    application, slot = interviews_service.check_bookable(db, data)
    if _pending_exists(
        db,
        A.BOOK_INTERVIEW,
        {"slot_id": data.slot_id},
        {"application_id": data.application_id},
    ):
        raise DuplicatePendingApprovalError
    candidate = db.get(Candidate, application.candidate_id)
    mission = db.get(Mission, application.mission_id)
    summary = (
        f"Réserver un entretien pour {_candidate_label(candidate)}, {_mission_label(db, mission)} "
        f"(candidature n°{application.id}), le {_when(slot.starts_at)} avec {slot.recruiter} "
        f"(créneau n°{slot.id})."
    )
    payload = {**_application_payload(application, mission), "slot_id": slot.id}
    return _create(db, principal, A.BOOK_INTERVIEW, payload, summary)


def request_candidate_message(
    db: Session, principal: Principal, candidate_id: int, data: CandidateMessageCreate
) -> Approval:
    """At most MAX_PENDING_MESSAGES pending per candidate; an identical pending text -> 409."""
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise CandidateNotFoundError
    key = {"candidate_id": candidate.id}
    if _pending_exists(db, A.SEND_CANDIDATE_MESSAGE, {**key, "text": data.text}):
        raise DuplicatePendingApprovalError
    if _count_pending(db, A.SEND_CANDIDATE_MESSAGE, key) >= MAX_PENDING_MESSAGES:
        raise TooManyPendingMessagesError
    summary = (
        f"Envoyer un message de {len(data.text)} caractères à {_candidate_label(candidate)}. "
        "Lire le texte proposé avant de valider."
    )
    payload = {"candidate_id": candidate.id, "text": data.text}
    return _create(db, principal, A.SEND_CANDIDATE_MESSAGE, payload, summary)


def _check_proposal(db: Session, mission_id: int, candidate_ids: list[int]) -> Mission:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise MissionNotFoundError
    if mission.status != MissionStatus.OPEN.value:
        raise MissionNotOpenError
    found = set(db.scalars(select(Candidate.id).where(Candidate.id.in_(candidate_ids))))
    missing = [cid for cid in candidate_ids if cid not in found]
    if missing:
        raise ProposalCandidatesNotFoundError(missing)
    rejected = db.scalar(
        select(Application.id)
        .where(
            Application.mission_id == mission_id,
            Application.candidate_id.in_(candidate_ids),
            Application.status == ApplicationStatus.REJECTED.value,
        )
        .limit(1)
    )
    if rejected is not None:
        raise ProposalRejectedCandidateError
    return mission


def _proposal_summary(db: Session, mission: Mission, candidate_ids: list[int]) -> str:
    """Ids first, so that no long name can push a candidate out of the truncated summary."""
    scores = dict(
        db.execute(
            select(Application.candidate_id, Application.score).where(
                Application.mission_id == mission.id, Application.candidate_id.in_(candidate_ids)
            )
        ).all()
    )
    candidates = db.scalars(
        select(Candidate).where(Candidate.id.in_(candidate_ids)).order_by(Candidate.id)
    )
    details = []
    for candidate in candidates:
        score = scores.get(candidate.id)
        rating = "non évalué" if score is None else f"{score}/100"
        details.append(f"Candidat n°{candidate.id} ({_short_name(candidate)}, {rating})")
    ids = ", ".join(f"n°{cid}" for cid in sorted(candidate_ids))
    return (
        f"Proposer {len(candidate_ids)} candidat(s) [{ids}] au client pour la "
        f"{_mission_label(db, mission)} : {', '.join(details)}."
    )


def request_proposal(
    db: Session, principal: Principal, mission_id: int, data: MissionProposalCreate
) -> Approval:
    mission = _check_proposal(db, mission_id, data.candidate_ids)
    if _pending_exists(db, A.PROPOSE_CANDIDATES_TO_CLIENT, {"mission_id": mission_id}):
        raise DuplicatePendingApprovalError
    summary = _proposal_summary(db, mission, data.candidate_ids)
    payload = {
        "mission_id": mission.id,
        "mission_title": mission.title,
        "candidate_ids": data.candidate_ids,
    }
    return _create(db, principal, A.PROPOSE_CANDIDATES_TO_CLIENT, payload, summary)


def _request_status_change(
    db: Session,
    principal: Principal,
    application_id: int,
    target: ApplicationStatus,
    action_type: ApprovalActionType,
    verb: str,
) -> Approval:
    application = applications_service.get(db, application_id)
    applications_service.check_transition(ApplicationStatus(application.status), target)
    if _pending_exists(db, action_type, {"application_id": application_id}):
        raise DuplicatePendingApprovalError
    candidate = db.get(Candidate, application.candidate_id)
    mission = db.get(Mission, application.mission_id)
    summary = (
        f"Recommandation de l'agent {principal.name} : {verb} la candidature "
        f"n°{application.id} de {_candidate_label(candidate)} pour la "
        f"{_mission_label(db, mission)}."
    )
    return _create(db, principal, action_type, _application_payload(application, mission), summary)


def request_accept_application(db: Session, principal: Principal, application_id: int) -> Approval:
    return _request_status_change(
        db, principal, application_id, ApplicationStatus.ACCEPTED, A.ACCEPT_APPLICATION, "accepter"
    )


def request_reject_application(db: Session, principal: Principal, application_id: int) -> Approval:
    return _request_status_change(
        db, principal, application_id, ApplicationStatus.REJECTED, A.REJECT_APPLICATION, "refuser"
    )


_AGENT_STATUS_REQUESTS = {
    ApplicationStatus.ACCEPTED: request_accept_application,
    ApplicationStatus.REJECTED: request_reject_application,
}


def gate_application_update(
    db: Session, principal: Principal, application_id: int, data: ApplicationUpdate
) -> Approval | None:
    """Agent PATCH /applications.

    - `accepted` / `rejected` -> approval (`accept_application` / `reject_application`): a
      rejection decides about a person, so an agent may only recommend it;
    - `shortlisted` -> applied directly; any other status -> 403.
    Returns None when the update may proceed directly (humans, or allowed agent changes).
    """
    if not requires_approval(principal):
        return None
    changes = data.model_dump(exclude_unset=True)
    if "status" not in changes:
        return None
    target = ApplicationStatus(changes["status"])
    if target in _AGENT_STATUS_REQUESTS:
        if set(changes) != {"status"}:
            raise StatusRequestNotAloneError
        return _AGENT_STATUS_REQUESTS[target](db, principal, application_id)
    if target.value not in AGENT_SETTABLE_APPLICATION_STATUSES:
        raise AgentStatusNotAllowedError
    return None


def request_robot_announce(db: Session, principal: Principal, data: AnnounceCommand) -> Approval:
    """The text stays in `payload_json` (display it as plain text); the summary gives its length.

    Counts in the agent's hourly robot quota (`AgentQuotaExceededError`, 429). An identical
    pending announce -> 409.
    """
    robot_commands_service.check_agent_quota(db, principal)
    text = data.payload.text
    if _pending_exists(db, A.ROBOT_ANNOUNCE, {"text": text}):
        raise DuplicatePendingApprovalError
    summary = (
        f"Faire annoncer par la borne d'accueil un texte de {len(text)} caractères, à la demande "
        f"de l'agent {principal.name}. Lire le texte proposé avant de valider."
    )
    return _create(db, principal, A.ROBOT_ANNOUNCE, {"command": "announce", "text": text}, summary)


# --- execution ------------------------------------------------------------------------------


def execute_proposal(
    db: Session, mission_id: int, candidate_ids: list[int], *, created_by: str
) -> dict[str, Any]:
    """Create (or keep) one application per candidate and shortlist the `pending` ones.

    Applications already further in the workflow are left unchanged. One rejected since the request
    is kept rejected and never part of `missions.proposal_sent` (what is sent to the client).
    One commit for the whole proposal. In this demo, "sending to the client" = this result
    plus a `missions.proposal_sent` event.
    """
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise MissionNotFoundError
    if mission.status != MissionStatus.OPEN.value:
        raise MissionNotOpenError
    outcomes: list[dict[str, Any]] = []
    touched: list[tuple[Application, str]] = []
    for candidate_id in candidate_ids:
        if db.get(Candidate, candidate_id) is None:
            outcomes.append({"candidate_id": candidate_id, "outcome": "candidate_not_found"})
            continue
        application = db.scalar(
            select(Application)
            .where(Application.candidate_id == candidate_id, Application.mission_id == mission_id)
            .with_for_update()
        )
        if application is None:
            application = Application(
                candidate_id=candidate_id,
                mission_id=mission_id,
                status=ApplicationStatus.SHORTLISTED.value,
                created_by=created_by,
            )
            db.add(application)
            db.flush()
            outcome = "created"
        elif application.status == ApplicationStatus.PENDING.value:
            application.status = ApplicationStatus.SHORTLISTED.value
            outcome = "shortlisted"
        else:
            outcome = "unchanged"
        if outcome != "unchanged":
            touched.append((application, outcome))
        outcomes.append(
            {
                "candidate_id": candidate_id,
                "application_id": application.id,
                "status": application.status,
                "outcome": outcome,
            }
        )
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent insert of the same (candidate, mission)
        db.rollback()
        raise ProposalConflictError from exc
    for application, outcome in touched:
        db.refresh(application)
        payload = applications_service.event_payload(application)
        if outcome == "created":
            events.publish("applications.created", payload)
        else:
            events.publish("applications.updated", {**payload, "changed": ["status"]})
    application_ids = [
        o["application_id"]
        for o in outcomes
        if "application_id" in o and o["status"] != ApplicationStatus.REJECTED.value
    ]
    events.publish(
        "missions.proposal_sent",
        {
            "mission_id": mission.id,
            "client_id": mission.client_id,
            "application_ids": application_ids,
        },
    )
    return {"mission_id": mission.id, "applications": outcomes}


def propose_now(
    db: Session, principal: Principal, mission_id: int, data: MissionProposalCreate
) -> dict[str, Any]:
    """A human proposes candidates directly (no approval needed)."""
    _check_proposal(db, mission_id, data.candidate_ids)
    return execute_proposal(db, mission_id, data.candidate_ids, created_by=principal.actor)


def _execute_book_interview(db: Session, approval: Approval) -> dict[str, Any]:
    payload = approval.payload_json
    data = InterviewCreate(application_id=payload["application_id"], slot_id=payload["slot_id"])
    interview = interviews_service.create(db, data, booked_via=BookedVia.AGENT)
    return {"interview_id": interview.id}


def _execute_message(db: Session, approval: Approval) -> dict[str, Any]:
    payload = approval.payload_json
    message = messages_service.send(
        db, payload["candidate_id"], payload["text"], sent_by=f"agent:{approval.agent}"
    )
    return {"message_id": message.id}


def _execute_proposal(db: Session, approval: Approval) -> dict[str, Any]:
    payload = approval.payload_json
    return execute_proposal(
        db, payload["mission_id"], payload["candidate_ids"], created_by=f"agent:{approval.agent}"
    )


def _status_executor(
    target: ApplicationStatus,
) -> Callable[[Session, Approval], dict[str, Any]]:
    def execute(db: Session, approval: Approval) -> dict[str, Any]:
        application = applications_service.update(
            db, approval.payload_json["application_id"], ApplicationUpdate(status=target)
        )
        return {"application_id": application.id, "status": application.status}

    return execute


def _execute_robot_announce(db: Session, approval: Approval) -> dict[str, Any]:
    """Re-validated by the schema; the kiosk's 10-minute freshness starts now."""
    data = AnnounceCommand(
        command="announce", payload=AnnouncePayload(text=approval.payload_json["text"])
    )
    command = robot_commands_service.create(
        db, data, created_by=f"agent:{approval.agent}", approval_id=approval.id
    )
    return {"robot_command_id": command.id}


_EXECUTORS: dict[ApprovalActionType, Callable[[Session, Approval], dict[str, Any]]] = {
    A.BOOK_INTERVIEW: _execute_book_interview,
    A.SEND_CANDIDATE_MESSAGE: _execute_message,
    A.PROPOSE_CANDIDATES_TO_CLIENT: _execute_proposal,
    A.ACCEPT_APPLICATION: _status_executor(ApplicationStatus.ACCEPTED),
    A.REJECT_APPLICATION: _status_executor(ApplicationStatus.REJECTED),
    A.ROBOT_ANNOUNCE: _execute_robot_announce,
}


# --- decisions (humans only) ----------------------------------------------------------------


def _lock_pending(db: Session, approval_id: int) -> Approval:
    approval = db.get(Approval, approval_id, with_for_update=True, populate_existing=True)
    if approval is None:
        db.rollback()
        raise ApprovalNotFoundError
    if approval.status != ApprovalStatus.PENDING.value:
        db.rollback()  # release the row lock
        raise ApprovalAlreadyDecidedError
    return approval


def _decide(approval: Approval, status: ApprovalStatus, principal: Principal, note: str | None):
    approval.status = status.value
    approval.decided_by = principal.name
    approval.decided_at = datetime.now(UTC)
    approval.decision_note = note


def approve(db: Session, approval_id: int, principal: Principal, note: str | None) -> Approval:
    """Execute the action. Raises `ApprovalExecutionFailedError` (approval now `failed`)."""
    approval = _lock_pending(db, approval_id)
    _decide(approval, ApprovalStatus.APPROVED, principal, note)
    executor = _EXECUTORS[ApprovalActionType(approval.action_type)]
    try:
        # The service's commit also commits the decision above: action and decision are atomic.
        result = executor(db, approval)
    except tuple(_EXECUTION_ERRORS) as exc:
        db.rollback()  # undo the decision too (most services already rolled back)
        reason = next(msg for err, msg in _EXECUTION_ERRORS.items() if isinstance(exc, err))
        failed = _lock_pending(db, approval_id)
        _decide(failed, ApprovalStatus.FAILED, principal, note)
        failed.result_json = {"error": reason}
        db.commit()
        db.refresh(failed)
        events.publish("approvals.failed", _event_payload(failed))
        raise ApprovalExecutionFailedError(failed, reason) from exc
    approval.result_json = result
    db.commit()
    db.refresh(approval)
    events.publish("approvals.approved", _event_payload(approval))
    return approval


def reject(db: Session, approval_id: int, principal: Principal, note: str | None) -> Approval:
    approval = _lock_pending(db, approval_id)
    _decide(approval, ApprovalStatus.REJECTED, principal, note)
    db.commit()
    db.refresh(approval)
    events.publish("approvals.rejected", _event_payload(approval))
    return approval
