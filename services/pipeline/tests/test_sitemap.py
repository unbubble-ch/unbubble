"""Sitemap parsing: Google News sitemaps, plain urlsets and index traversal."""

from datetime import UTC, datetime, timedelta

from perspekt_pipeline.crawl.sitemap import parse_index, parse_urlset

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


def test_unparseable_input_yields_nothing_rather_than_raising() -> None:
    assert parse_urlset("<<<broken") == []
    assert parse_index("") == []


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
