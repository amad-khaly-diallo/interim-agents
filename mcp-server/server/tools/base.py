"""Shared building blocks of the tools: the spec of a tool and the common annotations."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from server.api_client import ApiClient

logger = logging.getLogger(__name__)

Route = tuple[str, str]  # (HTTP method, FastAPI route template), as in backend permissions

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)


def pending_approval(response: httpx.Response, tool: str, message: str) -> dict[str, Any]:
    """The result of a sensitive tool: only `202 + approval_id` is acceptable.

    An agent must never act directly: any other answer is an anomaly, reported as an error so the
    agent cannot present the action as done. `message` may contain `{approval_id}`.
    """
    try:
        data = response.json()
    except ValueError:
        data = None
    approval_id = data.get("approval_id") if isinstance(data, dict) else None
    if response.status_code != 202 or not isinstance(approval_id, int):
        logger.warning(
            "%s: unexpected API answer status=%s (no pending approval)", tool, response.status_code
        )
        raise ToolError(
            "Réponse inattendue de l'API (pas de validation humaine en attente). "
            "Ne rien annoncer comme effectué et signaler l'anomalie à un humain."
        )
    return {
        "status": "pending_approval",
        "approval_id": approval_id,
        "message": message.format(approval_id=approval_id),
    }


@dataclass(frozen=True)
class ToolSpec:
    """A tool written once, registered on every agent server that needs it.

    `factory(api)` returns the tool function bound to the API client of one agent (closure),
    so the same code calls the API with the token of whichever agent uses it.
    """

    name: str
    title: str
    description: str
    annotations: ToolAnnotations
    routes: tuple[Route, ...]
    factory: Callable[[ApiClient], Callable[..., Any]]
