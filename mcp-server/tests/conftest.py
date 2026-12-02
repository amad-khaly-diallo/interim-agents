"""Shared fixtures. The API is simulated with respx: no network, no database."""

import pytest

from server.api_client import ApiClient
from server.app import build_server
from server.config import Settings

API = "http://api.test"
# Fictitious test tokens (>= 32 chars, no placeholder). TOKENS: MCP server -> API.
TOKENS = {
    "orchestrator": "orch-test-token-0123456789abcdefghijkl",
    "recruiter": "recr-test-token-0123456789abcdefghijkl",
    "scheduler": "sche-test-token-0123456789abcdefghijkl",
    "followup": "foll-test-token-0123456789abcdefghijkl",
}

# OpenClaw -> MCP server.
MCP_TOKENS = {agent: f"mcp-{token}" for agent, token in TOKENS.items()}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_settings(**overrides: str) -> Settings:
    values = {f"agent_token_{agent}": token for agent, token in TOKENS.items()}
    values |= {f"mcp_token_{agent}": token for agent, token in MCP_TOKENS.items()}
    values.update(overrides)
    # _env_file=None: never read the developer's real `.env` in tests.
    return Settings(_env_file=None, api_base_url=API, **values)


def make_server(agent: str):
    return build_server(agent, ApiClient(API, TOKENS[agent], agent))


@pytest.fixture
def settings() -> Settings:
    return make_settings()
