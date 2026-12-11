"""Reception kiosk access: shared token, failure limiter, cap on simultaneous streams.

- The kiosk sends `X-Kiosk-Token: <KIOSK_TOKEN>` (header only, never in a URL), compared in
  constant time. An empty token, one containing `change-me` or shorter than 32 characters
  disables the kiosk: every request is refused (401), like the other secrets.
- Wrong tokens are counted per client IP (`token_failures`, same limiter as the candidate
  portal): beyond the limit, 429 + `Retry-After`. A valid token is never blocked.
- At most `MAX_STREAMS` kiosk event streams at once (503 beyond), on top of the global cap of
  the event bus.
"""

import secrets
import threading

from app.config import is_strong_secret, settings
from app.services.portal_limiter import IpWindowLimiter

MAX_STREAMS = 2

token_failures = IpWindowLimiter(20, 15 * 60)

_lock = threading.Lock()
_open_streams = 0


def enabled() -> bool:
    return is_strong_secret(settings.kiosk_token)


def check_token(token: str | None) -> bool:
    if not token or not enabled():
        return False
    # Bytes: `compare_digest` refuses non-ASCII str.
    return secrets.compare_digest(token.encode(), settings.kiosk_token.encode())


class StreamSlot:
    """One of the MAX_STREAMS kiosk streams. `release()` is idempotent."""

    def __init__(self) -> None:
        self._released = False

    def release(self) -> None:
        global _open_streams
        with _lock:
            if not self._released:
                self._released = True
                _open_streams -= 1


def acquire_stream() -> StreamSlot | None:
    """A slot, or None when MAX_STREAMS streams are already open."""
    global _open_streams
    with _lock:
        if _open_streams >= MAX_STREAMS:
            return None
        _open_streams += 1
    return StreamSlot()


def open_streams() -> int:
    with _lock:
        return _open_streams


def clear() -> None:
    """Tests only."""
    global _open_streams
    token_failures.clear()
    with _lock:
        _open_streams = 0
