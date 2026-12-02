"""In-memory limiter of the public portal: window, memory bound, IPv6 grouping."""

import pytest

from app.services.portal_limiter import IpWindowLimiter, client_key


def test_sliding_window_and_retry_after() -> None:
    limiter = IpWindowLimiter(2, 60)
    assert limiter.hit("192.0.2.1", now=0) is None
    assert limiter.hit("192.0.2.1", now=10) is None
    assert limiter.hit("192.0.2.1", now=20) == 41
    assert limiter.hit("192.0.2.2", now=20) is None  # counted per IP
    assert limiter.hit("192.0.2.1", now=60) is None  # the first event left the window
    assert limiter.hit("192.0.2.1", now=61) == 10


def test_memory_is_bounded() -> None:
    limiter = IpWindowLimiter(3, 60, max_keys=10)
    for n in range(500):
        limiter.hit(f"host-{n}", now=0)
    assert limiter.tracked_keys() == 10
    for _ in range(100):
        limiter.record("host-499", now=1)
    assert len(limiter._hits["host-499"]) == 3


def test_least_recently_active_key_is_forgotten_first() -> None:
    limiter = IpWindowLimiter(5, 60, max_keys=2)
    limiter.hit("a", now=0)
    limiter.hit("b", now=1)
    limiter.hit("a", now=2)
    limiter.hit("c", now=3)
    assert list(limiter._hits) == ["a", "c"]


@pytest.mark.parametrize(
    ("ip", "key"),
    [
        ("192.0.2.7", "192.0.2.7"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::/64"),
        ("::ffff:192.0.2.7", "192.0.2.7"),
        ("testclient", "testclient"),
    ],
)
def test_client_key(ip: str, key: str) -> None:
    assert client_key(ip) == key
