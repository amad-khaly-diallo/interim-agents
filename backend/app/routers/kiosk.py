"""Routes of the reception kiosk (robot level 1). No business logic here.

Listed one by one in `permissions.PUBLIC_ROUTES` (outside the JWT / agent tokens, like the
candidate portal): `Authorization` is ignored and never journaled. The kiosk authenticates with
`X-Kiosk-Token: <KIOSK_TOKEN>` (`app.services.kiosk`), never in a URL.

Real time: `GET /kiosk/stream` (SSE, same format and heartbeat as `/events/stream`) forwards
only `robot_commands.created`, with the kiosk fields. `Last-Event-ID` is deliberately NOT
replayed: the in-memory history cannot tell whether a command was done or expired since. On
every (re)connection, the kiosk first opens the stream, then reads `GET /kiosk/commands` (the
source of truth, expiry applied) and skips ids it already handled.

The stream ends after `STREAM_MAX_SECONDS` (1 h) with a `stream.reconnect` event: the kiosk
reconnects (same procedure). This bounds a stream opened with a token rotated since.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app import events
from app.db import get_db
from app.models.robot_command import RobotCommandStatus
from app.routers.events import TOO_MANY_STREAMS, event_stream
from app.schemas.robot_command import KioskCommandRead, KioskStatusRead, KioskStatusUpdate
from app.services import kiosk
from app.services import robot_commands as service
from app.services.portal_limiter import TOO_MANY_REQUESTS

INVALID_TOKEN = "Invalid or missing kiosk token"
NOT_FOUND = "Robot command not found"
NOT_PENDING = "This command is no longer pending"
# Tests only: end the kiosk stream after this many events (None = no limit).
STREAM_MAX_EVENTS: int | None = None
STREAM_MAX_SECONDS = 3600.0
RECONNECT_EVENT = 'event: stream.reconnect\ndata: {"type":"stream.reconnect"}\n\n'

DbSession = Annotated[Session, Depends(get_db)]


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def require_kiosk(request: Request, x_kiosk_token: Annotated[str | None, Header()] = None) -> None:
    """401 without the right token; 429 after too many wrong ones from this IP."""
    if kiosk.check_token(x_kiosk_token):
        return
    ip = request.client.host if request.client else "unknown"
    wait = kiosk.token_failures.hit(ip)
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY_REQUESTS, headers={"Retry-After": str(wait)}
        )
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED, INVALID_TOKEN, headers={"WWW-Authenticate": "KioskToken"}
    )


router = APIRouter(
    prefix="/kiosk", tags=["kiosk"], dependencies=[Depends(require_kiosk), Depends(_no_store)]
)


@router.get("/commands", response_model=list[KioskCommandRead])
def list_pending_commands(db: DbSession):
    """Pending commands, oldest first (20 at most). Older than 10 minutes -> `expired`."""
    return service.pending_for_kiosk(db)


@router.get("/stream", response_class=StreamingResponse)
async def stream_commands() -> StreamingResponse:
    """SSE of new commands. At most 2 kiosk streams at once (503 beyond). No replay.
    Closed after 1 h with a `stream.reconnect` event."""
    slot = kiosk.acquire_stream()
    if slot is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, TOO_MANY_STREAMS)
    try:
        subscription = events.subscribe()
    except events.TooManySubscribersError:
        slot.release()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, TOO_MANY_STREAMS) from None

    ends_at = datetime.now(UTC) + timedelta(seconds=STREAM_MAX_SECONDS)

    async def generator():
        try:
            async for chunk in event_stream(
                subscription,
                None,
                max_events=STREAM_MAX_EVENTS,
                expires_at=ends_at,
                transform=service.kiosk_event,
                end_message=RECONNECT_EVENT,
            ):
                yield chunk
        finally:
            slot.release()

    def cleanup() -> None:  # also runs if the body was never iterated
        events.unsubscribe(subscription)
        slot.release()

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        background=BackgroundTask(cleanup),
    )


@router.post("/commands/{command_id}/status", response_model=KioskStatusRead)
def report_status(command_id: int, payload: KioskStatusUpdate, db: DbSession):
    """`pending` -> `done` | `failed` only (409 otherwise, e.g. already done or expired)."""
    try:
        command = service.complete(db, command_id, RobotCommandStatus(payload.status))
    except service.RobotCommandNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from None
    except service.RobotCommandNotPendingError:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_PENDING) from None
    return KioskStatusRead(id=command.id, status=command.status, completed_at=command.completed_at)
