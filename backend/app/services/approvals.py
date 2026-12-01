"""Human validation of sensitive agent actions (golden rule #3).

Flow:
1. An agent calls a sensitive route (book an interview, message a candidate, propose candidates
   to a client, accept an application). Nothing is executed: the request is validated against
   the database (same checks as the real action), then stored as a `pending` approval, and the
   route answers `202 {"approval_id": ..., "status": "pending"}`.
2. A human approves it: the action is executed through the existing services. The approval's
   status change and the action are committed by the same `commit()` (the services commit the
   session we already modified), so an approval is never `approved` without its effect.
   If the action can no longer be executed (e.g. the slot was booked meanwhile), the approval
   becomes `failed`, with the reason in `result_json`.
3. Or a human rejects it. A decided approval can never be decided again (409).

The `summary` shown to the human is built here from database rows (names, titles, dates),
never copied from agent-provided free text. Agent text (a message) stays in `payload_json`
and must be displayed as plain text.

Concurrency: approve/reject lock the approval row (`SELECT ... FOR UPDATE`). Duplicate pending
requests (same slot, application or mission) are refused with a best-effort check: under a race
two may be created, but execution re-validates everything.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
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
from app.services import applications as applications_service
from app.services import candidate_messages as messages_service
from app.services import interviews as interviews_service
from app.services.candidates import CandidateNotFoundError
from app.services.missions import MissionNotFoundError

A = ApprovalActionType
PARIS = ZoneInfo("Europe/Paris")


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


class AcceptRequestNotAloneError(Exception):
    """An agent's request for `accepted` must not carry other changes (-> 422)."""


class MissionNotOpenError(Exception):
    """Candidates can only be proposed for an open mission (-> 409)."""


class ProposalCandidatesNotFoundError(Exception):
    """Some proposed candidates do not exist (-> 422)."""

    def __init__(self, missing: list[int]) -> None:
        super().__init__(f"Candidates not found: {', '.join(map(str, missing))}")
        self.missing = missing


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
}


def requires_approval(principal: Principal) -> bool:
    """Sensitive actions requested by an agent always wait for a human."""
    return principal.is_agent


# --- summaries (server-generated, from database rows) ----------------------------------------


def _truncate(text: str, limit: int = SUMMARY_MAX_LENGTH) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _full_name(candidate: Candidate | None) -> str:
    if candidate is None:
        return "candidat inconnu"
    return f"{candidate.first_name} {candidate.last_name} (candidat n°{candidate.id})"


def _when(moment: datetime) -> str:
    return moment.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M")


# --- events ---------------------------------------------------------------------------------


