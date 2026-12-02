"""In-memory rate limits of the public candidate portal, per client IP (429 + `Retry-After`).

Same design as `login_limiter`: single process, reset on restart. Behind a reverse proxy, run
uvicorn with `--proxy-headers` and a trusted `--forwarded-allow-ips`, otherwise every visitor
shares the proxy's IP (and its limits). `X-Forwarded-For` is never read here.

Memory bound: each limiter keeps at most `limit` timestamps for at most `MAX_TRACKED_KEYS` IPs;
beyond, the least recently active IP is forgotten. Limiters are independent, so flooding the
cheap read routes cannot flush the counters of the sensitive ones.
"""

import ipaddress
import threading
import time
from collections import OrderedDict, deque

MAX_TRACKED_KEYS = 10_000
IPV6_PREFIX = 64  # one subscriber usually owns a whole /64


def client_key(ip: str) -> str:
    """IPv4 address, or /64 network for IPv6 (rotating inside a /64 must not evade limits)."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        network = ipaddress.ip_network((int(address), IPV6_PREFIX), strict=False)
        return str(network)
    return str(address)


class IpWindowLimiter:
    """At most `limit` events per IP in a sliding window of `window` seconds (thread-safe)."""

    def __init__(self, limit: int, window: float, max_keys: int = MAX_TRACKED_KEYS) -> None:
        self.limit = limit
        self.window = window
        self.max_keys = max_keys
        self._lock = threading.Lock()
        # Ordered by last recorded event: expired keys are always at the front.
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _wait(self, key: str, now: float) -> int | None:
        hits = self._hits.get(key)
        if hits is None:
            return None
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if not hits:
            del self._hits[key]
            return None
        if len(hits) < self.limit:
            return None
        return max(1, int(hits[0] + self.window - now) + 1)

    def _record(self, key: str, now: float) -> None:
        if key not in self._hits and len(self._hits) >= self.max_keys:
            self._hits.popitem(last=False)
        self._hits.setdefault(key, deque(maxlen=self.limit)).append(now)
        self._hits.move_to_end(key)

    def retry_after(self, ip: str, *, now: float | None = None) -> int | None:
        """Seconds to wait if blocked, else None. Records nothing."""
        now = time.monotonic() if now is None else now
        with self._lock:
            return self._wait(client_key(ip), now)

    def record(self, ip: str, *, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._record(client_key(ip), now)

    def hit(self, ip: str, *, now: float | None = None) -> int | None:
        """Atomically check and record. Refused events are not recorded."""
        now = time.monotonic() if now is None else now
        key = client_key(ip)
        with self._lock:
            wait = self._wait(key, now)
            if wait is None:
                self._record(key, now)
            return wait

    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._hits)

    def clear(self) -> None:
        """Tests only."""
        with self._lock:
            self._hits.clear()


TOO_MANY_REQUESTS = "Too many requests: retry later"

# Every POST /portal/applications, counted before the body is read (`app.request_limits`).
attempts = IpWindowLimiter(30, 3600)
applications = IpWindowLimiter(5, 3600)  # well-formed submissions only
reads = IpWindowLimiter(60, 60)
bookings = IpWindowLimiter(10, 3600)
token_failures = IpWindowLimiter(30, 15 * 60)  # never blocks a valid token


def clear() -> None:
    """Tests only."""
    for limiter in (attempts, applications, reads, bookings, token_failures):
        limiter.clear()
