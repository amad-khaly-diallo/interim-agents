"""Every agent call is journaled in `agent_actions`, whatever its outcome. Fictitious data."""

from collections.abc import Callable
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import events
from app.audit import MAX_JSON_BYTES, UNKNOWN_MAX_PER_MINUTE, TopLevelJsonCounter, bounded_json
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
    # GDPR: the output of a successful GET is not stored, only its shape.
    assert action["output_json"] == {"count": 1}
    assert candidate["id"]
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
    anon_client.post(
        "/applications",
        json={"candidate_id": 1, "note": "contenu non journalisé"},
        headers={"X-Agent-Tool": "list_free_slots"},
    )
    action = last_action(human_client)
    # Unknown caller: method, path, status and IP only (declared tool name ignored, no body).
    assert (action["agent"], action["tool"], action["status_code"]) == (
        "unknown",
        "POST /applications",
        401,
    )
    assert action["input_json"] == {"client_ip": "testclient"}
    assert action["output_json"] is None


def test_unknown_rows_are_capped_per_minute(
    human_client: TestClient,
    anon_client: TestClient,
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = count(db_session)
    with caplog.at_level("WARNING", logger="app.audit"):
        for _ in range(UNKNOWN_MAX_PER_MINUTE + 5):
            anon_client.get("/slots", headers=bearer("not-a-real-token-" + "q" * 20))
    assert count(db_session) - before == UNKNOWN_MAX_PER_MINUTE
    assert caplog.text.count("journal capped") == 5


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
    agent_client("recruiter").post(
        "/applications", json={"candidate_id": "x", "notes": "Expérience de cariste. " * 800}
    )
    action = last_action(human_client)
    assert action["input_json"]["_truncated"] is True
    assert len(action["input_json"]["preview"].encode()) <= MAX_JSON_BYTES


def test_large_get_list_stores_only_the_count(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    for _ in range(3):
        make_candidate(human_client, cv_text='Expérience "cariste", quai [A], {B}. ' * 400)
    agent_client("recruiter").get("/candidates", params={"limit": 200})
    assert last_action(human_client)["output_json"] == {"count": 3}


def test_get_detail_stores_only_the_id(human_client: TestClient, agent_client: AgentClient) -> None:
    candidate = make_candidate(human_client)
    agent_client("recruiter").get(f"/candidates/{candidate['id']}")
    assert last_action(human_client)["output_json"] == {"id": candidate["id"]}


def test_get_error_keeps_the_detail(human_client: TestClient, agent_client: AgentClient) -> None:
    agent_client("recruiter").get("/candidates/999999")
    assert last_action(human_client)["output_json"] == {"detail": "Candidate not found"}


def test_sensitive_keys_are_masked_recursively(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    agent_client("recruiter").post(
        "/applications",
        json={
            "candidate_id": "x",
            "password": "p1",
            "nested": {"api_token": "t1", "Client_Secret": "s1", "ok": "visible"},
            "items": [{"Authorization": "a1"}],
        },
    )
    body = last_action(human_client)["input_json"]["body"]
    assert body["password"] == body["nested"]["api_token"] == "[masqué]"
    assert body["nested"]["Client_Secret"] == body["items"][0]["Authorization"] == "[masqué]"
    assert body["nested"]["ok"] == "visible"


def test_public_route_bodies_are_never_captured(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    agent_client("orchestrator").post(
        "/auth/login", json={"email": "admin.test@example.com", "password": "essai-fictif"}
    )
    action = last_action(human_client)
    assert action["tool"] == "POST /auth/login"
    assert action["input_json"] == {"_omitted": "public route"}
    assert action["output_json"] is None
    assert "essai-fictif" not in str(action)


@pytest.mark.parametrize(
    ("chunks", "expected"),
    [
        ([b"[]"], 0),
        ([b"[", b"]"], 0),
        ([b'[{"a":"x,]y"},', b'{"b":[1,2,{"c":"\\""}]}]'], 2),
        ([b"[1, 2,", b" 3]"], 3),
        ([b'{"id": 4, "list": [1,2]}'], None),
    ],
)
def test_top_level_counter(chunks: list[bytes], expected: int | None) -> None:
    counter = TopLevelJsonCounter()
    for chunk in chunks:
        counter.feed(chunk)
    assert counter.count == expected


def test_bounded_json_masks_sensitive_keys() -> None:
    assert bounded_json({"AGENT_TOKEN": "x", "tokens": 3}) == {
        "AGENT_TOKEN": "[masqué]",
        "tokens": "[masqué]",
    }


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
