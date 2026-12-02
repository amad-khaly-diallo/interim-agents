"""Pure ASGI middlewares protecting the API before any body is parsed.

Both are placed *inside* `AgentAuditMiddleware` (a refused agent call is still journaled) and
inside the CORS middleware (the browser can read the 413 / 429).
"""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services import portal_limiter

# The largest legitimate body is a CV: 20 000 characters, at most 120 kB once JSON-escaped.
MAX_BODY_BYTES = 256 * 1024
BODY_TOO_LARGE = "Request body too large"
APPLICATIONS_PATH = "/portal/applications"


def _declared_length(scope: Scope) -> int:
    for name, value in scope["headers"]:
        if name.lower() == b"content-length" and value.isdigit():
            return int(value)
    return 0  # absent (chunked) or malformed: the bytes are counted anyway


class BodyLimitMiddleware:
    """413 beyond `max_bytes`, from `Content-Length` or by counting the received bytes.

    The body is read here (bounded buffer) then replayed as one message. Raising from `receive`
    instead would not work: FastAPI turns any error while reading the body into a 400. Responses
    are untouched, and later `receive` calls (SSE waiting for a disconnection) go straight
    to the server.
    """

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Connection: close, the rest of the body is never read.
        response = JSONResponse(
            {"detail": BODY_TOO_LARGE}, status_code=413, headers={"Connection": "close"}
        )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if _declared_length(scope) > self.max_bytes:
            await self._refuse(scope, receive, send)
            return

        body = bytearray()
        pending: list[Message] = []
        while True:
            message = await receive()
            if message["type"] != "http.request":  # client gone: let the app find out
                pending.append(message)
                break
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                await self._refuse(scope, receive, send)
                return
            if not message.get("more_body", False):
                pending.append({"type": "http.request", "body": bytes(body), "more_body": False})
                break

        async def replay() -> Message:
            return pending.pop(0) if pending else await receive()

        await self.app(scope, replay, send)


class PortalAttemptsMiddleware:
    """Wide per-IP limit on `POST /portal/applications`, counted before the body is read.

    Every attempt counts, even malformed (413, 422). The stricter limit on well-formed
    submissions stays in the route.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"].rstrip("/") == APPLICATIONS_PATH
        ):
            client = scope.get("client")
            wait = portal_limiter.attempts.hit(client[0] if client else "unknown")
            if wait is not None:
                response = JSONResponse(
                    {"detail": portal_limiter.TOO_MANY_REQUESTS},
                    status_code=429,
                    headers={"Retry-After": str(wait), "Connection": "close"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
