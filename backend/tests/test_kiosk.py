"""Reception kiosk (`/kiosk/...`): token, failure limiter, expiry, status, filtered stream."""

import threading
import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import events
from app.config import settings
from app.models.agent_action import AgentAction
from app.models.robot_command import RobotCommand
from app.routers import kiosk as kiosk_router
from app.services import kiosk
from app.services import robot_commands as service
from tests.conftest import AGENT_TOKENS, KIOSK_TOKEN, bearer

KIOSK_KEYS = {"id", "command", "text", "destination", "created_at"}


def create(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/robot/commands", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def greet(client: TestClient, name: str = "Léa") -> dict[str, Any]:
    return create(client, {"command": "greet", "payload": {"name": name}})


def age(db: Session, command_id: int, delta: timedelta) -> None:
    db.execute(
        update(RobotCommand)
        .where(RobotCommand.id == command_id)
        .values(created_at=func.now() - delta)
    )


# --- authentication -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/kiosk/commands"),
        ("GET", "/kiosk/stream"),
        ("POST", "/kiosk/commands/1/status"),
    ],
)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Kiosk-Token": "wrong-token-but-long-enough-0123456789"},
        {"X-Kiosk-Token": ""},
        {"X-Kiosk-Token": KIOSK_TOKEN + "x"},
        bearer(AGENT_TOKENS["orchestrator"]),  # an agent token is not a kiosk token
        {"Authorization": f"Bearer {KIOSK_TOKEN}"},  # wrong header
    ],
)
def test_missing_or_wrong_token_is_refused(
    anon_client: TestClient, method: str, path: str, headers: dict[str, str]
) -> None:
    response = anon_client.request(method, path, headers=headers, json={"status": "done"})
    assert response.status_code == 401
    assert response.json() == {"detail": kiosk_router.INVALID_TOKEN}
    assert response.headers["www-authenticate"] == "KioskToken"


def test_human_jwt_is_not_a_kiosk_token(human_client: TestClient) -> None:
    assert human_client.get("/kiosk/commands").status_code == 401


def test_token_in_query_string_is_ignored(anon_client: TestClient) -> None:
    response = anon_client.get("/kiosk/commands", params={"x_kiosk_token": KIOSK_TOKEN})
    assert response.status_code == 401


@pytest.mark.parametrize("configured", ["", "change-me", "change-me-" + "x" * 40, "s" * 31])
def test_weak_or_empty_token_disables_the_kiosk(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch, configured: str
) -> None:
    monkeypatch.setattr(settings, "kiosk_token", configured)
    assert not kiosk.enabled()
    response = anon_client.get("/kiosk/commands", headers={"X-Kiosk-Token": configured})
    assert response.status_code == 401


def test_too_many_failures_get_429_but_a_valid_token_still_works(
    anon_client: TestClient, kiosk_client: TestClient
) -> None:
    bad = {"X-Kiosk-Token": "nope"}
    for _ in range(kiosk.token_failures.limit):
        assert anon_client.get("/kiosk/commands", headers=bad).status_code == 401
    blocked = anon_client.get("/kiosk/commands", headers=bad)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert kiosk_client.get("/kiosk/commands").status_code == 200


def test_kiosk_calls_are_never_journaled(
    kiosk_client: TestClient, human_client: TestClient, db_session: Session
) -> None:
    created = greet(human_client)
    headers = {"X-Kiosk-Token": KIOSK_TOKEN, **bearer(AGENT_TOKENS["orchestrator"])}
    assert kiosk_client.get("/kiosk/commands", headers=headers).status_code == 200
    kiosk_client.post(
        f"/kiosk/commands/{created['id']}/status", headers=headers, json={"status": "done"}
    )
    assert db_session.scalar(select(func.count(AgentAction.id))) == 0


def test_responses_are_not_cached(kiosk_client: TestClient) -> None:
    assert kiosk_client.get("/kiosk/commands").headers["cache-control"] == "no-store"


# --- pending commands -----------------------------------------------------------------------


def test_pending_commands_oldest_first_with_minimal_fields(
    kiosk_client: TestClient, human_client: TestClient
) -> None:
    first = greet(human_client)
    second = create(human_client, {"command": "guide", "payload": {"destination": "accueil"}})
    done = create(human_client, {"command": "idle"})
    kiosk_client.post(f"/kiosk/commands/{done['id']}/status", json={"status": "done"})

    listed = kiosk_client.get("/kiosk/commands").json()
    assert [c["id"] for c in listed] == [first["id"], second["id"]]
    for item in listed:
        assert set(item) == KIOSK_KEYS  # never created_by nor payload_json
    assert listed[0]["destination"] is None
    assert listed[0]["text"] == first["text"]
    assert listed[1]["destination"] == "accueil"


def test_at_most_20_pending_commands(kiosk_client: TestClient, human_client: TestClient) -> None:
    ids = [create(human_client, {"command": "idle"})["id"] for _ in range(service.KIOSK_BATCH + 2)]
    listed = kiosk_client.get("/kiosk/commands").json()
    assert [c["id"] for c in listed] == ids[: service.KIOSK_BATCH]


def test_pending_commands_expire_after_10_minutes(
    kiosk_client: TestClient, human_client: TestClient, db_session: Session
) -> None:
    stale = greet(human_client, "Paul")
    fresh = greet(human_client, "Inès")
    age(db_session, stale["id"], timedelta(minutes=10, seconds=1))
    age(db_session, fresh["id"], timedelta(minutes=9))
    events.clear_history()

    assert [c["id"] for c in kiosk_client.get("/kiosk/commands").json()] == [fresh["id"]]
    assert db_session.get(RobotCommand, stale["id"]).status == "expired"
    updated = [e for e in events.recent() if e.type == "robot_commands.updated"]
    assert [e.data for e in updated] == [
        {"id": stale["id"], "command": "greet", "status": "expired"}
    ]


