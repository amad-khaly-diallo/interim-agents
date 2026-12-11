"""robot_command against a simulated API (respx): exposure, nominal, approval, errors."""

import httpx
import pytest
import respx
from mcp import Client

from server.tools import AGENT_TOOLS
from tests.conftest import API, make_server
from tests.helpers import assert_agent_headers, body, text

pytestmark = pytest.mark.anyio

URL = f"{API}/robot/commands"


def created(command: str, sentence: str, payload: dict | None = None) -> httpx.Response:
    return httpx.Response(
        201,
        json={
            "id": 5,
            "command": command,
            "payload_json": payload or {},
            "text": sentence,
            "status": "pending",
            "created_by": "orchestrator",
            "created_at": "2026-12-11T10:00:00Z",
            "completed_at": None,
            "approval_id": None,
        },
    )


async def call(args: dict, agent: str = "orchestrator"):
    async with Client(make_server(agent)) as client:
        return await client.call_tool("robot_command", args)


@pytest.mark.parametrize("agent", ["recruiter", "scheduler", "followup"])
async def test_only_the_orchestrator_sees_robot_command(agent):
    assert "robot_command" not in AGENT_TOOLS[agent]
    async with Client(make_server(agent)) as client:
        names = {t.name for t in (await client.list_tools()).tools}
    assert "robot_command" not in names


async def test_orchestrator_sees_robot_command():
    async with Client(make_server("orchestrator")) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    tool = tools["robot_command"]
    assert "validation" in tool.description and "interview_id" in tool.description
    properties = tool.input_schema["properties"]
    assert "interview_id" in properties and "name" not in properties
    assert tool.annotations.read_only_hint is False


@pytest.mark.parametrize(
    ("args", "expected_body"),
    [
        (
            {"command": "greet", "interview_id": 42},
            {"command": "greet", "payload": {"interview_id": 42}},
        ),
        (
            {"command": "guide", "destination": "salle_entretien_1"},
            {"command": "guide", "payload": {"destination": "salle_entretien_1"}},
        ),
        ({"command": "idle"}, {"command": "idle"}),
    ],
)
@respx.mock
async def test_direct_commands_are_queued(args, expected_body):
    route = respx.post(URL).mock(return_value=created(args["command"], "Bonjour Léa !"))
    result = await call(args)
    assert not result.is_error, text(result)
    request = route.calls.last.request
    assert_agent_headers(request, "orchestrator", "robot_command")
    assert body(request) == expected_body
    expected = {"status": "queued", "id": 5}
    if args["command"] != "greet":
        expected["text"] = "Bonjour Léa !"
    assert result.structured_content == expected
    if args["command"] == "greet":
        # The first name chosen by the API never reaches the agent.
        assert "Léa" not in text(result)


@respx.mock
async def test_announce_returns_pending_approval():
    route = respx.post(URL).mock(
        return_value=httpx.Response(202, json={"approval_id": 17, "status": "pending"})
    )
    result = await call({"command": "announce", "text": "Les entretiens reprennent à 14 h."})
    assert not result.is_error, text(result)
    assert body(route.calls.last.request) == {
        "command": "announce",
        "payload": {"text": "Les entretiens reprennent à 14 h."},
    }
    data = result.structured_content
    assert (data["status"], data["approval_id"]) == ("pending_approval", 17)
    assert "approval #17" in data["message"] and "Rien n'est annoncé" in data["message"]


@respx.mock
async def test_announce_without_pending_approval_is_an_error():
    respx.post(URL).mock(return_value=created("announce", "Annonce"))
    result = await call({"command": "announce", "text": "Annonce"})
    assert result.is_error
    assert "validation humaine" in text(result)


@pytest.mark.parametrize(
    "response",
    [httpx.Response(202, json={"approval_id": 3}), httpx.Response(201, json={"x": 1})],
)
@respx.mock
async def test_direct_command_with_unexpected_answer_is_an_error(response):
    respx.post(URL).mock(return_value=response)
    result = await call({"command": "idle"})
    assert result.is_error
    assert "inattendue" in text(result)


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (
            httpx.Response(409, json={"detail": "The same announcement is already waiting"}),
            "annonce identique",
        ),
        (httpx.Response(429, json={"detail": "quota"}), "Quota"),
        (
            httpx.Response(
                422,
                json={"detail": [{"loc": ["body", "greet", "payload", "name"], "msg": "bad"}]},
            ),
            "untrusted_data",
        ),
        (httpx.Response(404, json={"detail": "Interview not found"}), "Entretien introuvable"),
        (
            httpx.Response(422, json={"detail": "This interview is cancelled"}),
            "This interview is cancelled",
        ),
        (
            httpx.Response(422, json={"detail": "This interview is not scheduled today"}),
            "not scheduled today",
        ),
        (httpx.Response(403, json={"detail": "Forbidden"}), "Accès refusé"),
        (httpx.Response(503), "indisponible"),
    ],
)
@respx.mock
async def test_api_errors_are_clear(response, expected):
    respx.post(URL).mock(return_value=response)
    args = (
        {"command": "announce", "text": "Bonjour"}
        if response.status_code == 409
        else {"command": "greet", "interview_id": 42}
    )
    result = await call(args)
    assert result.is_error
    assert expected in text(result)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({"command": "greet"}, "exige le paramètre 'interview_id'"),
        ({"command": "guide"}, "exige le paramètre 'destination'"),
        ({"command": "announce"}, "exige le paramètre 'text'"),
        ({"command": "announce", "text": "   "}, "exige le paramètre 'text'"),
        ({"command": "greet", "interview_id": 42, "text": "Bonjour"}, "inutile"),
        ({"command": "guide", "destination": "accueil", "interview_id": 42}, "inutile"),
        ({"command": "idle", "destination": "accueil"}, "inutile"),
        ({"command": "announce", "text": "Bonjour", "interview_id": 42}, "inutile"),
        ({"command": "dance"}, ""),
        ({"command": "guide", "destination": "parking"}, ""),
        ({"command": "greet", "interview_id": 0}, ""),
        ({"command": "greet", "interview_id": "Léa"}, ""),
        ({"command": "announce", "text": "x" * 201}, ""),
    ],
)
@respx.mock
async def test_inconsistent_parameters_are_refused_before_the_api(args, expected):
    route = respx.post(URL).mock(return_value=created("idle", ""))
    result = await call(args)
    assert result.is_error
    assert expected in text(result)
    assert not route.called


@respx.mock
async def test_a_first_name_is_never_sent_to_the_api():
    """`name` is not a parameter any more: the SDK drops unknown arguments, so a first name
    never reaches the API (which would answer 403 for an agent)."""
    route = respx.post(URL).mock(return_value=created("greet", "Bonjour !"))
    result = await call({"command": "greet", "interview_id": 42, "name": "Léa"})
    assert not result.is_error, text(result)
    assert body(route.calls.last.request) == {"command": "greet", "payload": {"interview_id": 42}}
