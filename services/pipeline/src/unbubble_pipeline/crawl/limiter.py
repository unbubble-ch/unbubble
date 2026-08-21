"""Per-host rate limiting.

One shared limiter across an asset run, so two feeds pointing at the same host
cannot each independently decide they are being polite.
"""

import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import structlog

log = structlog.get_logger(__name__)


@dataclass
class HostRateLimiter:
    """Blocks until at least ``delay`` seconds have passed for a host."""

    default_delay: float = 2.0
    _last_request: dict[str, float] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def _host(url: str) -> str:
        return urlsplit(url).netloc.lower()

    def wait(self, url: str, delay: float | None = None) -> float:
        """Sleep as long as politeness requires. Returns the seconds waited."""
        host = self._host(url)
        required = self.default_delay if delay is None else delay

        with self._lock:
            now = time.monotonic()
            previous = self._last_request.get(host)
            sleep_for = 0.0 if previous is None else max(0.0, required - (now - previous))
            # Reserve the slot before releasing the lock so concurrent callers
            # queue behind each other instead of all computing the same gap.
            self._last_request[host] = now + sleep_for

        if sleep_for > 0:
            time.sleep(sleep_for)
        return sleep_for
