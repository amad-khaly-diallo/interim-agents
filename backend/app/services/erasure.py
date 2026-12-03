"""GDPR erasure of a candidate: scrub the traces kept outside the `candidates` table.

Called by `app.services.candidates.delete`, inside the same transaction as the deletion
(the candidate's applications and interviews must already be deleted: 409 otherwise, and
`candidate_messages` go away by ON DELETE CASCADE).

- approvals mentioning the candidate (`candidate_id` or `candidate_ids` in the payload):
  summary replaced by `[candidat supprimé]`, payload stripped of free text (message) and of the
  candidate id, decision note cleared; pending ones become `failed` (they could only fail);
- agent_actions: input and output replaced by an anonymization marker (agent, tool, path, status
  code and dates are kept) for every call, successful or not (409, 422...):
  - whose path targets the candidate, one of their applications or interviews, and below;
  - whose input or output quotes the id of the candidate or of one of their applications, at any
    depth, even in a truncated or unparsed body;
  - linked to an approval about the candidate;
  - quoting the candidate's email or full name (a homonym's call may be anonymized too);
- in-memory events (`approvals.*`, `applications.*`, `interviews.*`, `candidate_messages.*`)
  carrying the candidate id are purged from the SSE history (see `purge_events`).

The link between an application (or an interview) and the person disappears with its row, so
their traces are scrubbed when that row is deleted (`anonymize_application_traces`,
`anonymize_interview_traces`), before the candidate's.

Known limits: a malformed agent call that names neither the person nor any id cannot be linked to
them (e.g. a 422 whose body only holds free text, or a body over 64 kB with the id at the end);
a call still running during the erasure writes its journal row afterwards; database backups are
out of scope, and so are the OpenClaw session transcripts (`openclaw_state`, pseudonymised CVs).
"""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, Text, cast, null, or_, select, update
from sqlalchemy.orm import Session

from app import events
from app.models.agent_action import AgentAction
from app.models.approval import Approval, ApprovalStatus
from app.models.candidate import Candidate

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


_JSON_COLUMNS = (cast(AgentAction.input_json, Text), cast(AgentAction.output_json, Text))


def _as_json(text: str) -> str:
    """The text as it appears inside a JSON document (escaped quotes...)."""
    return json.dumps(text, ensure_ascii=False)[1:-1]


def _path_targets(collection: str, row_id: int) -> ColumnElement[bool]:
    """`/collection/<id>` and below, including the other spellings parsed as the same integer
    (`/applications/007`, `/applications/+7`, `/applications/7.0`)."""
    return AgentAction.path.regexp_match(rf"^/{collection}/[^0-9/]*0*{row_id}(\.0*)?[^0-9/]*(/|$)")


def _quotes_id(key: str, row_id: int) -> list[ColumnElement[bool]]:
    """`"<key>": <id>` or `"<key>s": [..., <id>, ...]` anywhere in the JSON text.

    On the text rather than with JSON operators: a truncated body is stored as a string preview,
    where the quotes are escaped. The id may itself be quoted (query string, badly typed body).
    """
    one = rf'{key}\\*"\s*:\s*(\[\s*)?\\*"?{row_id}(?![0-9])'
    many = rf'{key}s\\*"\s*:\s*\[[^]]*(?<![0-9]){row_id}(?![0-9])'
    return [column.regexp_match(p) for column in _JSON_COLUMNS for p in (one, many)]


def _anonymize_actions(db: Session, *conditions: ColumnElement[bool]) -> None:
    db.execute(
        update(AgentAction)
        .where(or_(*conditions))
        .values(input_json=dict(ERASED_MARKER), output_json=null())
        .execution_options(synchronize_session=False)
    )


def anonymize_candidate_traces(db: Session, candidate: Candidate) -> list[Approval]:
    """Scrub approvals and agent_actions (no commit). Returns the approvals made `failed`."""
    candidate_id, email = candidate.id, candidate.email
    first_name, last_name = candidate.first_name, candidate.last_name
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

    quotes = [
        column.contains(text, autoescape=True)
        for column in _JSON_COLUMNS
        for text in (_as_json(email), _as_json(f"{first_name} {last_name}"))
    ]
    _anonymize_actions(
        db,
        _path_targets("candidates", candidate_id),
        *_quotes_id("candidate_id", candidate_id),
        AgentAction.approval_id.in_([approval.id for approval in approvals]),
        *quotes,
    )
    return failed


def anonymize_application_traces(db: Session, application_id: int) -> None:
    """Scrub the agent calls about this application (no commit)."""
    _anonymize_actions(
        db,
        _path_targets("applications", application_id),
        *_quotes_id("application_id", application_id),
    )


def anonymize_interview_traces(db: Session, interview_id: int) -> None:
    """Scrub the agent calls about this interview (no commit)."""
    _anonymize_actions(db, _path_targets("interviews", interview_id))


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
