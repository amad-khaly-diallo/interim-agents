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
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse

from app import events
from app.auth import require_human

router = APIRouter(prefix="/events", tags=["events"], dependencies=[Depends(require_human)])

HEARTBEAT_SECONDS = 15.0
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
) -> AsyncIterator[str]:
    """Replay the history after `last_event_id`, then live events, with heartbeats.

    The caller subscribes *before* calling this so no event can fall between the replay and
    the live part; duplicates (in both) are skipped by id.
    """
    sent = 0
    last_sent = 0
    try:
        yield "retry: 3000\n\n"
        if last_event_id is not None:
            for event in events.since(last_event_id):
                yield format_event(event)
                last_sent, sent = event.id, sent + 1
                if max_events is not None and sent >= max_events:
                    return
        while not subscription.overflowed:
            try:
                event = await asyncio.wait_for(subscription.queue.get(), heartbeat_seconds)
            except TimeoutError:
                yield ": heartbeat\n\n"
                continue
            if event.id <= last_sent:
                continue
            yield format_event(event)
            last_sent, sent = event.id, sent + 1
            if max_events is not None and sent >= max_events:
                return
    finally:
        events.unsubscribe(subscription)


@router.get("/stream", response_class=StreamingResponse)
async def stream_events(
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Server-Sent Events. Use `fetch()` with the `Authorization` header (not `EventSource`)."""
    subscription = events.subscribe()
    generator = event_stream(
        subscription, parse_last_event_id(last_event_id), max_events=STREAM_MAX_EVENTS
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
