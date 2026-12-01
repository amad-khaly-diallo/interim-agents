"""The HTTP app: health, per-agent inbound auth, mounting, DNS rebinding protection."""

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server.app import create_app
from tests.conftest import TOKENS, make_settings

BASE = "http://localhost:8100"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test-client", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def auth(agent: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[agent]}", **MCP_HEADERS}


@pytest.fixture
def client():
    with TestClient(create_app(make_settings()), base_url=BASE) as test_client:
        yield test_client


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer "},
        {"Authorization": f"Basic {TOKENS['recruiter']}"},
        {"Authorization": "Bearer wrong-token-0123456789abcdefghijklmnop"},
        {"Authorization": f"Bearer {TOKENS['scheduler']}"},  # another agent's token
        {"Authorization": f"Bearer {TOKENS['recruiter']}x"},
    ],
)
def test_recruiter_endpoint_rejects_bad_credentials(client, headers):
    response = client.post("/recruiter/mcp", json=INITIALIZE, headers={**headers, **MCP_HEADERS})
    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}
    for token in TOKENS.values():
        assert token not in response.text


def test_recruiter_token_cannot_use_scheduler_server(client):
    response = client.post("/scheduler/mcp", json=INITIALIZE, headers=auth("recruiter"))
    assert response.status_code == 401


@pytest.mark.parametrize("agent", sorted(TOKENS))
def test_initialize_passes_auth_with_the_right_token(client, agent):
    response = client.post(f"/{agent}/mcp", json=INITIALIZE, headers=auth(agent))
    assert response.status_code == 200, response.text
    assert "serverInfo" in response.text
    assert f"interim-{agent}" in response.text


def test_everything_but_health_requires_auth(client):
    # Authenticated but unknown sub-path of the agent: passes auth, then 404.
    assert client.post("/recruiter/other", headers=auth("recruiter")).status_code == 404
    # Any other path is denied by default, whatever the token.
    for path in ("/admin/mcp", "/", "/health/x", "/docs"):
        assert client.post(path, headers=auth("recruiter")).status_code == 401
        assert client.get(path).status_code == 401
    assert client.post("/health").status_code == 401
    assert client.head("/health").status_code == 200


def test_unauthorized_is_logged_without_token(client, caplog):
    caplog.set_level("WARNING")
    client.post("/scheduler/mcp", json=INITIALIZE, headers=auth("recruiter"))
    assert "Unauthorized MCP request: path_agent=scheduler method=POST" in caplog.text
    for token in TOKENS.values():
        assert token not in caplog.text


def test_root_path_does_not_bypass_auth():
    app = create_app(make_settings())
    with TestClient(app, base_url=BASE, root_path="/x") as test_client:
        response = test_client.post("/x/recruiter/mcp", json=INITIALIZE, headers=MCP_HEADERS)
        assert response.status_code == 401
        assert test_client.get("/x/health").status_code == 200


def test_websocket_is_refused(client):
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/recruiter/mcp"):
        pass
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/recruiter/mcp", headers=auth("recruiter")),
    ):
        pass


def test_disabled_agent_is_not_mounted():
    settings = make_settings(agent_token_followup="change-me-please-change-me-please-xx")
    with TestClient(create_app(settings), base_url=BASE) as test_client:
        assert test_client.app.state.agents == ["orchestrator", "recruiter", "scheduler"]
        # Even with the (placeholder) token, nothing answers: 401 as for any unknown agent.
        response = test_client.post(
            "/followup/mcp",
            json=INITIALIZE,
            headers={
                "Authorization": "Bearer change-me-please-change-me-please-xx",
                **MCP_HEADERS,
            },
        )
        assert response.status_code == 401


@pytest.mark.parametrize("token", ["", "short-token", "change-me"])
def test_weak_tokens_disable_the_agent(token):
    settings = make_settings(agent_token_scheduler=token)
    assert "scheduler" not in settings.agent_tokens()
    assert "scheduler" in settings.disabled_agents()


def test_unallowed_host_is_rejected(client):
    response = client.post(
        "/recruiter/mcp",
        json=INITIALIZE,
        headers={**auth("recruiter"), "Host": "evil.example:8100"},
    )
    assert response.status_code == 421


def test_extra_allowed_host_from_settings():
    settings = make_settings(mcp_allowed_hosts="mcp-server:*, other:8100")
    assert settings.allowed_hosts()[-2:] == ["mcp-server:*", "other:8100"]
    with TestClient(create_app(settings), base_url="http://mcp-server:8100") as test_client:
        response = test_client.post("/recruiter/mcp", json=INITIALIZE, headers=auth("recruiter"))
        assert response.status_code == 200


def test_foreign_origin_is_rejected(client):
    response = client.post(
        "/recruiter/mcp",
        json=INITIALIZE,
        headers={**auth("recruiter"), "Origin": "https://evil.example"},
    )
    assert response.status_code == 403
