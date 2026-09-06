"""robots.txt compliance.

These are the tests that matter most in this repo: every rule here corresponds
to something a publisher could reasonably complain about.
"""

import httpx
import pytest

from unbubble_core.config import Settings
from unbubble_pipeline.crawl.fetcher import DisallowedByRobotsError, PoliteFetcher, UnsafeUrlError
from unbubble_pipeline.crawl.robots import RobotsPolicy, RobotsUnreadableError

UA = "UnbubbleBot/0.1 (+https://unbubble.ch/bot)"

ROBOTS = """
User-agent: *
Allow: /
Disallow: /api/
Disallow: /*?f=podcast-xml
Disallow: /*?*rts_source=
Disallow: /*1000
Crawl-delay: 7

Sitemap: https://cdn.example.net/site/sitemaps/sitemap.xml
"""


def make_policy(routes: dict[str, httpx.Response], **kwargs: object) -> RobotsPolicy:
    def handler(request: httpx.Request) -> httpx.Response:
        return routes.get(str(request.url), httpx.Response(404))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return RobotsPolicy(user_agent=UA, client=client, **kwargs)  # type: ignore[arg-type]


ORIGIN = "https://news.example.ch"


@pytest.fixture
def policy() -> RobotsPolicy:
    return make_policy({f"{ORIGIN}/robots.txt": httpx.Response(200, text=ROBOTS)})


def test_allowed_path_is_allowed(policy: RobotsPolicy) -> None:
    assert policy.can_fetch(f"{ORIGIN}/info/article-1")


def test_disallowed_prefix_is_refused(policy: RobotsPolicy) -> None:
    assert not policy.can_fetch(f"{ORIGIN}/api/v2/articles")


def test_format_specific_query_rule_does_not_block_other_formats(policy: RobotsPolicy) -> None:
    """RSI disallows ?f=podcast-xml but publishes ?f=rss; conflating the two
    would have cost the project its only free Italian source."""
    assert not policy.can_fetch(f"{ORIGIN}/info/?f=podcast-xml")
    assert policy.can_fetch(f"{ORIGIN}/info/?f=rss")


def test_tracking_parameter_rule_is_enforced(policy: RobotsPolicy) -> None:
    """RTS feed links carry ?rts_source=rss_t, which their robots.txt forbids."""
    assert not policy.can_fetch(f"{ORIGIN}/info/a.html?rts_source=rss_t")
    assert policy.can_fetch(f"{ORIGIN}/info/a.html")


def test_substring_rule_catches_article_ids(policy: RobotsPolicy) -> None:
    """`Disallow: /*1000` blocks any URL *containing* 1000, including ids."""
    assert not policy.can_fetch(f"{ORIGIN}/info/story--3441000.html")
    assert policy.can_fetch(f"{ORIGIN}/info/story--3441999.html")


def test_declared_crawl_delay_is_honoured(policy: RobotsPolicy) -> None:
    assert policy.crawl_delay(f"{ORIGIN}/info/x") == 7.0


def test_we_never_go_faster_than_our_own_floor() -> None:
    policy = make_policy(
        {f"{ORIGIN}/robots.txt": httpx.Response(200, text="User-agent: *\nCrawl-delay: 0.1")},
        default_crawl_delay=2.0,
    )
    assert policy.crawl_delay(f"{ORIGIN}/x") == 2.0


def test_missing_robots_means_no_restrictions() -> None:
    """A 404 is the conventional 'nothing to see here' and is not fail-closed."""
    policy = make_policy({f"{ORIGIN}/robots.txt": httpx.Response(404)})
    assert policy.can_fetch(f"{ORIGIN}/anything")


@pytest.mark.parametrize("status", [401, 403, 500, 503])
def test_unreadable_robots_fails_closed(status: int) -> None:
    """If we cannot read the rules we do not fetch. A crawler that treats an
    unreadable robots.txt as permission is how you end up in a complaint."""
    policy = make_policy({f"{ORIGIN}/robots.txt": httpx.Response(status)})
    # Unreadable robots.txt now raises rather than answering "no": both refuse
    # the fetch (fail-closed), but a transient failure must not be recorded as a
    # permanent publisher refusal downstream.
    with pytest.raises(RobotsUnreadableError):
        policy.can_fetch(f"{ORIGIN}/anything")


def test_network_failure_fails_closed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    policy = RobotsPolicy(user_agent=UA, client=client)
    with pytest.raises(RobotsUnreadableError):
        policy.can_fetch(f"{ORIGIN}/anything")


