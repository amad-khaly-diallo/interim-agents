"""Event bus (thread safety, ids, replay) and the SSE endpoint `GET /events/stream`."""

import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import events
from app.auth import create_access_token
from app.config import settings
from app.routers import events as events_router
from app.routers.events import event_stream, format_event, parse_last_event_id
from tests.conftest import ADMIN_EMAIL, bearer

# --- bus ------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _clean_bus() -> Iterator[None]:
    events.clear_history()
    yield
    events.clear_history()


def test_ids_are_strictly_increasing() -> None:
    ids = [events.publish("test.event", {"n": n}).id for n in range(5)]
    assert ids == sorted(ids) and len(set(ids)) == 5
    events.clear_history()
    assert events.publish("test.event", {}).id > ids[-1]  # never reset


def test_since_replays_after_id() -> None:
    first, second, third = (events.publish("test.event", {"n": n}) for n in range(3))
    assert [e.id for e in events.since(first.id)] == [second.id, third.id]
    assert events.since(third.id) == []
    assert [e.id for e in events.since(None)] == [first.id, second.id, third.id]
    # An id from a previous process (greater than anything published): full history.
    assert len(events.since(third.id + 10_000)) == 3


def test_publish_from_threads_reaches_async_subscriber_in_order() -> None:
    async def scenario() -> list[int]:
        subscription = events.subscribe(maxsize=500)
        try:
            published: list[int] = []
            lock = threading.Lock()

            def worker() -> None:
                for _ in range(50):
                    with lock:  # serialize so that "published" order == id order
                        published.append(events.publish("test.thread", {}).id)

            threads = [threading.Thread(target=worker) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                await asyncio.to_thread(thread.join)
            received = [
                (await asyncio.wait_for(subscription.queue.get(), 2)).id for _ in range(200)
            ]
            assert received == published
            return received
        finally:
            events.unsubscribe(subscription)

    received = asyncio.run(scenario())
    assert received == sorted(received)
    assert events.subscriber_count() == 0


def test_overflow_marks_subscriber_instead_of_blocking() -> None:
    async def scenario() -> bool:
        subscription = events.subscribe(maxsize=2)
        for _ in range(5):
            events.publish("test.flood", {})
        await asyncio.sleep(0.01)  # let call_soon_threadsafe callbacks run
        events.unsubscribe(subscription)
        return subscription.overflowed

    assert asyncio.run(scenario()) is True


def test_publish_after_loop_closed_drops_subscriber() -> None:
    async def scenario() -> events.Subscription:
        return events.subscribe()

    subscription = asyncio.run(scenario())  # asyncio.run closes the loop
    events.publish("test.event", {})
    assert subscription not in events._subscribers


def test_forget_removes_matching_events() -> None:
    events.publish("candidates.updated", {"id": 1})
    events.publish("candidates.updated", {"id": 2})
    assert events.forget(lambda e: e.data.get("id") == 1) == 1
    assert [e.data["id"] for e in events.recent()] == [2]


# --- SSE formatting and generator -------------------------------------------------


def test_format_event() -> None:
    event = events.publish("approvals.created", {"id": 7, "summary": "ligne 1\nligne 2"})
    text = format_event(event)
    lines = text.split("\n")
    assert lines[0] == f"id: {event.id}"
    assert lines[1] == "event: approvals.created"
    assert lines[2].startswith("data: ")
    assert text.endswith("\n\n") and len(lines) == 5  # newline in data stays escaped
    payload = json.loads(lines[2].removeprefix("data: "))
    assert payload["type"] == "approvals.created"
    assert payload["data"] == {"id": 7, "summary": "ligne 1\nligne 2"}


@pytest.mark.parametrize(
    ("raw", "expected"), [(None, None), ("12", 12), (" 3 ", 3), ("abc", None), ("-1", None)]
)
def test_parse_last_event_id(raw: str | None, expected: int | None) -> None:
    assert parse_last_event_id(raw) == expected


def _collect(last_event_id: int | None, publish: Callable[[], None], **kwargs: object) -> list[str]:
    async def scenario() -> list[str]:
        subscription = events.subscribe()
        chunks: list[str] = []
        generator = event_stream(subscription, last_event_id, **kwargs)  # type: ignore[arg-type]
        chunks.append(await anext(generator))  # retry: directive
        publish()
        async for chunk in generator:
            chunks.append(chunk)
        return chunks

    return asyncio.run(scenario())


def test_stream_replays_then_streams_live_without_duplicates() -> None:
    old = events.publish("test.old", {})
    missed = events.publish("test.missed", {})

    def publish_live() -> None:
        threading.Thread(target=events.publish, args=("test.live", {})).start()

    chunks = _collect(old.id, publish_live, max_events=2)
    assert chunks[0] == "retry: 3000\n\n"
    assert chunks[1].startswith(f"id: {missed.id}\nevent: test.missed")
    assert "event: test.live" in chunks[2]
    assert len(chunks) == 3
    assert events.subscriber_count() == 0  # unsubscribed when the stream ends


def test_stream_sends_heartbeats() -> None:
    def publish_later() -> None:
        threading.Timer(0.15, events.publish, args=("test.late", {})).start()

    chunks = _collect(None, publish_later, max_events=1, heartbeat_seconds=0.05)
    assert ": heartbeat\n\n" in chunks
    assert "event: test.late" in chunks[-1]


# --- SSE endpoint -----------------------------------------------------------------


def test_stream_endpoint_returns_first_event(
    human_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events_router, "STREAM_MAX_EVENTS", 1)
    event = events.publish("approvals.created", {"id": 1})
    with human_client.stream(
        "GET", "/events/stream", headers={"Last-Event-ID": str(event.id - 1)}
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        body = "".join(response.iter_text())
    assert f"id: {event.id}\nevent: approvals.created\n" in body


def test_stream_requires_human(
    anon_client: TestClient, agent_client: Callable[[str], TestClient]
) -> None:
    assert anon_client.get("/events/stream").status_code == 401
    assert agent_client("orchestrator").get("/events/stream").status_code == 403


# --- limits: subscribers and JWT expiry -----------------------------------------------


def test_subscriber_cap() -> None:
    async def scenario() -> None:
        opened = [events.subscribe() for _ in range(events.MAX_SUBSCRIBERS)]
        try:
            with pytest.raises(events.TooManySubscribersError):
                events.subscribe()
        finally:
            for subscription in opened:
                events.unsubscribe(subscription)
        events.unsubscribe(events.subscribe())  # a place is free again

    asyncio.run(scenario())


def test_stream_endpoint_returns_503_beyond_cap(
    human_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "MAX_SUBSCRIBERS", 0)
    response = human_client.get("/events/stream")
    assert response.status_code == 503
    assert response.json() == {"detail": "Too many open event streams: retry later"}


def test_stream_closes_when_jwt_expires() -> None:
    def nothing() -> None:
        return None

    expires_at = datetime.now(UTC) + timedelta(seconds=0.2)
    chunks = _collect(None, nothing, heartbeat_seconds=0.05, expires_at=expires_at)
    assert chunks[-1].startswith("event: auth.expired\n")
    assert ": heartbeat\n\n" in chunks
    assert events.subscriber_count() == 0


def test_stream_already_expired_closes_immediately() -> None:
    def nothing() -> None:
        return None

    chunks = _collect(None, nothing, expires_at=datetime.now(UTC) - timedelta(seconds=1))
    assert chunks == ["retry: 3000\n\n", events_router.EXPIRED_EVENT]


def test_stream_endpoint_closes_on_expiry(human_client: TestClient) -> None:
    # Issued almost 8 h ago: still valid for one second.
    issued = datetime.now(UTC) - timedelta(minutes=settings.jwt_ttl_minutes) + timedelta(seconds=1)
    token, _ = create_access_token(ADMIN_EMAIL, now=issued)
    with human_client.stream("GET", "/events/stream", headers=bearer(token)) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "event: auth.expired" in body
