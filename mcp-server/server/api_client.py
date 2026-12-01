"""Outbound HTTP calls to the business API, on behalf of one agent.

Every request carries the agent's Bearer token and `X-Agent-Tool` (the API logs it in
`agent_actions`). API errors become `ToolError`s with a short message the LLM can act on, which
never contains the token nor the internal API URL.
"""

import logging
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from server.untrusted import wrap_untrusted

logger = logging.getLogger(__name__)

MAX_DETAIL_LENGTH = 300
ACCESS_DENIED = "Accès refusé par l'API (configuration de l'agent)."
UNAVAILABLE = "API indisponible, réessayer plus tard."


class ApiError(ToolError):
    """An API call that did not succeed. `status` is None for timeouts and network errors."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _short_detail(response: httpx.Response) -> str:
    """The API `detail` as one short line (FastAPI validation errors are a list)."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):
        parts = []
        for item in detail[:3]:
            if isinstance(item, dict):
                loc = ".".join(str(p) for p in item.get("loc", []) if p != "body")
                parts.append(f"{loc}: {item.get('msg', '')}" if loc else str(item.get("msg", "")))
        detail = "; ".join(parts)
    if not isinstance(detail, str) or not detail.strip():
        detail = "Requête refusée par l'API."
    detail = " ".join(detail.split())
    if len(detail) > MAX_DETAIL_LENGTH:
        detail = detail[: MAX_DETAIL_LENGTH - 3] + "..."
    return detail


class ApiClient:
    """Calls the API with the token of one agent. One instance per agent."""

    def __init__(self, base_url: str, token: str, agent: str, timeout: float = 10.0) -> None:
        self._base_url = base_url
        self._token = token
        self.agent = agent
        self._timeout = timeout

    def __repr__(self) -> str:  # never leak the token in logs or tracebacks
        return f"ApiClient(agent={self.agent!r})"

    async def request(
        self,
        method: str,
        path: str,
        *,
        tool: str,
        resource: str = "Ressource",
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Return the response if 2xx, else raise `ApiError` with an LLM-friendly message."""
        headers = {"Authorization": f"Bearer {self._token}", "X-Agent-Tool": tool}
        if params:
            params = {k: v for k, v in params.items() if v is not None}
        try:
            async with httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout) as client:
                response = await client.request(
                    method, path, params=params, json=json, headers=headers
                )
        except httpx.HTTPError as exc:
            logger.warning("API call failed: tool=%s error=%s", tool, type(exc).__name__)
            raise ApiError(UNAVAILABLE) from None

        status = response.status_code
        if 200 <= status < 300:
            return response
        logger.info("API refused: tool=%s %s %s -> %s", tool, method, path, status)
        if status in (401, 403):
            raise ApiError(ACCESS_DENIED, status)
        if status == 404:
            raise ApiError(f"{resource} introuvable.", status)
        if status in (409, 422):
            # The detail may echo text written by a candidate or a client: frame it (rule 7).
            raise ApiError(wrap_untrusted(_short_detail(response), "api_error"), status)
        if status >= 500:
            raise ApiError(UNAVAILABLE, status)
        raise ApiError(f"Requête refusée par l'API (HTTP {status}).", status)
