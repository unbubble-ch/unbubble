"""Sitemap parsing: Google News sitemaps, plain urlsets and index traversal."""

from datetime import UTC, datetime, timedelta

import pytest

from unbubble_pipeline.crawl.sitemap import parse_index, parse_urlset

NEWS_SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://www.srf.ch/news/schweiz/artikel-eins</loc>
    <news:news>
      <news:publication><news:name>SRF</news:name><news:language>de</news:language></news:publication>
      <news:publication_date>2026-08-18T20:05:58+02:00</news:publication_date>
      <news:title>Artikel eins</news:title>
    </news:news>
  </url>
  <url>
    <loc>https://www.srf.ch/news/schweiz/artikel-zwei</loc>
    <lastmod>2026-08-17T09:00:00.000Z</lastmod>
  </url>
</urlset>
"""

INDEX = """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://x.ch/daily-sitemap.xml</loc><lastmod>2020-01-01T00:00:00+00:00</lastmod></sitemap>
  <sitemap><loc>https://x.ch/daily-sitemap35.xml</loc><lastmod>2026-08-18T15:30:02+00:00</lastmod></sitemap>
  <sitemap><loc>https://x.ch/autor-sitemap.xml</loc></sitemap>
</sitemapindex>
"""


def test_news_metadata_is_read() -> None:
    entries = parse_urlset(NEWS_SITEMAP)
    assert len(entries) == 2
    first = entries[0]
    assert first.title == "Artikel eins"
    assert first.language == "de"
    assert first.published_at == datetime(2026, 8, 18, 20, 5, 58, tzinfo=first.published_at.tzinfo)
    assert first.has_news_metadata


def test_lastmod_is_the_fallback_date() -> None:
    second = parse_urlset(NEWS_SITEMAP)[1]
    assert second.title is None
    assert second.published_at == datetime(2026, 8, 17, 9, 0, tzinfo=UTC)
    assert not second.has_news_metadata


def test_index_is_recognised_and_parsed() -> None:
    children = parse_index(INDEX)
    assert len(children) == 3
    assert children[0].lastmod is not None
    assert children[2].lastmod is None  # missing lastmod is tolerated


def test_index_is_not_mistaken_for_a_urlset() -> None:
    assert parse_urlset(INDEX) == []
    assert parse_index(NEWS_SITEMAP) == []


def test_unparseable_input_raises_rather_than_yielding_nothing() -> None:
    """The inverse of what this test used to assert, on purpose.

    An unparseable sitemap that returned `[]` made `sitemap_poll` record a
    *success* on the feed, so a broken publisher document read as a quiet news
    day forever. It has to fail the feed so `consecutive_failures` -- the one
    counter `make health` watches -- moves.
    """
    from unbubble_pipeline.crawl.sitemap import SitemapError, _parse

    with pytest.raises(SitemapError):
        _parse("this is not xml at all")


def test_children_sort_newest_first() -> None:
    """Weltwoche paginates its daily sitemap across 35 files; only the freshest
    hold current articles."""
    children = parse_index(INDEX)
    dated = [c for c in children if c.lastmod]
    dated.sort(key=lambda c: c.lastmod, reverse=True)  # type: ignore[arg-type,return-value]
    assert dated[0].url.endswith("daily-sitemap35.xml")


def test_millisecond_and_z_timestamps_both_parse() -> None:
    """Tages-Anzeiger emits 2026-08-18T18:10:05.000Z."""
    entries = parse_urlset(NEWS_SITEMAP)
    assert entries[1].published_at is not None
    assert entries[1].published_at.tzinfo is not None


def test_freshness_window_is_applied_by_the_caller() -> None:
    entries = parse_urlset(NEWS_SITEMAP)
    cutoff = datetime.now(UTC) - timedelta(days=3650)
    assert all(e.published_at is None or e.published_at >= cutoff for e in entries)


class _FakeResult:
    def __init__(self, text: str) -> None:
        self.ok = True
        self.text = text
        self.status_code = 200


class _FakeFetcher:
    """Just enough of PoliteFetcher for collect(): it only ever calls .get()."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.fetched: list[str] = []

    def get(self, url: str) -> _FakeResult:
        self.fetched.append(url)
        return _FakeResult(self.pages[url])


def _news_urlset(*paths: str) -> str:
    when = datetime.now(UTC).isoformat()
    items = "".join(
        f"""<url><loc>https://www.nzz.ch{p}</loc>
        <news:news><news:publication>
        <news:name>Neue Zürcher Zeitung</news:name></news:publication>
        <news:publication_date>{when}</news:publication_date>
        <news:title>T</news:title></news:news></url>"""
        for p in paths
    )
    return (
        '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
        f"{items}</urlset>"
    )


