"""GDPR erasure of a candidate: scrub the traces kept outside the `candidates` table.

Called by `app.services.candidates.delete`, inside the same transaction as the deletion
(the candidate's applications and interviews must already be deleted: 409 otherwise, and
`candidate_messages` go away by ON DELETE CASCADE).

- approvals mentioning the candidate (`candidate_id` or `candidate_ids` in the payload):
  summary replaced by `[candidat supprimé]`, payload stripped of free text (message) and of the
  candidate id, decision note cleared; pending ones become `failed` (they could only fail);
- agent_actions whose path targets the candidate (`/candidates/{id}` and below): input and
  output replaced by an anonymization marker;
- in-memory events (`approvals.*`, `applications.*`, `interviews.*`, `candidate_messages.*`)
  carrying the candidate id are purged from the SSE history (see `purge_events`).

Known limit: agent_actions of other paths (e.g. `POST /applications` with this candidate_id in
the body) keep the id, which no longer points to anyone once the candidate is deleted.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import events
from app.models.agent_action import AgentAction
from app.models.approval import Approval, ApprovalStatus

ERASED_SUMMARY = "[candidat supprimé]"
ERASED_MARKER = {"_anonymized": "candidate erased"}
ERASURE_ACTOR = "system:erasure"
FREE_TEXT_KEYS = ("text",)
PURGED_PREFIXES = ("approvals.", "applications.", "interviews.", "candidate_messages.")


def _scrub_payload(payload: dict[str, Any], candidate_id: int) -> dict[str, Any]:
    cleaned = {k: v for k, v in payload.items() if k not in FREE_TEXT_KEYS}
    if cleaned.get("candidate_id") == candidate_id:
        cleaned["candidate_id"] = None
    if isinstance(cleaned.get("candidate_ids"), list):
        cleaned["candidate_ids"] = [cid for cid in cleaned["candidate_ids"] if cid != candidate_id]
    return cleaned


def anonymize_candidate_traces(db: Session, candidate_id: int) -> list[Approval]:
    """Scrub approvals and agent_actions (no commit). Returns the approvals made `failed`."""
    approvals = db.scalars(
        select(Approval).where(
            or_(
                Approval.payload_json.contains({"candidate_id": candidate_id}),
                Approval.payload_json.contains({"candidate_ids": [candidate_id]}),
            )
        )
    ).all()
    failed: list[Approval] = []
    for approval in approvals:
        approval.summary = ERASED_SUMMARY
        approval.payload_json = _scrub_payload(approval.payload_json, candidate_id)
        approval.decision_note = None
        if approval.status == ApprovalStatus.PENDING.value:
            approval.status = ApprovalStatus.FAILED.value
            approval.decided_by = ERASURE_ACTOR
            approval.decided_at = datetime.now(UTC)
            approval.result_json = {"error": "Candidate erased"}
            failed.append(approval)

    prefix = f"/candidates/{candidate_id}"
    actions = db.scalars(
        select(AgentAction).where(
            or_(AgentAction.path == prefix, AgentAction.path.like(f"{prefix}/%"))
        )
    ).all()
    for action in actions:
        action.input_json = dict(ERASED_MARKER)
        action.output_json = None
    return failed


def _mentions(event: events.Event, candidate_id: int) -> bool:
    if not event.type.startswith(PURGED_PREFIXES):
        return False
    ids = event.data.get("candidate_ids")
    return event.data.get("candidate_id") == candidate_id or (
        isinstance(ids, list) and candidate_id in ids
    )


def purge_events(candidate_id: int) -> int:
    """Remove from the in-memory SSE history the events carrying this candidate id."""
    return events.forget(lambda event: _mentions(event, candidate_id))
