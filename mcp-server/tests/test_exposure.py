"""Least privilege: each agent sees exactly its tools, aligned with the backend allow-list."""

import importlib.util
from pathlib import Path

import pytest
from mcp import Client

from server.tools import AGENT_TOOLS, TOOL_ROUTES, TOOLS
from tests.conftest import make_server

EXPECTED = {
    "recruiter": {"search_candidates", "get_candidate", "list_open_missions", "score_application"},
    "scheduler": {"list_free_slots", "book_interview"},
    "orchestrator": {
        "search_candidates",
        "get_candidate",
        "list_open_missions",
        "list_free_slots",
        "list_clients",
        "create_mission",
        "propose_candidates_to_client",
        "robot_command",
        "list_today_interviews",
    },
    "followup": {"get_candidate", "send_candidate_message"},
}
PERMISSIONS = Path(__file__).resolve().parents[2] / "backend" / "app" / "permissions.py"


@pytest.mark.anyio
@pytest.mark.parametrize("agent", sorted(EXPECTED))
async def test_each_agent_sees_exactly_its_tools(agent):
    async with Client(make_server(agent)) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == EXPECTED[agent]
    for tool in tools:
        assert tool.description and len(tool.description) > 80
        spec = TOOLS[tool.name]
        assert tool.annotations.read_only_hint is (spec.routes[0][0] == "GET")


@pytest.mark.parametrize(
    "tool",
    [
        "book_interview",
        "create_mission",
        "propose_candidates_to_client",
        "send_candidate_message",
        "robot_command",
    ],
)
def test_write_tools_are_not_read_only_nor_idempotent(tool):
    annotations = TOOLS[tool].annotations
    assert annotations.read_only_hint is False
    assert annotations.idempotent_hint is False


def test_every_tool_declares_its_routes():
    assert set(TOOL_ROUTES) == set(TOOLS)
    assert all(TOOL_ROUTES.values())
    assert {name for names in AGENT_TOOLS.values() for name in names} <= set(TOOLS)


def test_tools_only_call_routes_allowed_to_the_agent():
    if not PERMISSIONS.exists():
        pytest.skip("backend/app/permissions.py not found")
    spec = importlib.util.spec_from_file_location("backend_permissions", PERMISSIONS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for agent, tool_names in AGENT_TOOLS.items():
        for tool in tool_names:
            for method, template in TOOL_ROUTES[tool]:
                assert module.agent_may_call(agent, method, template), (
                    f"{agent}.{tool} calls {method} {template}, refused by the backend allow-list"
                )
