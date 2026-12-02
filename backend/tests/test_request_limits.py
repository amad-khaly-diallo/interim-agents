"""Body size limit and portal attempts limit, including on a real uvicorn server (chunked, SSE)."""

import http.client
import json
import threading
import time
from collections.abc import Callable, Iterator

import pytest
import uvicorn
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from app import events
from app.main import app
from app.request_limits import MAX_BODY_BYTES, BodyLimitMiddleware
from app.routers import events as events_router
from tests.conftest import AGENT_TOKENS, bearer

JSON = {"Content-Type": "application/json"}


@pytest.fixture()
def server_port(_app: None) -> Iterator[int]:
    """The real app behind a real uvicorn server on a free local port."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.02)
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(timeout=10)


def test_content_length_too_large_is_refused_before_parsing(anon_client: TestClient) -> None:
    for path in ("/auth/login", "/portal/applications", "/candidates"):
        response = anon_client.post(path, content=b"x" * (MAX_BODY_BYTES + 1), headers=JSON)
        assert response.status_code == 413, path
        assert response.json() == {"detail": "Request body too large"}


def test_body_at_the_limit_is_accepted(human_client: TestClient) -> None:
    padding = b" " * (MAX_BODY_BYTES - 2)
    assert human_client.post("/clients", content=b"{}" + padding, headers=JSON).status_code == 422


def test_chunked_body_is_counted_on_a_real_server(server_port: int) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", server_port, timeout=10)
    chunks = (b"x" * 16_384 for _ in range(17))  # 272 kB, no Content-Length
    connection.request("POST", "/portal/applications", body=chunks, headers=JSON)
    response = connection.getresponse()
    assert response.status == 413
    connection.close()

    body = json.dumps({"email": "a@example.com", "password": "faux"}).encode()
    connection = http.client.HTTPConnection("127.0.0.1", server_port, timeout=10)
    connection.request("POST", "/auth/login", body=(body[i : i + 9] for i in range(0, 90, 9)))
    assert connection.getresponse().status in (401, 422)  # small chunked body: still parsed
    connection.close()


def test_chunked_body_stops_being_read_at_the_limit() -> None:
    """Pure ASGI: an endless body without Content-Length is abandoned, the app never runs."""
    import asyncio

    received, sent = 0, []

    async def never(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("the application must not be called")

    async def receive() -> Message:
        nonlocal received
        received += 1
        return {"type": "http.request", "body": b"x" * 100, "more_body": True}

    async def send(message: Message) -> None:
        sent.append(message)

    scope: Scope = {"type": "http", "method": "POST", "path": "/", "headers": []}
    asyncio.run(BodyLimitMiddleware(never, max_bytes=1_000)(scope, receive, send))
    assert received == 11
    assert sent[0]["status"] == 413


def test_sse_still_works_on_a_real_server(
    server_port: int, human_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events_router, "STREAM_MAX_EVENTS", 1)
    connection = http.client.HTTPConnection("127.0.0.1", server_port, timeout=10)
    connection.request("GET", "/events/stream", headers=bearer(human_token))
    response = connection.getresponse()
    assert response.status == 200
    assert response.readline() == b"retry: 3000\n"  # received before any event: not buffered
    events.publish("test.live", {"n": 1})
    rest = response.read().decode()
    assert "event: test.live" in rest
    connection.close()


def test_sse_client_disconnection_is_still_detected(server_port: int, human_token: str) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", server_port, timeout=10)
    connection.request("GET", "/events/stream", headers=bearer(human_token))
    response = connection.getresponse()
    response.readline()
    assert events.subscriber_count() == 1
    response.close()
    connection.close()
    deadline = time.monotonic() + 5
    while events.subscriber_count() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert events.subscriber_count() == 0


def test_agent_call_refused_for_its_size_is_journaled(
    human_client: TestClient, agent_client: Callable[[str], TestClient]
) -> None:
    recruiter = agent_client("recruiter")
    too_big = recruiter.post("/applications", content=b"x" * (MAX_BODY_BYTES + 1), headers=JSON)
    assert too_big.status_code == 413
    (action,) = human_client.get("/agent-actions").json()
    assert (action["agent"], action["status_code"]) == ("recruiter", 413)
    # A normal body still reaches both the journal and the route.
    recruiter.post("/applications", json={"candidate_id": 999_999, "mission_id": 1})
    latest = human_client.get("/agent-actions").json()[0]
    assert latest["status_code"] == 422
    assert latest["input_json"]["body"] == {"candidate_id": 999_999, "mission_id": 1}
    assert AGENT_TOKENS["recruiter"] not in str(latest)


def test_portal_attempts_count_malformed_bodies(anon_client: TestClient) -> None:
    for n in range(30):
        content = b"{pas du json" if n % 2 else b"{}"
        response = anon_client.post("/portal/applications", content=content, headers=JSON)
        assert response.status_code == 422
    response = anon_client.post("/portal/applications", content=b"{}", headers=JSON)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert anon_client.get("/portal/missions").status_code == 200
