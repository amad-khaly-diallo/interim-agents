"""Journal of every API call made by an agent (table `agent_actions`, golden rule #2).

A pure ASGI middleware (not `BaseHTTPMiddleware`: it would buffer streaming responses):
1. authenticates the caller once (the result is reused by `app.auth.authorize`);
2. for agent calls, captures the query string and JSON body (passed through untouched),
   then the status code and JSON response;
3. after the response, writes one `agent_actions` row in its **own** session (never the
   request's session, which may have been rolled back), then publishes `agent_actions.created`.

Logged: every request authenticated as an agent, whatever its outcome (200, 202, 401...404,
422, 500), plus rejected credentials that look like agent calls (agent `unknown`): a bearer
token that is not a JWT, or an `X-Agent-Tool` header. Requests without any credentials, and
expired dashboard sessions, are not agent calls and are not logged.

Never logged: the `Authorization` header (only the query and body are kept). Strings are
cleaned like any API input (`sanitize_text`: PostgreSQL JSONB also refuses NUL characters) and
each JSON document is truncated to `MAX_JSON_BYTES`.

A failure to write the journal is logged server-side and never breaks the API response.
"""

import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import auth, events
from app.db import get_db
from app.models.agent_action import AgentAction, AgentActionStatus
from app.schemas.common import sanitize_text

logger = logging.getLogger(__name__)

MAX_JSON_BYTES = 10_000
# Bodies are captured up to this size (then marked truncated); requests themselves are untouched.
MAX_CAPTURE_BYTES = 64_000
UNKNOWN_AGENT = "unknown"
STATE_APPROVAL_ID = "approval_id"
TOOL_HEADER = "x-agent-tool"
TOKENS_HEADER = "x-agent-tokens"
TOOL_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
MAX_TOKENS = 100_000_000
PATH_MAX_LENGTH = 500


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        return {sanitize_text(str(k)): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def bounded_json(value: Any) -> Any:
    """Clean `value`; if its JSON form exceeds MAX_JSON_BYTES, keep a truncated preview."""
    value = _clean(value)
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text.encode()) <= MAX_JSON_BYTES:
        return value
    preview = text.encode()[: MAX_JSON_BYTES - 200].decode(errors="ignore")
    return {"_truncated": True, "_size_bytes": len(text.encode()), "preview": preview}


def _parse_body(body: bytes, complete: bool) -> Any:
    if not body:
        return None
    if not complete:
        return {"_truncated": True, "preview": body[:MAX_JSON_BYTES].decode(errors="replace")}
    try:
        return json.loads(body)
    except ValueError:
        return {"_unparsed": body[:MAX_JSON_BYTES].decode(errors="replace")}


def _query(scope: Scope) -> dict[str, Any]:
    raw = scope.get("query_string", b"").decode(errors="replace")
    parsed = parse_qs(raw, keep_blank_values=True)
    return {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}


def _tool_name(headers: dict[str, str], method: str, template: str) -> str:
    tool = headers.get(TOOL_HEADER, "").strip()
    return tool if TOOL_RE.fullmatch(tool) else f"{method} {template}"[:200]


def _tokens(headers: dict[str, str]) -> int | None:
    raw = headers.get(TOKENS_HEADER, "").strip()
    if not raw.isdigit():
        return None
    value = int(raw)
    return value if value <= MAX_TOKENS else None


def _is_agent_attempt(headers: dict[str, str]) -> bool:
    """Rejected credentials worth logging as an `unknown` agent."""
    if TOOL_HEADER in headers:
        return True
    token = auth.bearer_token(headers.get("authorization"))
    return token is not None and not auth.looks_like_jwt(token)


SessionContext = Callable[[], AbstractContextManager[Session]]


class AgentAuditMiddleware:
    def __init__(self, app: ASGIApp, fastapi_app: FastAPI) -> None:
        self.app = app
        self.fastapi_app = fastapi_app

    @contextmanager
    def _session(self) -> Iterator[Session]:
        """A fresh session from the app's DB provider (honours `dependency_overrides` in tests)."""
        provider = self.fastapi_app.dependency_overrides.get(get_db, get_db)
        generator = provider()
        try:
            yield next(generator)
        finally:
            generator.close()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        state = scope.setdefault("state", {})
        principal = auth.authenticate(headers.get("authorization"))
        state[auth.STATE_PRINCIPAL] = principal
        state[auth.STATE_RESOLVED] = True

        if principal is not None and not principal.is_agent:
            await self.app(scope, receive, send)  # humans: no capture, streaming untouched
            return

        request_body = bytearray()
        request_complete = True
        response_body = bytearray()
        response: dict[str, Any] = {"status": 500, "json": False, "complete": True}

        async def receive_wrapper() -> Message:
            nonlocal request_complete
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                room = MAX_CAPTURE_BYTES - len(request_body)
                if len(chunk) > room:
                    request_complete = False
                request_body.extend(chunk[: max(room, 0)])
            return message

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                response["status"] = message["status"]
                content_type = dict(message.get("headers", [])).get(b"content-type", b"")
                response["json"] = content_type.startswith(b"application/json")
            elif message["type"] == "http.response.body" and response["json"]:
                chunk = message.get("body", b"")
                room = MAX_CAPTURE_BYTES - len(response_body)
                if len(chunk) > room:
                    response["complete"] = False
                response_body.extend(chunk[: max(room, 0)])
            await send(message)

        start = time.perf_counter()
        try:
            await self.app(scope, receive_wrapper, send_wrapper)
        finally:
            duration_ms = int((time.perf_counter() - start) * 1000)
            status_code = response["status"]
            if principal is not None or (status_code == 401 and _is_agent_attempt(headers)):
                route = scope.get("route")
                template = getattr(route, "path", None) or scope["path"]
                method = scope["method"]
                action = AgentAction(
                    agent=principal.name if principal else UNKNOWN_AGENT,
                    tool=_tool_name(headers, method, template),
                    method=method,
                    path=scope["path"][:PATH_MAX_LENGTH],
                    input_json=bounded_json(
                        {
                            "query": _query(scope),
                            "body": _parse_body(bytes(request_body), request_complete),
                        }
                    ),
                    output_json=bounded_json(
                        _parse_body(bytes(response_body), response["complete"])
                    )
                    if response["json"]
                    else None,
                    status_code=status_code,
                    status=_status(status_code, state.get(STATE_APPROVAL_ID)).value,
                    duration_ms=duration_ms,
                    tokens=_tokens(headers),
                    approval_id=state.get(STATE_APPROVAL_ID),
                )
                await run_in_threadpool(self._write, action)

    def _write(self, action: AgentAction) -> None:
        try:
            with self._session() as db:
                db.add(action)
                db.commit()
                db.refresh(action)
        except Exception:  # the journal must never break the API response
            logger.exception("Could not write agent_actions row (agent=%s)", action.agent)
            return
        events.publish(
            "agent_actions.created",
            {
                "id": action.id,
                "agent": action.agent,
                "tool": action.tool,
                "status": action.status,
                "status_code": action.status_code,
                "duration_ms": action.duration_ms,
                "approval_id": action.approval_id,
            },
        )


def _status(status_code: int, approval_id: int | None) -> AgentActionStatus:
    if approval_id is not None and status_code == 202:
        return AgentActionStatus.PENDING_APPROVAL
    return AgentActionStatus.OK if status_code < 400 else AgentActionStatus.ERROR
