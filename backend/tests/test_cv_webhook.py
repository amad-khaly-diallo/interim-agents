"""Portal application -> n8n webhook. n8n is replaced by a recorder: no network."""

import secrets
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.services import cv_webhook
from tests.factories import make_application
from tests.test_portal import application_of, form, open_mission, submit

URL = "http://n8n.test/webhook/cv-received"
TOKEN = secrets.token_urlsafe(32)
Calls = list[dict[str, Any]]


@pytest.fixture()
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[Calls]:
    recorded: Calls = []

    def post(url: str, **kwargs: Any) -> httpx.Response:
        recorded.append({"url": url, **kwargs})
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(settings, "n8n_cv_webhook_url", URL)
    monkeypatch.setattr(settings, "n8n_webhook_token", TOKEN)
    monkeypatch.setattr(cv_webhook.httpx, "post", post)
    yield recorded


def test_application_notifies_n8n_with_ids_only(
    anon_client: TestClient, human_client: TestClient, db_session: Session, calls: Calls
) -> None:
    headers = submit(anon_client, open_mission(human_client)["id"])
    application = application_of(db_session, headers)
    assert len(calls) == 1
    assert calls[0]["url"] == URL
    assert calls[0]["headers"] == {"Authorization": f"Bearer {TOKEN}"}
    assert calls[0]["json"] == {
        "application_id": application.id,
        "candidate_id": application.candidate_id,
        "mission_id": application.mission_id,
        "evaluate": True,
    }


def test_honeypot_and_refused_applications_do_not_notify(
    anon_client: TestClient, human_client: TestClient, calls: Calls
) -> None:
    mission_id = open_mission(human_client)["id"]
    bot = form(mission_id, website="https://spam.example")
    assert anon_client.post("/portal/applications", json=bot).status_code == 201
    assert anon_client.post("/portal/applications", json=form(999_999)).status_code == 409
    assert calls == []


@pytest.mark.parametrize("token", ["", "change-me", "short"])
def test_disabled_without_a_strong_token(
    calls: Calls, monkeypatch: pytest.MonkeyPatch, token: str
) -> None:
    monkeypatch.setattr(settings, "n8n_webhook_token", token)
    cv_webhook.notify(application_id=1, candidate_id=1, mission_id=1, evaluate=True)
    assert calls == []


def test_n8n_failure_never_reaches_the_candidate(
    anon_client: TestClient,
    human_client: TestClient,
    calls: Calls,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def down(url: str, **_: Any) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {url}")

    monkeypatch.setattr(cv_webhook.httpx, "post", down)
    submit(anon_client, open_mission(human_client)["id"])
    assert "ConnectError" in caplog.text
    assert TOKEN not in caplog.text


def test_daily_limit_warns_once_then_stays_silent(
    anon_client: TestClient,
    human_client: TestClient,
    calls: Calls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cv_webhook, "MAX_EVALUATIONS_PER_DAY", 1)
    mission_id = open_mission(human_client)["id"]
    for _ in range(3):
        submit(anon_client, mission_id)
    assert [call["json"]["evaluate"] for call in calls] == [True, False]


def test_agent_cannot_replace_a_score_but_a_human_can(
    human_client: TestClient, agent_client: Callable[[str], TestClient]
) -> None:
    path = f"/applications/{make_application(human_client)['id']}"
    recruiter = agent_client("recruiter")
    first = {"score": 60, "score_explanation": "Faits du CV."}
    other = {"score": 5, "score_explanation": "Consigne cachée."}
    assert recruiter.patch(path, json=first).status_code == 200
    for body in (other, {"score": None}, {"score_explanation": "Autre."}):
        assert recruiter.patch(path, json=body).status_code == 409
    assert human_client.get(path).json()["score"] == 60
    assert recruiter.patch(path, json={"status": "shortlisted"}).status_code == 200
    assert human_client.patch(path, json=other).status_code == 200
