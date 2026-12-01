"""Every agent call is journaled in `agent_actions`, whatever its outcome. Fictitious data."""

from collections.abc import Callable
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import events
from app.audit import MAX_JSON_BYTES, bounded_json
from app.models import AgentAction
from tests.conftest import AGENT_TOKENS, bearer
from tests.factories import make_application, make_candidate, make_slot

AgentClient = Callable[[str], TestClient]


def actions(human_client: TestClient, **params: Any) -> list[dict[str, Any]]:
    response = human_client.get("/agent-actions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def last_action(human_client: TestClient) -> dict[str, Any]:
    return actions(human_client, limit=1)[0]


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(AgentAction)) or 0


def test_successful_call_is_logged(human_client: TestClient, agent_client: AgentClient) -> None:
    candidate = make_candidate(human_client, city="Roissy-en-France")
    events.clear_history()
    response = agent_client("recruiter").get("/candidates", params={"city": "Roissy-en-France"})
    assert response.status_code == 200

    action = last_action(human_client)
    assert action["agent"] == "recruiter"
    assert action["tool"] == "GET /candidates"  # no X-Agent-Tool: method + route template
    assert action["method"] == "GET" and action["path"] == "/candidates"
    assert action["input_json"] == {"query": {"city": "Roissy-en-France"}, "body": None}
    assert action["output_json"][0]["id"] == candidate["id"]
    assert action["status_code"] == 200 and action["status"] == "ok"
    assert action["duration_ms"] >= 0
    assert action["tokens"] is None and action["approval_id"] is None

    event = events.recent()[-1]
    assert event.type == "agent_actions.created"
    assert set(event.data) == {
        "id",
        "agent",
        "tool",
        "status",
        "status_code",
        "duration_ms",
        "approval_id",
    }
    assert "input_json" not in event.data and "output_json" not in event.data


