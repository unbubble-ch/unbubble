"""robots.txt compliance.

Lawful access is a hard requirement, not a nicety (docs/legal.md 2.1). Every
outbound request for article content passes through here first. Protego is used
rather than ``urllib.robotparser`` because it handles wildcards, ``$`` anchors
and ``Crawl-delay`` the way real-world robots.txt files expect.

Fail-closed: if robots.txt cannot be read, we do not fetch. A crawler that
treats an unreachable robots.txt as permission is the kind of thing that ends
up in a publisher's complaint email.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
import structlog
from protego import Protego


class RobotsUnreadableError(RuntimeError):
    """robots.txt was unreachable or 401/403/5xx, so nothing may be fetched *yet*."""


log = structlog.get_logger(__name__)

#: How long a fetched robots.txt is trusted before it is re-read.
DEFAULT_TTL_SECONDS = 3600.0


@dataclass(slots=True)
class RobotsRecord:
    parser: Protego | None
    fetched_at: float
    #: True when robots.txt was served and parsed. False means fail-closed.
    usable: bool
    status: int | None = None


@dataclass
class RobotsPolicy:
    """Per-host robots.txt cache and decision point."""

    user_agent: str
    client: httpx.Client
    ttl_seconds: float = DEFAULT_TTL_SECONDS
    default_crawl_delay: float = 2.0
    validate_url: Callable[[str], None] | None = None
    _cache: dict[str, RobotsRecord] = field(default_factory=dict, repr=False)

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _origin(url: str) -> str:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, "", "", ""))

    def _record(self, url: str) -> RobotsRecord:
        origin = self._origin(url)
        cached = self._cache.get(origin)
        now = time.monotonic()
        if cached is not None and (now - cached.fetched_at) < self.ttl_seconds:
            return cached

        record = self._fetch(origin, now)
        self._cache[origin] = record
        return record

    def _fetch(self, origin: str, now: float) -> RobotsRecord:
        url = f"{origin}/robots.txt"
        try:
            for redirects in range(6):
                if self.validate_url is not None:
                    self.validate_url(url)
                response = self.client.get(url)
                if response.status_code not in {301, 302, 303, 307, 308}:
                    break
                location = response.headers.get("location")
                if not location or redirects == 5:
                    return RobotsRecord(None, now, usable=False, status=response.status_code)
                url = urljoin(url, location)
        except Exception as exc:  # noqa: BLE001  # fail-closed: unusable robots means we do not fetch, and the feed failure is recorded
            log.warning("robots.unreachable", origin=origin, error=str(exc))
            return RobotsRecord(parser=None, fetched_at=now, usable=False)

        # 4xx is the conventional "no restrictions" signal; 5xx is not, and is
        # treated as a temporary refusal rather than as permission.
        if response.status_code in (401, 403):
            log.warning("robots.forbidden", origin=origin, status=response.status_code)
            return RobotsRecord(None, now, usable=False, status=response.status_code)
        if 400 <= response.status_code < 500:
            return RobotsRecord(Protego.parse(""), now, usable=True, status=response.status_code)
        if response.status_code >= 500:
            log.warning("robots.server_error", origin=origin, status=response.status_code)
            return RobotsRecord(None, now, usable=False, status=response.status_code)

        return RobotsRecord(
            parser=Protego.parse(response.text),
            fetched_at=now,
            usable=True,
            status=response.status_code,
        )

    # -- public API --------------------------------------------------------

    def can_fetch(self, url: str) -> bool:
        record = self._record(url)
        if not record.usable:
            # Unreadable is not forbidden. Both mean "do not fetch now"
            # (fail-closed, docs/legal.md 2.1), but a transient robots.txt failure
            # must not be recorded as a permanent publisher refusal.
            raise RobotsUnreadableError(f"robots.txt for {url} could not be read")
        if record.parser is None:
            return False
        return bool(record.parser.can_fetch(url, self.user_agent))

    def crawl_delay(self, url: str) -> float:
        """The delay the site asks for, or our own default if it asks for none.

        We never go faster than our default even when a site permits it.
        """
        record = self._record(url)
        if not record.usable or record.parser is None:
            return self.default_crawl_delay
        declared = record.parser.crawl_delay(self.user_agent)
        if declared is None:
            return self.default_crawl_delay
        return max(float(declared), self.default_crawl_delay)

    def sitemaps(self, url: str) -> list[str]:
        record = self._record(url)
        if not record.usable or record.parser is None:
            return []
        return list(record.parser.sitemaps)
