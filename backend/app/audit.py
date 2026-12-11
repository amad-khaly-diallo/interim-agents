"""Journal of every API call made by an agent (table `agent_actions`, golden rule #2).

A pure ASGI middleware (not `BaseHTTPMiddleware`: it would buffer streaming responses):
1. authenticates the caller once (the result is reused by `app.auth.authorize`);
2. for agent calls, captures the query string and JSON body (passed through untouched),
   then the status code and a minimal view of the JSON response;
3. after the response, writes one `agent_actions` row in its **own** session (never the
   request's session, which may have been rolled back), then publishes `agent_actions.created`.

What is logged:
- every request authenticated as an agent, whatever its outcome (200, 202, 401...404, 422, 500);
- rejected credentials that look like agent calls (a bearer token that is not a JWT, or an
  `X-Agent-Tool` header), as agent `unknown`: method, path, status code and client IP only,
  never a body, and at most `UNKNOWN_MAX_PER_MINUTE` rows per minute (globally) so that a
  credential-stuffing burst cannot flood the table; beyond, a server log line only.
Requests without any credentials, and expired dashboard sessions, are not agent calls.
The candidate portal (`/portal/...`) and the reception kiosk (`/kiosk/...`) are never journaled:
`Authorization` is ignored there (they have their own token), so every caller is an anonymous
visitor, and the journal must hold neither CVs nor portal / kiosk tokens.

Data minimisation (GDPR):
- the `Authorization` header is never stored, nor any body of a public route (`/auth/login`);
- keys containing password / token / secret / authorization are masked, recursively;
- the output of a successful GET is not stored: only the `id` of a detail, or the number of
  items of a list (personal data stays in the business tables, where it can be erased);
- strings are cleaned like any API input (`sanitize_text`; JSONB also refuses NUL) and each
  JSON document is truncated to `MAX_JSON_BYTES`.

`X-Agent-Tool` and `X-Agent-Tokens` are **declarative**: sent by the MCP server, not verified.
They help reading the journal; the trusted facts are the agent (from its token), the method,
the path and the status code.

Fail-open choice: a failure to write the journal is logged server-side and never breaks the
API response (availability over traceability, acceptable for a demo). A stricter deployment
would refuse the agent call (fail-closed) or write the journal in the request transaction.
"""

import json
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import auth, events, permissions
from app.db import get_db
from app.models.agent_action import AgentAction, AgentActionStatus
from app.schemas.common import sanitize_text

logger = logging.getLogger(__name__)