def test_route_template_is_used_as_tool(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    candidate = make_candidate(human_client)
    agent_client("followup").get(f"/candidates/{candidate['id']}")
    action = last_action(human_client)
    assert action["tool"] == "GET /candidates/{candidate_id}"
    assert action["path"] == f"/candidates/{candidate['id']}"


def test_mcp_headers_tool_and_tokens(human_client: TestClient, agent_client: AgentClient) -> None:
    agent_client("scheduler").get(
        "/slots", headers={"X-Agent-Tool": "list_free_slots", "X-Agent-Tokens": "1234"}
    )
    action = last_action(human_client)
    assert action["tool"] == "list_free_slots"
    assert action["tokens"] == 1234


@pytest.mark.parametrize(
    ("tool", "tokens"),
    [("drop table; --", "-5"), ("x" * 101, "12abc"), ("", "999999999999")],
)
def test_invalid_mcp_headers_fall_back(
    human_client: TestClient, agent_client: AgentClient, tool: str, tokens: str
) -> None:
    agent_client("scheduler").get(
        "/slots", headers={"X-Agent-Tool": tool, "X-Agent-Tokens": tokens}
    )
    action = last_action(human_client)
    assert action["tool"] == "GET /slots"
    assert action["tokens"] is None


@pytest.mark.parametrize(
    ("name", "method", "path", "body", "code"),
    [
        ("followup", "DELETE", "/candidates/1", None, 403),  # forbidden
        ("recruiter", "GET", "/candidates/999999", None, 404),
        ("recruiter", "POST", "/applications", {"candidate_id": "x"}, 422),
    ],
)
def test_failed_calls_are_logged(
    human_client: TestClient,
    agent_client: AgentClient,
    name: str,
    method: str,
    path: str,
    body: dict[str, Any] | None,
    code: int,
) -> None:
    response = agent_client(name).request(method, path, json=body)
    assert response.status_code == code
    action = last_action(human_client)
    assert (action["agent"], action["status_code"], action["status"]) == (name, code, "error")
    assert action["output_json"]["detail"]
    if body is not None:
        assert action["input_json"]["body"] == body


def test_rejected_agent_credential_is_logged_as_unknown(
    human_client: TestClient, anon_client: TestClient
) -> None:
    secret_looking = "not-a-real-token-" + "z" * 20
    response = anon_client.get("/candidates", headers=bearer(secret_looking))
    assert response.status_code == 401
    action = last_action(human_client)
    assert action["agent"] == "unknown"
    assert action["status_code"] == 401 and action["status"] == "error"
    assert secret_looking not in str(action)  # the Authorization header is never stored


def test_mcp_call_without_credentials_is_logged_as_unknown(
    human_client: TestClient, anon_client: TestClient
) -> None:
    anon_client.get("/slots", headers={"X-Agent-Tool": "list_free_slots"})
    action = last_action(human_client)
    assert (action["agent"], action["tool"], action["status_code"]) == (
        "unknown",
        "list_free_slots",
        401,
    )


def test_anonymous_and_human_calls_are_not_logged(
    human_client: TestClient, anon_client: TestClient, db_session: Session
) -> None:
    before = count(db_session)
    anon_client.get("/candidates")  # no credentials at all
    expired = jwt.encode(
        {"sub": "admin.test@example.com", "kind": "human", "exp": 1}, "k" * 40, algorithm="HS256"
    )
    response = anon_client.get("/candidates", headers=bearer(expired))  # stale dashboard session
    assert response.status_code == 401
    human_client.get("/candidates")
    make_candidate(human_client)
    assert count(db_session) == before


def test_agent_token_never_stored(
    human_client: TestClient, agent_client: AgentClient, db_session: Session
) -> None:
    agent_client("recruiter").get("/candidates", params={"skill": "cariste"})
    stored = db_session.scalars(select(AgentAction)).all()
    dump = str([(a.input_json, a.output_json, a.path, a.tool) for a in stored])
    for token in AGENT_TOKENS.values():
        assert token not in dump


def test_public_route_called_by_agent_is_logged(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    agent_client("orchestrator").get("/health")
    action = last_action(human_client)
    assert (action["agent"], action["tool"], action["status"]) == (
        "orchestrator",
        "GET /health",
        "ok",
    )


def test_large_bodies_are_truncated(human_client: TestClient, agent_client: AgentClient) -> None:
    candidate = make_candidate(human_client, cv_text="Expérience de cariste. " * 800)
    agent_client("recruiter").get("/candidates", params={"limit": 200})
    action = last_action(human_client)
    assert action["output_json"]["_truncated"] is True
    assert len(action["output_json"]["preview"].encode()) <= MAX_JSON_BYTES
    assert candidate["id"]


def test_bounded_json_cleans_invisible_and_nul_characters() -> None:
    assert bounded_json({"a\u200b": "x\u0000y\u202e"}) == {"a": "xy"}
    big = bounded_json({"text": "a" * (MAX_JSON_BYTES * 2)})
    assert big["_truncated"] is True


def test_list_filters_and_order(human_client: TestClient, agent_client: AgentClient) -> None:
    agent_client("recruiter").get("/candidates")
    agent_client("scheduler").get("/slots")
    agent_client("scheduler").delete("/slots/1")  # 403
    listed = actions(human_client)
    ids = [a["id"] for a in listed]
    assert ids == sorted(ids, reverse=True)  # most recent first
    assert {a["agent"] for a in actions(human_client, agent="scheduler")} == {"scheduler"}
    errors = actions(human_client, status="error")
    assert errors and {a["status"] for a in errors} == {"error"}
    assert len(actions(human_client, limit=1, offset=1)) == 1
    assert human_client.get("/agent-actions", params={"status": "nope"}).status_code == 422


def test_get_one_and_404(human_client: TestClient, agent_client: AgentClient) -> None:
    agent_client("recruiter").get("/missions")
    action = last_action(human_client)
    assert human_client.get(f"/agent-actions/{action['id']}").json() == action
    assert human_client.get("/agent-actions/999999").status_code == 404


def test_pending_approval_status_and_link(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    slot = make_slot(human_client)
    response = agent_client("scheduler").post(
        "/interviews", json={"application_id": application["id"], "slot_id": slot["id"]}
    )
    assert response.status_code == 202
    action = last_action(human_client)
    assert action["status"] == "pending_approval"
    assert action["approval_id"] == response.json()["approval_id"]
    assert action["output_json"] == response.json()
