"""The one way unbubble makes an outbound request.

Combines identification, robots.txt and rate limiting so that no code path can
accidentally fetch impolitely. Assets take a ``PoliteFetcher``; nothing in the
pipeline creates a bare ``httpx.Client`` for article content.
"""

import ipaddress
import socket
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
import structlog

from unbubble_core.config import Settings, get_settings
from unbubble_pipeline.crawl.limiter import HostRateLimiter
from unbubble_pipeline.crawl.robots import RobotsPolicy

log = structlog.get_logger(__name__)


def _capped(response: httpx.Response, limit: int) -> str:
    """The response body, truncated to a size an article could plausibly be.

    Two things are unbounded without this. One fetch can take as much memory as
    a publisher chooses to send, and the HTML-scanning regexes downstream --
    the JSON-LD and meta-tag readers -- degrade quadratically on a tag that
    never closes, so a single pathological page could hold the crawler for
    minutes. Neither is hypothetical from arbitrary third-party HTML.

    Truncated rather than refused: the parts we read (the head, the JSON-LD
    block, the opening body) are at the front, so a cut page usually still
    yields its metadata, and dropping it outright would lose an article over
    a fault in its tail.
    """
    raw = response.content[:limit]
    if len(response.content) > limit:
        log.warning(
            "fetch.truncated",
            url=str(response.url),
            bytes=len(response.content),
            limit=limit,
        )
    return raw.decode(response.encoding or "utf-8", errors="replace")


class DisallowedByRobotsError(RuntimeError):
    """Raised when robots.txt forbids a URL. Never caught and retried."""


class UnsafeUrlError(RuntimeError):
    """Raised before a crawler request could reach a non-public network."""


@dataclass(slots=True)
class FetchResult:
    url: str
    status_code: int
    text: str
    #: The URL after redirects; used to spot a redirect to a login wall.
    final_url: str

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 300


class PoliteFetcher:
    """Identified, rate-limited, robots-respecting HTTP."""

    def __init__(
        self,
        client: httpx.Client,
        settings: Settings | None = None,
        *,
        resolver: Callable[[str], set[str]] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client
        self._resolver = resolver or _resolve
        self._resolved: dict[str, set[str]] = {}
        self.robots = RobotsPolicy(
            user_agent=self.settings.user_agent,
            client=client,
            default_crawl_delay=self.settings.crawl_delay_seconds,
            validate_url=self.validate_url,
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

    def validate_url(self, url: str) -> None:
        """Require HTTPS and a hostname whose every address is globally routable."""
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise UnsafeUrlError(f"crawler only permits HTTPS URLs: {url}")
        if parts.username is not None or parts.password is not None:
            raise UnsafeUrlError(f"crawler URL must not contain credentials: {url}")
        host = parts.hostname.rstrip(".").lower()
        addresses = self._resolved.get(host)
        if addresses is None:
            try:
                addresses = self._resolver(host)
            except OSError as exc:
                raise UnsafeUrlError(f"could not resolve crawler host {host}: {exc}") from exc
            if not addresses:
                raise UnsafeUrlError(f"crawler host has no addresses: {host}")
            self._resolved[host] = addresses
        unsafe = [address for address in addresses if not ipaddress.ip_address(address).is_global]
        if unsafe:
            raise UnsafeUrlError(f"crawler host {host} resolves to a non-public address")

    def allowed(self, url: str) -> bool:
        self.validate_url(url)
        return self._is_granted(url) or self.robots.can_fetch(url)

    def _get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None,
        check_robots: bool,
        override_delay: float | None,
    ) -> tuple[httpx.Response, str]:
        current = url
        for redirects in range(6):
            self.validate_url(current)
            if check_robots and not self.allowed(current):
                raise DisallowedByRobotsError(current)

            delay = override_delay
            if delay is None:
                delay = (
                    self.robots.crawl_delay(current)
                    if check_robots
                    else self.settings.crawl_delay_seconds
                )
            self.limiter.wait(current, delay)
            response = self.client.get(current, headers=headers or {})

            if response.status_code not in {301, 302, 303, 307, 308}:
                return response, current
            location = response.headers.get("location")
            if not location:
                return response, current
            if redirects == 5:
                raise httpx.TooManyRedirects("more than 5 redirects", request=response.request)
            current = urljoin(current, location)
        raise AssertionError("redirect loop escaped its bound")

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
        override_delay: float | None = None,
    ) -> FetchResult:
        response, final_url = self._get(
            url,
            headers=headers,
            check_robots=check_robots,
            override_delay=override_delay,
        )
        return FetchResult(
            url=url,
            status_code=response.status_code,
            text=_capped(response, self.settings.max_response_bytes),
            final_url=final_url,
        )

    def head_only(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
        """Conditional GET helper for feeds; returns the raw response.

        Feeds are the site's own invitation to poll, but they are still fetched
        under robots.txt and the crawl delay.
        """
        response, _ = self._get(
            url,
            headers=headers,
            check_robots=True,
            override_delay=None,
        )
        return response


def _resolve(host: str) -> set[str]:
    return {
        str(address[0])
        for _family, _type, _proto, _canonname, address in socket.getaddrinfo(
            host, 443, type=socket.SOCK_STREAM
        )
    }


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
        # PoliteFetcher follows redirects so every target is checked first.
        follow_redirects=False,
    ) as client:
        yield PoliteFetcher(client, resolved)