MAX_JSON_BYTES = 10_000
# Bodies are captured up to this size (then marked truncated); requests themselves are untouched.
MAX_CAPTURE_BYTES = 64_000
# Successful GET: only the beginning is kept, to read the `id` of a detail response.
GET_HEAD_BYTES = 256
UNKNOWN_AGENT = "unknown"
UNKNOWN_MAX_PER_MINUTE = 30
STATE_APPROVAL_ID = "approval_id"
TOOL_HEADER = "x-agent-tool"
TOKENS_HEADER = "x-agent-tokens"
TOOL_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
ID_RE = re.compile(rb'^\s*\{\s*"id"\s*:\s*(\d+)')
MAX_TOKENS = 100_000_000
PATH_MAX_LENGTH = 500
MASK = "[masqué]"
SENSITIVE_KEY_PARTS = ("password", "token", "secret", "authorization")


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def _clean(value: Any) -> Any:
    """Sanitize strings and mask sensitive keys, recursively."""
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        return {
            sanitize_text(str(k)): MASK if _is_sensitive_key(str(k)) else _clean(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _person_ids(value: Any) -> dict[str, Any]:
    """Ids of a request body cut by the truncation: `app.services.erasure` needs them."""
    body = value.get("body") if isinstance(value, dict) else None
    if not isinstance(body, dict):
        return {}
    ids = {key: body.get(key) for key in ("candidate_id", "application_id")}
    return {k: v for k, v in ids.items() if isinstance(v, int | str) and len(str(v)) <= 20}


def bounded_json(value: Any) -> Any:
    """Clean `value`; if its JSON form exceeds MAX_JSON_BYTES, keep a truncated preview."""
    value = _clean(value)
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text.encode()) <= MAX_JSON_BYTES:
        return value
    preview = text.encode()[: MAX_JSON_BYTES - 200].decode(errors="ignore")
    return {
        "_truncated": True,
        "_size_bytes": len(text.encode()),
        "preview": preview,
        **_person_ids(value),
    }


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


class TopLevelJsonCounter:
    """Counts the items of a top-level JSON array while it streams, without buffering it."""

    def __init__(self) -> None:
        self.depth = 0
        self.in_string = False
        self.escaped = False
        self.is_array: bool | None = None
        self.commas = 0
        self.has_item = False

    def feed(self, chunk: bytes) -> None:
        for byte in chunk:
            char = chr(byte)
            if self.in_string:
                if self.escaped:
                    self.escaped = False
                elif char == "\\":
                    self.escaped = True
                elif char == '"':
                    self.in_string = False
                continue
            if char.isspace():
                continue
            if self.is_array is None:
                self.is_array = char == "["
            if self.depth == 1 and char not in ",]":
                self.has_item = True
            if char == '"':
                self.in_string = True
            elif char in "[{":
                self.depth += 1
            elif char in "]}":
                self.depth -= 1
            elif char == "," and self.depth == 1:
                self.commas += 1

    @property
    def count(self) -> int | None:
        if not self.is_array:
            return None
        return self.commas + 1 if self.has_item else 0


class _WindowLimiter:
    """At most `limit` events per sliding `window` seconds (thread-safe)."""

    def __init__(self, limit: int, window: float = 60.0) -> None:
        self.limit = limit
        self.window = window
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            while self._times and self._times[0] <= now - self.window:
                self._times.popleft()
            if len(self._times) >= self.limit:
                return False
            self._times.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._times.clear()


unknown_limiter = _WindowLimiter(UNKNOWN_MAX_PER_MINUTE)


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

        if scope["path"].startswith(permissions.OWN_TOKEN_PREFIXES):
            state = scope.setdefault("state", {})
            state[auth.STATE_PRINCIPAL] = None  # whatever the Authorization header says
            state[auth.STATE_RESOLVED] = True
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

        method = scope["method"]
        # Public routes have no path parameter: the raw path is their template.
        capture = not permissions.is_public(method, scope["path"])
        is_get = method == "GET"
        request_body = bytearray()
        request_complete = True
        response_body = bytearray()
        counter = TopLevelJsonCounter()
        response: dict[str, Any] = {"status": 500, "json": False, "complete": True}

        async def receive_wrapper() -> Message:
            nonlocal request_complete
            message = await receive()
            if capture and message["type"] == "http.request":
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
            elif message["type"] == "http.response.body" and response["json"] and capture:
                chunk = message.get("body", b"")
                if is_get:
                    counter.feed(chunk)
                limit = GET_HEAD_BYTES if is_get and response["status"] < 400 else MAX_CAPTURE_BYTES
                room = limit - len(response_body)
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
            action: AgentAction | None = None
            if principal is not None:
                route = scope.get("route")
                template = getattr(route, "path", None) or scope["path"]
                action = AgentAction(
                    agent=principal.name,
                    tool=_tool_name(headers, method, template),
                    method=method,
                    path=scope["path"][:PATH_MAX_LENGTH],
                    input_json=bounded_json(
                        {
                            "query": _query(scope),
                            "body": _parse_body(bytes(request_body), request_complete),
                        }
                    )
                    if capture
                    else {"_omitted": "public route"},
                    output_json=self._output(
                        response, bytes(response_body), counter, is_get, capture
                    ),
                    status_code=status_code,
                    status=_status(status_code, state.get(STATE_APPROVAL_ID)).value,
                    duration_ms=duration_ms,
                    tokens=_tokens(headers),
                    approval_id=state.get(STATE_APPROVAL_ID),
                )
            elif status_code == 401 and _is_agent_attempt(headers):
                client = scope.get("client")
                if unknown_limiter.allow():
                    action = AgentAction(
                        agent=UNKNOWN_AGENT,
                        tool=f"{method} {scope['path']}"[:200],
                        method=method,
                        path=scope["path"][:PATH_MAX_LENGTH],
                        input_json={"client_ip": client[0] if client else None},
                        output_json=None,
                        status_code=status_code,
                        status=AgentActionStatus.ERROR.value,
                        duration_ms=duration_ms,
                        tokens=None,
                        approval_id=None,
                    )
                else:
                    logger.warning(
                        "Rejected agent credential (journal capped): %s %s from %s",
                        method,
                        scope["path"][:PATH_MAX_LENGTH],
                        client[0] if client else "?",
                    )
            if action is not None:
                await run_in_threadpool(self._write, action)

    @staticmethod
    def _output(
        response: dict[str, Any],
        body: bytes,
        counter: TopLevelJsonCounter,
        is_get: bool,
        capture: bool,
    ) -> Any:
        if not response["json"] or not capture:
            return None
        if is_get and response["status"] < 400:
            if counter.is_array:
                return {"count": counter.count}
            match = ID_RE.match(body)
            return {"id": int(match.group(1))} if match else None
        return bounded_json(_parse_body(body, response["complete"]))

    def _write(self, action: AgentAction) -> None:
        try:
            with self._session() as db:
                db.add(action)
                db.commit()
                db.refresh(action)
        except Exception:  # fail-open: the journal must never break the API response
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