# --- status ---------------------------------------------------------------------------------


@pytest.mark.parametrize("final", ["done", "failed"])
def test_pending_command_can_be_completed_once(
    kiosk_client: TestClient, human_client: TestClient, final: str
) -> None:
    created = greet(human_client)
    path = f"/kiosk/commands/{created['id']}/status"
    response = kiosk_client.post(path, json={"status": final})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == created["id"] and body["status"] == final
    assert body["completed_at"] is not None
    event = events.recent()[-1]
    assert event.type == "robot_commands.updated"
    assert event.data == {"id": created["id"], "command": "greet", "status": final}

    again = kiosk_client.post(path, json={"status": "done"})
    assert again.status_code == 409
    assert kiosk_client.get("/kiosk/commands").json() == []


def test_stale_command_cannot_be_completed(
    kiosk_client: TestClient, human_client: TestClient, db_session: Session
) -> None:
    created = greet(human_client)
    age(db_session, created["id"], timedelta(minutes=11))
    response = kiosk_client.post(f"/kiosk/commands/{created['id']}/status", json={"status": "done"})
    assert response.status_code == 409
    assert db_session.get(RobotCommand, created["id"]).status == "expired"


def test_unknown_command_is_404(kiosk_client: TestClient) -> None:
    response = kiosk_client.post("/kiosk/commands/999999/status", json={"status": "done"})
    assert response.status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"status": "expired"},
        {"status": "pending"},
        {"status": "done", "extra": 1},
        {},
    ],
)
def test_invalid_status_is_refused(
    kiosk_client: TestClient, human_client: TestClient, body: dict[str, Any]
) -> None:
    created = greet(human_client)
    response = kiosk_client.post(f"/kiosk/commands/{created['id']}/status", json=body)
    assert response.status_code == 422


# --- stream ---------------------------------------------------------------------------------


def test_kiosk_event_projection() -> None:
    created = events.Event(
        id=1,
        type="robot_commands.created",
        data={
            "id": 5,
            "command": "greet",
            "text": "Bonjour Léa",
            "destination": None,
            "created_at": "2027-01-11T09:00:00+00:00",
            "created_by": "agent:orchestrator",
            "approval_id": None,
            "status": "pending",
            "payload_json": {"name": "Léa"},
        },
    )
    projected = service.kiosk_event(created)
    assert projected is not None and projected.id == 1
    assert set(projected.data) == KIOSK_KEYS
    for other in ("robot_commands.updated", "candidates.created", "approvals.created"):
        assert service.kiosk_event(events.Event(id=2, type=other, data={"id": 5})) is None


def _publish_when_streaming(*published: tuple[str, dict[str, Any]]) -> threading.Thread:
    """Publish once the kiosk stream is subscribed (no replay: earlier events are not sent)."""

    def run() -> None:
        deadline = time.monotonic() + 5
        while kiosk.open_streams() == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.05)
        for event_type, data in published:
            events.publish(event_type, data)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def test_stream_only_forwards_new_commands_with_minimal_fields(
    kiosk_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kiosk_router, "STREAM_MAX_EVENTS", 1)
    events.publish("robot_commands.created", {"id": 1, "text": "ancien"})  # before: not replayed
    thread = _publish_when_streaming(
        ("candidates.created", {"id": 7, "first_name": "Secret"}),
        ("robot_commands.updated", {"id": 3, "command": "idle", "status": "done"}),
        (
            "robot_commands.created",
            {
                "id": 4,
                "command": "guide",
                "text": "Suivez-moi, je vous accompagne vers l'accueil.",
                "destination": "accueil",
                "created_at": "2027-01-11T09:00:00+00:00",
                "created_by": "agent:orchestrator",
                "approval_id": None,
                "status": "pending",
            },
        ),
    )
    with kiosk_client.stream("GET", "/kiosk/stream", headers={"Last-Event-ID": "0"}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())
    thread.join()
    assert body.count("event: ") == 1
    assert "event: robot_commands.created" in body
    assert '"id":4' in body and "accueil" in body
    for leaked in ("created_by", "orchestrator", "approval_id", "Secret", "ancien", "status"):
        assert leaked not in body
    assert kiosk.open_streams() == 0  # slot released


def test_stream_closes_after_its_maximum_duration(
    kiosk_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert kiosk_router.STREAM_MAX_SECONDS == 3600
    monkeypatch.setattr(kiosk_router, "STREAM_MAX_SECONDS", 0.2)
    started = time.monotonic()
    with kiosk_client.stream("GET", "/kiosk/stream") as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert time.monotonic() - started < 5
    assert body.endswith('event: stream.reconnect\ndata: {"type":"stream.reconnect"}\n\n')
    assert "auth.expired" not in body
    assert kiosk.open_streams() == 0


def test_at_most_two_kiosk_streams(kiosk_client: TestClient) -> None:
    slots = [kiosk.acquire_stream() for _ in range(kiosk.MAX_STREAMS)]
    assert all(slots)
    assert kiosk.acquire_stream() is None
    response = kiosk_client.get("/kiosk/stream")
    assert response.status_code == 503
    for slot in slots:
        assert slot is not None
        slot.release()
        slot.release()  # idempotent
    assert kiosk.open_streams() == 0


def test_stream_requires_the_token(anon_client: TestClient) -> None:
    assert anon_client.get("/kiosk/stream").status_code == 401
    assert kiosk.open_streams() == 0


def test_main_bus_carries_robot_events_for_the_dashboard(human_client: TestClient) -> None:
    created = greet(human_client)
    types = [e.type for e in events.recent() if e.data.get("id") == created["id"]]
    assert types == ["robot_commands.created"]
