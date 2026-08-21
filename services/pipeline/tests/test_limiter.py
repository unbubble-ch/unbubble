"""Per-host rate limiting."""

import time

from unbubble_pipeline.crawl.limiter import HostRateLimiter


def test_first_request_to_a_host_does_not_wait() -> None:
    assert HostRateLimiter(default_delay=5.0).wait("https://a.ch/x") == 0.0


def test_second_request_to_the_same_host_waits() -> None:
    limiter = HostRateLimiter(default_delay=0.2)
    limiter.wait("https://a.ch/1")
    started = time.monotonic()
    limiter.wait("https://a.ch/2")
    assert time.monotonic() - started >= 0.15


def test_different_hosts_do_not_block_each_other() -> None:
    """13 feeds across 10 hosts must not serialise into one slow queue."""
    limiter = HostRateLimiter(default_delay=5.0)
    limiter.wait("https://a.ch/1")
    assert limiter.wait("https://b.ch/1") == 0.0


def test_a_site_specific_delay_overrides_the_default() -> None:
    """Weltwoche asks for Crawl-delay: 10 and we honour it."""
    limiter = HostRateLimiter(default_delay=0.0)
    limiter.wait("https://weltwoche.ch/a", delay=0.2)
    started = time.monotonic()
    limiter.wait("https://weltwoche.ch/b", delay=0.2)
    assert time.monotonic() - started >= 0.15
