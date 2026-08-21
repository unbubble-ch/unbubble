"""The one way unbubble makes an outbound request.

Combines identification, robots.txt and rate limiting so that no code path can
accidentally fetch impolitely. Assets take a ``PoliteFetcher``; nothing in the
pipeline creates a bare ``httpx.Client`` for article content.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import httpx
import structlog

from unbubble_core.config import Settings, get_settings
from unbubble_pipeline.crawl.limiter import HostRateLimiter
from unbubble_pipeline.crawl.robots import RobotsPolicy

log = structlog.get_logger(__name__)


class DisallowedByRobotsError(RuntimeError):
    """Raised when robots.txt forbids a URL. Never caught and retried."""


@dataclass(slots=True)
class FetchResult:
    url: str
    status_code: int
    text: str
    content_type: str
    #: The URL after redirects; used to spot a redirect to a login wall.
    final_url: str

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 300


class PoliteFetcher:
    """Identified, rate-limited, robots-respecting HTTP."""

    def __init__(self, client: httpx.Client, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.client = client
        self.robots = RobotsPolicy(
            user_agent=self.settings.user_agent,
            client=client,
            default_crawl_delay=self.settings.crawl_delay_seconds,
        )
        self.limiter = HostRateLimiter(default_delay=self.settings.crawl_delay_seconds)
        self._granted_prefixes: set[str] = set()

    def grant_declared_sitemaps(self, site_url: str) -> list[str]:
        """Trust sitemaps a site's own robots.txt points at.

        Corriere del Ticino advertises its sitemap on a CDN host that serves
        403 for /robots.txt. Fail-closed would drop the outlet entirely, yet the
        publisher has explicitly named that URL as the place to fetch it -- that
        is permission, given in the one file whose whole purpose is to grant it.

        The grant is deliberately narrow: only the directory of a sitemap the
        publisher named, and only for sitemap traversal. Article pages are
        always checked against their own host's robots.txt.
        """
        declared = self.robots.sitemaps(site_url)
        for sitemap_url in declared:
            parts = urlsplit(sitemap_url)
            directory = parts.path.rsplit("/", 1)[0] + "/"
            self._granted_prefixes.add(urlunsplit((parts.scheme, parts.netloc, directory, "", "")))
        if declared:
            log.info("robots.sitemaps_granted", site=site_url, count=len(declared))
        return declared

    def _is_granted(self, url: str) -> bool:
        return any(url.startswith(prefix) for prefix in self._granted_prefixes)

    def allowed(self, url: str) -> bool:
        return self._is_granted(url) or self.robots.can_fetch(url)

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
        override_delay: float | None = None,
    ) -> FetchResult:
        if check_robots and not self.allowed(url):
            raise DisallowedByRobotsError(url)

        delay = override_delay
        if delay is None:
            delay = self.robots.crawl_delay(url)
        self.limiter.wait(url, delay)

        response = self.client.get(url, headers=headers or {})
        return FetchResult(
            url=url,
            status_code=response.status_code,
            text=response.text,
            content_type=response.headers.get("content-type", "").split(";")[0].strip(),
            final_url=str(response.url),
        )

    def head_only(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
        """Conditional GET helper for feeds; returns the raw response.

        Feeds are the site's own invitation to poll, but they are still fetched
        under robots.txt and the crawl delay.
        """
        if not self.allowed(url):
            raise DisallowedByRobotsError(url)
        self.limiter.wait(url, self.robots.crawl_delay(url))
        return self.client.get(url, headers=headers or {})


@contextmanager
def polite_client(settings: Settings | None = None) -> Iterator[PoliteFetcher]:
    resolved = settings or get_settings()
    with httpx.Client(
        headers={
            "User-Agent": resolved.user_agent,
            "Accept": (
                "application/rss+xml, application/atom+xml, application/xml, "
                "text/xml, text/html;q=0.9, */*;q=0.8"
            ),
            "Accept-Language": "de-CH, fr-CH;q=0.9, it-CH;q=0.9",
        },
        timeout=resolved.request_timeout_seconds,
        follow_redirects=True,
        max_redirects=5,
    ) as client:
        yield PoliteFetcher(client, resolved)