def test_robots_is_fetched_once_per_host() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, text=ROBOTS)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    policy = RobotsPolicy(user_agent=UA, client=client)
    for i in range(5):
        policy.can_fetch(f"{ORIGIN}/info/{i}")
    assert len(calls) == 1


def test_sitemaps_are_read_from_robots(policy: RobotsPolicy) -> None:
    assert policy.sitemaps(ORIGIN) == ["https://cdn.example.net/site/sitemaps/sitemap.xml"]


# -- the CDN grant ---------------------------------------------------------


def _fetcher_with_cdn() -> PoliteFetcher:
    routes = {
        f"{ORIGIN}/robots.txt": httpx.Response(200, text=ROBOTS),
        # The CDN refuses to serve robots.txt at all, exactly like Corriere
        # del Ticino's sitemap host.
        "https://cdn.example.net/robots.txt": httpx.Response(403),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return routes.get(str(request.url), httpx.Response(200, text="<urlset/>"))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return PoliteFetcher(
        client,
        Settings(crawl_delay_seconds=0.0, user_agent=UA),
        resolver=lambda _host: {"93.184.216.34"},
    )


def test_cdn_sitemap_is_refused_without_a_grant() -> None:
    fetcher = _fetcher_with_cdn()
    with pytest.raises(RobotsUnreadableError):
        fetcher.allowed("https://cdn.example.net/site/sitemaps/sitemap.xml")


def test_publisher_declared_sitemap_is_honoured() -> None:
    """The outlet's own robots.txt names this URL as its sitemap. That is
    permission, given in the file whose entire purpose is to grant it."""
    fetcher = _fetcher_with_cdn()
    fetcher.grant_declared_sitemaps(ORIGIN)
    assert fetcher.allowed("https://cdn.example.net/site/sitemaps/sitemap.xml")
    assert fetcher.allowed("https://cdn.example.net/site/sitemaps/2026/sitemap-2026-08.xml")


def test_the_grant_does_not_open_the_rest_of_the_host() -> None:
    fetcher = _fetcher_with_cdn()
    fetcher.grant_declared_sitemaps(ORIGIN)
    with pytest.raises(RobotsUnreadableError):
        fetcher.allowed("https://cdn.example.net/private/dump.xml")
    # Outside the granted directory on a host with no readable robots.txt:
    # refused by raising, exactly like any other unreadable host.
    with pytest.raises(RobotsUnreadableError):
        fetcher.allowed("https://cdn.example.net/site/other/x.xml")


def test_get_raises_rather_than_fetching_a_disallowed_url() -> None:
    fetcher = _fetcher_with_cdn()
    with pytest.raises(DisallowedByRobotsError):
        fetcher.get(f"{ORIGIN}/api/v2/secret")


@pytest.mark.parametrize(
    "url",
    [
        "http://news.example.ch/story",
        "https://127.0.0.1/story",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/story",
        "file:///etc/passwd",
    ],
)
def test_unsafe_urls_are_rejected_before_any_request(url: str) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200)

    fetcher = PoliteFetcher(
        httpx.Client(transport=httpx.MockTransport(handler)),
        Settings(crawl_delay_seconds=0.0, user_agent=UA),
        resolver=lambda host: {host},
    )
    with pytest.raises(UnsafeUrlError):
        fetcher.get(url, check_robots=False)
    assert calls == []


def test_hostname_resolving_to_private_address_is_rejected() -> None:
    fetcher = PoliteFetcher(
        httpx.Client(transport=httpx.MockTransport(lambda _request: httpx.Response(200))),
        Settings(crawl_delay_seconds=0.0, user_agent=UA),
        resolver=lambda _host: {"10.0.0.7"},
    )
    with pytest.raises(UnsafeUrlError, match="non-public"):
        fetcher.get("https://publisher.example/story", check_robots=False)


def test_redirect_target_is_validated_before_following() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://169.254.169.254/metadata"})

    fetcher = PoliteFetcher(
        httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False),
        Settings(crawl_delay_seconds=0.0, user_agent=UA),
        resolver=lambda host: {"93.184.216.34"} if host == "news.example.ch" else {host},
    )
    with pytest.raises(UnsafeUrlError):
        fetcher.get("https://news.example.ch/story", check_robots=False)
    assert calls == ["https://news.example.ch/story"]
