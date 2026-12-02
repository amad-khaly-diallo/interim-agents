"""Portal hardening: published missions, public stage, single-use invitation, consent, purge.

Fictitious data only.
"""

from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import engine as app_engine
from app.models import Mission, PortalAccess, Slot
from scripts import purge_portal
from tests.factories import make_client, make_slot, mission_payload
from tests.test_portal import (
    application_of,
    form,
    in_days,
    invite,
    mission,  # noqa: F401  (fixture)
    status_of,
    submit,
)

AgentClient = Callable[[str], TestClient]


def book(anon: TestClient, headers: dict[str, str], slot_id: int) -> int:
    response = anon.post("/portal/interviews", headers=headers, json={"slot_id": slot_id})
    return response.status_code


def patch(human: TestClient, path: str, status: str) -> None:
    response = human.patch(path, json={"status": status})
    assert response.status_code == 200, response.text


# --- missions created by an agent ------------------------------------------------------------


def test_agent_mission_is_never_public(
    anon_client: TestClient, human_client: TestClient, agent_client: AgentClient
) -> None:
    payload = mission_payload(
        make_client(human_client)["id"],
        start_date=in_days(5).date().isoformat(),
        end_date=in_days(30).date().isoformat(),
    )
    created = agent_client("orchestrator").post("/missions", json=payload)
    assert created.status_code == 201
    assert anon_client.get("/portal/missions").json() == []
    response = anon_client.post("/portal/applications", json=form(created.json()["id"]))
    assert response.status_code == 409
    # Unchanged elsewhere.
    assert [m["id"] for m in human_client.get("/missions").json()] == [created.json()["id"]]


@pytest.mark.parametrize(
    "change",
    [
        {"created_by": "agent:orchestrator"},
        {"status": "filled"},
        {"start_date": in_days(-9).date(), "end_date": in_days(-3).date()},
    ],
)
def test_booking_requires_a_published_mission(
    anon_client: TestClient,
    human_client: TestClient,
    db_session: Session,
    mission: dict[str, Any],  # noqa: F811
    change: dict[str, Any],
) -> None:
    headers = submit(anon_client, mission["id"])
    invite(human_client, application_of(db_session, headers).id)
    slot = make_slot(human_client, in_days(2))
    row = db_session.get_one(Mission, mission["id"])
    for field, value in change.items():
        setattr(row, field, value)
    db_session.commit()
    body = status_of(anon_client, headers)
    assert (body["stage"], body["can_book"]) == ("invited", False)
    assert anon_client.get("/portal/slots", headers=headers).status_code == 403
    assert book(anon_client, headers, slot["id"]) == 403


# --- public stage ----------------------------------------------------------------------------


@pytest.mark.parametrize("outcome", ["done", "no_show", "time_passed"])
@pytest.mark.parametrize("accepted", [False, True])
def test_stage_is_closed_once_the_interview_is_over(
    anon_client: TestClient,
    human_client: TestClient,
    db_session: Session,
    mission: dict[str, Any],  # noqa: F811
    outcome: str,
    accepted: bool,
) -> None:
    headers = submit(anon_client, mission["id"])
    application_id = application_of(db_session, headers).id
    invite(human_client, application_id)
    slot = make_slot(human_client, in_days(2))
    assert book(anon_client, headers, slot["id"]) == 201
    if accepted:
        patch(human_client, f"/applications/{application_id}", "accepted")
    assert status_of(anon_client, headers)["stage"] == "booked"
    if outcome == "time_passed":
        row = db_session.get_one(Slot, slot["id"])
        row.starts_at, row.ends_at = in_days(-1), in_days(-1) + timedelta(minutes=30)
        db_session.commit()
    else:
        (interview,) = human_client.get(f"/interviews?application_id={application_id}").json()
        patch(human_client, f"/interviews/{interview['id']}", outcome)
    body = status_of(anon_client, headers)
    assert (body["stage"], body["interview"], body["can_book"]) == ("closed", None, False)


