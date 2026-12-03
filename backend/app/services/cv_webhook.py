"""Tells n8n that the portal received an application (workflow `01-cv-received`).

Only ids leave the API, never the CV nor the identity: the Recruiter reads the (pseudonymised)
CV through its own MCP tools. Best effort: a failure is logged and never reaches the candidate,
whose application is already saved and visible in the dashboard.

Each call costs LLM tokens and the form is public: `plan` bounds the total per 24 h from
the database (restart-proof), whatever the number of IPs. Beyond, applications are still recorded
and the recruiter is told once, on the first one over the limit (`evaluate: false`).
"""

import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import is_strong_secret, settings
from app.models.application import Application

logger = logging.getLogger(__name__)

MAX_EVALUATIONS_PER_DAY = 30
TIMEOUT_SECONDS = 5


def enabled() -> bool:
    return bool(settings.n8n_cv_webhook_url) and is_strong_secret(settings.n8n_webhook_token)


def plan(db: Session) -> bool | None:
    """Call after the commit. True: evaluate. False: warn the recruiter. None: stay silent."""
    count = db.scalar(
        select(func.count())
        .select_from(Application)
        .where(
            Application.created_by == "portal",
            Application.created_at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    if count <= MAX_EVALUATIONS_PER_DAY:
        return True
    logger.warning("Daily limit of automatic evaluations reached")
    return False if count == MAX_EVALUATIONS_PER_DAY + 1 else None


def notify(*, application_id: int, candidate_id: int, mission_id: int, evaluate: bool) -> None:
    """Runs after the response was sent (background task, thread pool). Never raises."""
    if not enabled():
        return
    try:
        response = httpx.post(
            settings.n8n_cv_webhook_url,
            json={
                "application_id": application_id,
                "candidate_id": candidate_id,
                "mission_id": mission_id,
                "evaluate": evaluate,
            },
            headers={"Authorization": f"Bearer {settings.n8n_webhook_token}"},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        # Type only: the message may quote the URL.
        logger.warning(
            "n8n was not notified of application %s (%s)", application_id, type(exc).__name__
        )
