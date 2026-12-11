"""Real-time stream of events for the dashboard (Server-Sent Events). Humans only.

`GET /events/stream` answers `text/event-stream`. Each event is sent as:

    id: <increasing integer>
    event: <type, e.g. approvals.created>
    data: <JSON on one line>

A comment line (`: heartbeat`) is sent every `HEARTBEAT_SECONDS` to keep proxies from closing
an idle connection. On reconnection, send the last received id in the `Last-Event-ID` header:
the events published after it that are still in the in-memory history are replayed first.

Authentication uses the `Authorization: Bearer <jwt>` header like every other route. The
browser's `EventSource` cannot send headers, so the dashboard reads this stream with `fetch()`
and a `ReadableStream` (never put the token in the URL: it would end up in server logs).

If the client is too slow and its queue overflows, the stream ends: the client reconnects with
`Last-Event-ID` and catches up from the history.

The stream closes when the dashboard JWT expires (after an `auth.expired` event): the client
must log in again and reconnect. At most `events.MAX_SUBSCRIBERS` streams at once (503 beyond).
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import StreamingResponse

from app import events
from app.auth import HumanPrincipal, require_human

router = APIRouter(prefix="/events", tags=["events"], dependencies=[Depends(require_human)])

HEARTBEAT_SECONDS = 15.0
TOO_MANY_STREAMS = "Too many open event streams: retry later"
EXPIRED_EVENT = 'event: auth.expired\ndata: {"type":"auth.expired"}\n\n'
# Tests only: end the stream after this many events (None = endless, the production value).
STREAM_MAX_EVENTS: int | None = None


def format_event(event: events.Event) -> str:
    data = json.dumps(
        {"type": event.type, "at": event.at.isoformat(), "data": event.data},
        ensure_ascii=False,
        default=str,
        separators=(",", ":"),
    )  # json.dumps never emits a raw newline: one `data:` line is enough
    return f"id: {event.id}\nevent: {event.type}\ndata: {data}\n\n"


def parse_last_event_id(value: str | None) -> int | None:
    if value is None or not value.strip().isdigit():
        return None
    return int(value.strip())


async def event_stream(
    subscription: events.Subscription,
    last_event_id: int | None,
    *,
    heartbeat_seconds: float = HEARTBEAT_SECONDS,
    max_events: int | None = None,
    expires_at: datetime | None = None,
    transform: Callable[[events.Event], events.Event | None] | None = None,
    end_message: str = EXPIRED_EVENT,
) -> AsyncIterator[str]:
    """Replay the history after `last_event_id`, then live events, with heartbeats.

    Ends at `expires_at` with `end_message` (default: the `auth.expired` event of the dashboard
    JWT expiry; the kiosk stream sends `stream.reconnect` after its maximum duration).
    `transform` (kiosk stream) filters and projects events: None = not sent (and not counted).

    The caller subscribes *before* calling this so no event can fall between the replay and
    the live part; duplicates (in both) are skipped by id.
    """
    sent = 0
    last_sent = 0
    last_write = time.monotonic()
    try:
        yield "retry: 3000\n\n"
        if last_event_id is not None:
            for raw in events.since(last_event_id):
                event = transform(raw) if transform else raw
                if event is None:
                    continue
                yield format_event(event)
                last_sent, sent = event.id, sent + 1
                if max_events is not None and sent >= max_events:
                    return
        while not subscription.overflowed:
            timeout = heartbeat_seconds
            if expires_at is not None:
                remaining = (expires_at - datetime.now(UTC)).total_seconds()
                if remaining <= 0:
                    yield end_message
                    return
                timeout = min(timeout, remaining)
            try:
                raw = await asyncio.wait_for(subscription.queue.get(), timeout)
            except TimeoutError:
                if expires_at is None or datetime.now(UTC) < expires_at:
                    yield ": heartbeat\n\n"
                    last_write = time.monotonic()
                continue
            event = transform(raw) if transform else raw
            if event is None or event.id <= last_sent:
                # Filtered-out events still reset the wait: keep the connection alive anyway.
                if time.monotonic() - last_write >= heartbeat_seconds:
                    yield ": heartbeat\n\n"
                    last_write = time.monotonic()
                continue
            yield format_event(event)
            last_write = time.monotonic()
            last_sent, sent = event.id, sent + 1
            if max_events is not None and sent >= max_events:
                return
    finally:
        events.unsubscribe(subscription)


@router.get("/stream", response_class=StreamingResponse)
async def stream_events(
    principal: HumanPrincipal,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Server-Sent Events. Use `fetch()` with the `Authorization` header (not `EventSource`)."""
    try:
        subscription = events.subscribe()
    except events.TooManySubscribersError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, TOO_MANY_STREAMS) from None
    generator = event_stream(
        subscription,
        parse_last_event_id(last_event_id),
        max_events=STREAM_MAX_EVENTS,
        expires_at=principal.expires_at,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
