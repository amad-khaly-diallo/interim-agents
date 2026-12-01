"""Shared building blocks of the tools: the spec of a tool and the common annotations."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mcp.types import ToolAnnotations

from server.api_client import ApiClient

Route = tuple[str, str]  # (HTTP method, FastAPI route template), as in backend permissions

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)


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
