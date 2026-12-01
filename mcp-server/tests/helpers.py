import json

import httpx

from tests.conftest import TOKENS


def assert_agent_headers(request: httpx.Request, agent: str, tool: str) -> None:
    assert request.headers["Authorization"] == f"Bearer {TOKENS[agent]}"
    assert request.headers["X-Agent-Tool"] == tool


def body(request: httpx.Request) -> dict:
    return json.loads(request.content)


def text(result) -> str:
    return " ".join(getattr(c, "text", "") for c in result.content)