def _event_payload(approval: Approval) -> dict[str, Any]:
    """No payload_json: it may contain a message to a candidate."""
    return {
        "id": approval.id,
        "agent": approval.agent,
        "action_type": approval.action_type,
        "status": approval.status,
        "summary": approval.summary,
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


def _pending_exists(db: Session, action_type: ApprovalActionType, *keys: dict[str, int]) -> bool:
    """Is there a pending approval of this type whose payload contains any of `keys`?"""
    stmt = select(Approval.id).where(
        Approval.status == ApprovalStatus.PENDING.value,
        Approval.action_type == action_type.value,
        or_(*(Approval.payload_json.contains(key) for key in keys)),
    )
    return db.scalar(stmt.limit(1)) is not None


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
    title = mission.title if mission else "?"
    summary = (
        f"Réserver un entretien pour {_full_name(candidate)}, mission « {title} » "
        f"(candidature n°{application.id}), le {_when(slot.starts_at)} avec {slot.recruiter} "
        f"(créneau n°{slot.id})."
    )
    payload = {"application_id": application.id, "slot_id": slot.id}
    return _create(db, principal, A.BOOK_INTERVIEW, payload, summary)


def request_candidate_message(
    db: Session, principal: Principal, candidate_id: int, data: CandidateMessageCreate
) -> Approval:
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise CandidateNotFoundError
    summary = (
        f"Envoyer un message de {len(data.text)} caractères à {_full_name(candidate)}. "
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
    return mission


def request_proposal(
    db: Session, principal: Principal, mission_id: int, data: MissionProposalCreate
) -> Approval:
    mission = _check_proposal(db, mission_id, data.candidate_ids)
    if _pending_exists(db, A.PROPOSE_CANDIDATES_TO_CLIENT, {"mission_id": mission_id}):
        raise DuplicatePendingApprovalError
    client = db.get(Client, mission.client_id)
    candidates = db.scalars(
        select(Candidate).where(Candidate.id.in_(data.candidate_ids)).order_by(Candidate.id)
    )
    names = ", ".join(f"{c.first_name} {c.last_name} (n°{c.id})" for c in candidates)
    summary = (
        f"Proposer {len(data.candidate_ids)} candidat(s) au client "
        f"{client.name if client else '?'} pour la mission « {mission.title} » "
        f"(n°{mission.id}) : {names}."
    )
    payload = {"mission_id": mission.id, "candidate_ids": data.candidate_ids}
    return _create(db, principal, A.PROPOSE_CANDIDATES_TO_CLIENT, payload, summary)


def request_accept_application(db: Session, principal: Principal, application_id: int) -> Approval:
    application = applications_service.get(db, application_id)
    applications_service.check_transition(
        ApplicationStatus(application.status), ApplicationStatus.ACCEPTED
    )
    if _pending_exists(db, A.ACCEPT_APPLICATION, {"application_id": application_id}):
        raise DuplicatePendingApprovalError
    candidate = db.get(Candidate, application.candidate_id)
    mission = db.get(Mission, application.mission_id)
    summary = (
        f"Accepter la candidature n°{application.id} de {_full_name(candidate)} "
        f"pour la mission « {mission.title if mission else '?'} »."
    )
    payload = {"application_id": application.id}
    return _create(db, principal, A.ACCEPT_APPLICATION, payload, summary)


def gate_application_update(
    db: Session, principal: Principal, application_id: int, data: ApplicationUpdate
) -> Approval | None:
    """Agent PATCH /applications: `accepted` -> approval; only shortlisted/rejected otherwise.

    Returns None when the update may proceed directly (humans, or allowed agent changes).
    """
    if not requires_approval(principal):
        return None
    changes = data.model_dump(exclude_unset=True)
    if "status" not in changes:
        return None
    target = ApplicationStatus(changes["status"])
    if target == ApplicationStatus.ACCEPTED:
        if set(changes) != {"status"}:
            raise AcceptRequestNotAloneError
        return request_accept_application(db, principal, application_id)
    if target.value not in AGENT_SETTABLE_APPLICATION_STATUSES:
        raise AgentStatusNotAllowedError
    return None


# --- execution ------------------------------------------------------------------------------


def execute_proposal(
    db: Session, mission_id: int, candidate_ids: list[int], *, created_by: str
) -> dict[str, Any]:
    """Create (or keep) one application per candidate and shortlist the `pending` ones.

    Applications already further in the workflow (or rejected by a human) are left unchanged.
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
    application_ids = [o["application_id"] for o in outcomes if "application_id" in o]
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
    data = InterviewCreate(**approval.payload_json)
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


def _execute_accept(db: Session, approval: Approval) -> dict[str, Any]:
    application = applications_service.update(
        db,
        approval.payload_json["application_id"],
        ApplicationUpdate(status=ApplicationStatus.ACCEPTED),
    )
    return {"application_id": application.id, "status": application.status}


_EXECUTORS: dict[ApprovalActionType, Callable[[Session, Approval], dict[str, Any]]] = {
    A.BOOK_INTERVIEW: _execute_book_interview,
    A.SEND_CANDIDATE_MESSAGE: _execute_message,
    A.PROPOSE_CANDIDATES_TO_CLIENT: _execute_proposal,
    A.ACCEPT_APPLICATION: _execute_accept,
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
