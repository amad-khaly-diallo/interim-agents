"""Minimal in-memory event bus.

Services call `publish(...)` after every state change. Subscribers (the future SSE endpoint
`GET /events/stream`) receive events through an `asyncio.Queue`. A short history is kept so
a freshly connected dashboard (and tests) can see recent events.

Single-process only: with several workers, a broker (e.g. Postgres LISTEN/NOTIFY) will be needed.
"""

import asyncio
import contextlib
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

HISTORY_SIZE = 200


@dataclass(frozen=True)
class Event:
    type: str
    data: dict[str, Any]
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


_history: deque[Event] = deque(maxlen=HISTORY_SIZE)
_subscribers: set[asyncio.Queue[Event]] = set()


def publish(event_type: str, data: dict[str, Any]) -> Event:
    """Record an event and push it to every subscriber (non-blocking)."""
    event = Event(type=event_type, data=data)
    _history.append(event)
    for queue in list(_subscribers):
        # A slow consumer must never block the API: drop the event for that subscriber.
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(event)
    return event


def subscribe(maxsize: int = 100) -> asyncio.Queue[Event]:
    queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=maxsize)
    _subscribers.add(queue)
    return queue


def unsubscribe(queue: asyncio.Queue[Event]) -> None:
    _subscribers.discard(queue)


def recent(limit: int = 50) -> list[Event]:
    return list(_history)[-limit:]


def forget(predicate: Callable[[Event], bool]) -> int:
    """Remove from the history every event matching `predicate` (e.g. data of a deleted person).

    Events already delivered to subscriber queues are not recalled. Returns the number removed.
    """
    kept = [event for event in _history if not predicate(event)]
    removed = len(_history) - len(kept)
    _history.clear()
    _history.extend(kept)
    return removed


def clear_history() -> None:
    _history.clear()
