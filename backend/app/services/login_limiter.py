"""In-memory brute-force protection for `POST /auth/login`.

At most `MAX_FAILURES` failed attempts per `WINDOW_SECONDS`, counted separately per client IP
and per email: beyond, the login answers 429 with `Retry-After`, even with the right password.
A successful login resets both counters.

Single process, reset on restart (enough for the demo). Behind a reverse proxy, run uvicorn
with `--proxy-headers` (and a trusted `--forwarded-allow-ips`) so the IP is the client's.
"""

import threading
import time
from collections import deque

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60
MAX_TRACKED_KEYS = 10_000  # memory bound under a distributed attack

_lock = threading.Lock()
_failures: dict[str, deque[float]] = {}


def _keys(ip: str, email: str) -> list[str]:
    return [f"ip:{ip}", f"email:{email.strip().lower()}"]


def _prune(key: str, now: float) -> deque[float]:
    attempts = _failures.get(key, deque())
    while attempts and attempts[0] <= now - WINDOW_SECONDS:
        attempts.popleft()
    if not attempts:
        _failures.pop(key, None)
    return attempts


def retry_after(ip: str, email: str, *, now: float | None = None) -> int | None:
    """Seconds to wait if blocked (by IP or by email), else None."""
    now = time.monotonic() if now is None else now
    waits = []
    with _lock:
        for key in _keys(ip, email):
            attempts = _prune(key, now)
            if len(attempts) >= MAX_FAILURES:
                waits.append(attempts[0] + WINDOW_SECONDS - now)
    return max(1, int(max(waits)) + 1) if waits else None


def record_failure(ip: str, email: str, *, now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    with _lock:
        if len(_failures) >= MAX_TRACKED_KEYS:
            for key in list(_failures):
                _prune(key, now)
            if len(_failures) >= MAX_TRACKED_KEYS:
                _failures.pop(next(iter(_failures)))  # drop the oldest-inserted key
        for key in _keys(ip, email):
            _failures.setdefault(key, deque()).append(now)


def reset(ip: str, email: str) -> None:
    with _lock:
        for key in _keys(ip, email):
            _failures.pop(key, None)


def clear() -> None:
    """Tests only."""
    with _lock:
        _failures.clear()
