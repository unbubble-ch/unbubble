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


class TestResponseCap:
    """A fetch reads a bounded amount, whatever the other end sends.

    Two things are unbounded without it, and neither is hypothetical from
    arbitrary third-party HTML: the memory one fetch can take, and the input to
    the HTML-scanning regexes downstream, which degrade quadratically on a tag
    that never closes.
    """

    @staticmethod
    def _response(body: bytes):
        import httpx

        return httpx.Response(
            200, content=body, request=httpx.Request("GET", "https://example.ch/a")
        )

    def test_a_body_under_the_cap_is_untouched(self) -> None:
        from unbubble_pipeline.crawl.fetcher import _capped

        assert _capped(self._response(b"<html>short</html>"), 1024) == "<html>short</html>"

    def test_a_long_body_is_cut_rather_than_refused(self) -> None:
        """The head, the JSON-LD block and the opening body are at the front, so
        a truncated page usually still yields its metadata; refusing it would
        lose an article over a fault in its tail."""
        from unbubble_pipeline.crawl.fetcher import _capped

        body = b"<html><head><title>Real</title></head>" + b"x" * 5000
        out = _capped(self._response(body), 64)
        assert len(out) <= 64
        assert out.startswith("<html><head><title>Real")

    def test_a_cut_through_a_multibyte_character_does_not_raise(self) -> None:
        """UTF-8 is variable width, so any byte cap can land mid-character."""
        from unbubble_pipeline.crawl.fetcher import _capped

        assert _capped(self._response("äöü".encode()), 3) is not None