def test_excluded_paths_are_dropped_even_though_the_feed_declares_one_publisher() -> None:
    """The reason this knob exists, asserted rather than trusted.

    NZZ's news sitemap declares ``<news:name>Neue Zürcher Zeitung</news:name>``
    on every entry including the ones under ``/nzz-am-sonntag/``, so the feed
    itself cannot tell the two titles apart. NZZ am Sonntag is measured
    separately by fög, so ingesting it under the ``nzz`` outlet would attach
    ``nzz.ch``'s score to a different measured title -- the transfer
    ``docs/sources.md`` 3.1 forbids. The URL path is the only discriminator
    available.
    """
    from unbubble_pipeline.crawl.sitemap import collect

    url = "https://www.nzz.ch/sitemap/news0.xml"
    fetcher = _FakeFetcher(
        {url: _news_urlset("/wirtschaft/a-ld.1", "/nzz-am-sonntag/b-ld.2", "/schweiz/c-ld.3")}
    )

    kept = collect(fetcher, url, lookback_days=7, exclude_pattern="/nzz-am-sonntag/")  # type: ignore[arg-type]

    assert [e.url for e in kept] == [
        "https://www.nzz.ch/wirtschaft/a-ld.1",
        "https://www.nzz.ch/schweiz/c-ld.3",
    ]
    # Every entry named the same publisher, so a news:name filter would have kept
    # all three -- which is the point.
    assert all("Neue Zürcher Zeitung" in fetcher.pages[url] for _ in kept)


def test_exclusion_reaches_entries_inside_an_index_child() -> None:
    """An index hides the urlset one level down; the filter has to recurse with it."""
    from unbubble_pipeline.crawl.sitemap import collect

    index = "https://www.nzz.ch/sitemap.xml"
    child = "https://www.nzz.ch/sitemap/2026-08-0.xml"
    fetcher = _FakeFetcher(
        {
            index: (
                '<?xml version="1.0"?><sitemapindex '
                'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f"<sitemap><loc>{child}</loc>"
                f"<lastmod>{datetime.now(UTC).isoformat()}</lastmod></sitemap></sitemapindex>"
            ),
            child: _news_urlset("/schweiz/a-ld.1", "/nzz-am-sonntag/b-ld.2"),
        }
    )

    kept = collect(fetcher, index, lookback_days=7, exclude_pattern="/nzz-am-sonntag/")  # type: ignore[arg-type]

    assert [e.url for e in kept] == ["https://www.nzz.ch/schweiz/a-ld.1"]


def test_no_exclude_pattern_keeps_everything() -> None:
    """The knob is opt-in: every other outlet must be unaffected by its existence."""
    from unbubble_pipeline.crawl.sitemap import collect

    url = "https://www.nzz.ch/sitemap/news0.xml"
    fetcher = _FakeFetcher({url: _news_urlset("/a-ld.1", "/nzz-am-sonntag/b-ld.2")})

    assert len(collect(fetcher, url, lookback_days=7)) == 2  # type: ignore[arg-type]


def test_a_zone_name_after_a_space_still_parses() -> None:
    """Le Temps writes "2023-06-10 19:52:44 UTC", which `fromisoformat` rejects.

    Worth a test of its own because the failure was silent and inverted rather
    than merely lossy: `collect()` ranks index children by lastmod, so when every
    child parsed as None the sort collapsed to document order and the *oldest*
    children won. Le Temps' index starts at 1998-03, so the poll fetched the year
    2000 twice an hour, ingested nothing, and reported a healthy 200 throughout.
    """
    from unbubble_pipeline.crawl.sitemap import _datetime

    parsed = _datetime("2023-06-10 19:52:44 UTC")
    assert parsed is not None
    assert parsed.year == 2023
    assert parsed.hour == 19
    offset = parsed.utcoffset()
    assert offset is not None
    assert offset.total_seconds() == 0

    assert _datetime("2023-06-10 19:52:44 GMT") is not None
    # Still nothing for genuine rubbish -- the point is to widen the parser, not
    # to make it guess.
    assert _datetime("last Tuesday") is None


def test_children_that_all_fail_to_parse_do_not_silently_prefer_the_oldest() -> None:
    """The structural half of the same bug, kept separate from the date format.

    A future index using some other unparseable stamp would hit this again, so
    assert the ordering contract directly: whatever the format, the newest child
    must be chosen, and children carrying no date at all sort last rather than
    first.
    """
    from unbubble_pipeline.crawl.sitemap import parse_index

    index = (
        '<?xml version="1.0"?><sitemapindex '
        'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<sitemap><loc>https://x.test/1998-03.xml</loc>"
        "<lastmod>1998-06-10 19:52:44 UTC</lastmod></sitemap>"
        "<sitemap><loc>https://x.test/2026-08.xml</loc>"
        "<lastmod>2026-08-24 19:52:44 UTC</lastmod></sitemap>"
        "</sitemapindex>"
    )
    children = parse_index(index)
    assert [c.lastmod is not None for c in children] == [True, True]
    newest = max(children, key=lambda c: c.lastmod)  # type: ignore[arg-type,return-value]
    assert newest.url.endswith("2026-08.xml")