# --- single-use invitation -------------------------------------------------------------------


@pytest.mark.parametrize("booked_by_human", [False, True])
def test_no_rebooking_after_a_cancellation_without_a_new_invitation(
    anon_client: TestClient,
    human_client: TestClient,
    db_session: Session,
    mission: dict[str, Any],  # noqa: F811
    booked_by_human: bool,
) -> None:
    headers = submit(anon_client, mission["id"])
    application_id = application_of(db_session, headers).id
    path = f"/applications/{application_id}"
    invite(human_client, application_id)
    slot = make_slot(human_client, in_days(2))
    if booked_by_human:
        data = {"application_id": application_id, "slot_id": slot["id"]}
        assert human_client.post("/interviews", json=data).status_code == 201
    else:
        assert book(anon_client, headers, slot["id"]) == 201
    used = human_client.get(path).json()
    assert used["booking_invited_at"] is None and used["booking_invited_by"] is None
    assert used["booking_invitation_used_at"] is not None

    (interview,) = human_client.get(f"/interviews?application_id={application_id}").json()
    patch(human_client, f"/interviews/{interview['id']}", "cancelled")
    assert human_client.get(path).json()["status"] == "shortlisted"
    body = status_of(anon_client, headers)
    assert (body["stage"], body["can_book"]) == ("received", False)
    assert book(anon_client, headers, slot["id"]) == 403

    assert invite(human_client, application_id).status_code == 200
    assert status_of(anon_client, headers)["stage"] == "invited"
    assert book(anon_client, headers, slot["id"]) == 201


def test_rejection_consumes_the_invitation(
    anon_client: TestClient,
    human_client: TestClient,
    db_session: Session,
    mission: dict[str, Any],  # noqa: F811
) -> None:
    headers = submit(anon_client, mission["id"])
    application_id = application_of(db_session, headers).id
    path = f"/applications/{application_id}"
    invite(human_client, application_id)
    patch(human_client, path, "rejected")
    rejected = human_client.get(path).json()
    assert rejected["booking_invited_at"] is None
    assert rejected["booking_invitation_used_at"] is not None
    assert status_of(anon_client, headers)["stage"] == "closed"  # was invited
    patch(human_client, path, "pending")
    body = status_of(anon_client, headers)
    assert (body["stage"], body["can_book"]) == ("received", False)


# --- consent, purge, logs --------------------------------------------------------------------


def test_consent_is_recorded(
    anon_client: TestClient,
    db_session: Session,
    mission: dict[str, Any],  # noqa: F811
) -> None:
    submit(anon_client, mission["id"])
    access = db_session.scalars(select(PortalAccess)).one()
    assert access.consent_version == "2026-12-02"
    assert timedelta(0) <= datetime.now(UTC) - access.consent_at < timedelta(minutes=1)


def test_purge_is_a_dry_run_by_default(
    anon_client: TestClient,
    db_session: Session,
    mission: dict[str, Any],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(purge_portal, "SessionLocal", lambda: nullcontext(db_session))
    expired, valid = submit(anon_client, mission["id"]), submit(anon_client, mission["id"])
    application = application_of(db_session, expired)
    access = db_session.scalars(
        select(PortalAccess).where(PortalAccess.application_id == application.id)
    ).one()
    access.expires_at = in_days(-1)
    db_session.commit()

    def remaining() -> int | None:
        return db_session.scalar(select(func.count()).select_from(PortalAccess))

    assert purge_portal.main([]) == 0
    assert "Simulation : 1" in capsys.readouterr().out
    assert remaining() == 2
    assert purge_portal.main(["--apply"]) == 0
    assert "supprimés : 1" in capsys.readouterr().out
    assert remaining() == 1
    assert status_of(anon_client, valid)["stage"] == "received"
    assert application_of(db_session, valid) is not None


def test_database_errors_hide_their_parameters() -> None:
    assert app_engine.hide_parameters is True
