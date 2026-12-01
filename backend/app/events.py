"""In-memory event bus feeding the dashboard (`GET /events/stream`, SSE).

Services call `publish(...)` after every state change. Each event gets a strictly increasing
id (used as the SSE `id:` so a reconnecting client can send `Last-Event-ID` and replay what it
missed from the history).

Thread safety: sync routes run in Starlette's thread pool, while subscribers are
`asyncio.Queue`s living on the event loop, and `asyncio.Queue` is not thread-safe. So
`subscribe()` captures the running loop, and `publish()` hands each event over with
`loop.call_soon_threadsafe`. A lock protects the id counter, the history and the subscriber set.

Back-pressure: a subscriber whose queue is full is marked `overflowed` (the API never blocks);
the stream then ends and the client reconnects with `Last-Event-ID`, replaying from the history.

Single-process only: with several workers, a broker (e.g. Postgres LISTEN/NOTIFY) will be needed.
"""

import asyncio
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

HISTORY_SIZE = 200
MAX_SUBSCRIBERS = 20  # simultaneous SSE streams (memory bound; 503 beyond)


class TooManySubscribersError(Exception):
    """Raised by `subscribe` when MAX_SUBSCRIBERS streams are already open."""


@dataclass(frozen=True)
class Event:
    id: int
    type: str
    data: dict[str, Any]
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(eq=False)
class Subscription:
    queue: asyncio.Queue[Event]
    loop: asyncio.AbstractEventLoop
    overflowed: bool = False

    def _deliver(self, event: Event) -> None:
        """Runs on the subscriber's loop thread."""
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.overflowed = True


_lock = threading.Lock()
_history: deque[Event] = deque(maxlen=HISTORY_SIZE)
_subscribers: set[Subscription] = set()
_last_id = 0


def publish(event_type: str, data: dict[str, Any]) -> Event:
    """Record an event and push it to every subscriber. Safe from any thread, never blocks."""
    global _last_id
    with _lock:
        _last_id += 1
        event = Event(id=_last_id, type=event_type, data=data)
        _history.append(event)
        subscribers = list(_subscribers)
    for subscription in subscribers:
        try:
            subscription.loop.call_soon_threadsafe(subscription._deliver, event)
        except RuntimeError:  # loop closed: the client is gone
            unsubscribe(subscription)
    return event


def subscribe(maxsize: int = 100) -> Subscription:
    """Must be called from the event loop that will consume the queue.

    Raises `TooManySubscribersError` beyond MAX_SUBSCRIBERS (checked atomically).
    """
    subscription = Subscription(
        queue=asyncio.Queue(maxsize=maxsize), loop=asyncio.get_running_loop()
    )
    with _lock:
        if len(_subscribers) >= MAX_SUBSCRIBERS:
            raise TooManySubscribersError
        _subscribers.add(subscription)
    return subscription


def unsubscribe(subscription: Subscription) -> None:
    with _lock:
        _subscribers.discard(subscription)


def subscriber_count() -> int:
    with _lock:
        return len(_subscribers)


def recent(limit: int = 50) -> list[Event]:
    with _lock:
        return list(_history)[-limit:]


def since(last_id: int | None) -> list[Event]:
    """Events of the history published after `last_id` (all of them if None).

    An id greater than the last one ever published comes from a previous process (ids restart
    at 1 after a restart): the whole history is returned rather than nothing.
    """
    with _lock:
        if last_id is None or last_id > _last_id:
            return list(_history)
        return [event for event in _history if event.id > last_id]


def forget(predicate: Callable[[Event], bool]) -> int:
    """Remove from the history every event matching `predicate` (e.g. data of a deleted person).

    Events already delivered to subscriber queues are not recalled. Returns the number removed.
    """
    with _lock:
        kept = [event for event in _history if not predicate(event)]
        removed = len(_history) - len(kept)
        _history.clear()
        _history.extend(kept)
    return removed


def clear_history() -> None:
    """Tests only. Ids keep increasing so `Last-Event-ID` semantics stay valid."""
    with _lock:
        _history.clear()
