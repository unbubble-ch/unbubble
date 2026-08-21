"""Feed parsing and article upsert."""

from datetime import UTC, datetime
from uuid import uuid4

from unbubble_core.enums import Language
from unbubble_pipeline.ingest import canonicalise, clean_text, parse_rss

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item>
    <title>Bundesrat beschliesst neue Regeln</title>
    <link>https://example.ch/a/1?utm_source=rss&amp;utm_medium=feed</link>
    <description>&lt;div&gt;&lt;img src="x"/&gt;Der Bundesrat hat
      entschieden.&lt;/div&gt;</description>
    <pubDate>Tue, 18 Aug 2026 17:14:52 GMT</pubDate>
  </item>
  <item>
    <title>Sans date</title>
    <link>https://example.ch/a/2</link>
    <pubDate>Thu, 01 Jan 1970 00:00:00 GMT</pubDate>
  </item>
  <item><title>No link</title></item>
</channel></rss>
"""


def test_tracking_parameters_are_stripped() -> None:
    assert canonicalise("https://x.ch/a?utm_source=rss&utm_medium=feed") == "https://x.ch/a"
    assert canonicalise("https://x.ch/a?id=7&fbclid=abc") == "https://x.ch/a?id=7"
    assert canonicalise("https://x.ch/a#section") == "https://x.ch/a"


def test_rts_source_is_stripped_because_robots_disallows_it() -> None:
    """Not cosmetic: RTS robots.txt disallows /*?*rts_source=, so fetching a
    feed link verbatim would breach it."""
    url = "https://www.rts.ch/info/monde/2026/article/x-29331720.html?rts_source=rss_t"
    assert canonicalise(url) == "https://www.rts.ch/info/monde/2026/article/x-29331720.html"
    assert "rts_source" not in canonicalise(url)


def test_clean_text_strips_markup_and_caps_length() -> None:
    assert clean_text("<p>Hallo   <b>Welt</b></p>") == "Hallo Welt"
    assert clean_text("a" * 500, 200) == "a" * 200
    assert clean_text("   ") is None
    assert clean_text(None) is None


def test_parse_rss_extracts_items_and_skips_linkless_entries() -> None:
    items = parse_rss(RSS)
    assert len(items) == 2  # the entry without a link is dropped
    first = items[0]
    assert first.title == "Bundesrat beschliesst neue Regeln"
    assert first.teaser == "Der Bundesrat hat entschieden."
    assert first.published_at == datetime(2026, 8, 18, 17, 14, 52, tzinfo=UTC)


def test_epoch_pubdate_becomes_none() -> None:
    """~1% of RSI items claim 1 Jan 1970; storing that parks them outside
    every rolling window forever."""
    assert parse_rss(RSS)[1].published_at is None


def test_teaser_is_capped_at_the_configured_limit() -> None:
    from unbubble_core.config import get_settings

    long_rss = RSS.replace("entschieden.", "x" * 900)
    teaser = parse_rss(long_rss)[0].teaser
    assert teaser is not None
    assert len(teaser) == get_settings().teaser_max_chars


class _FakeSession:
    """Minimal stand-in: upsert_article only ever uses scalar() and add()."""

    def __init__(self, existing: object = None) -> None:
        self.existing = existing
        self.added: list[object] = []

    def scalar(self, _stmt: object) -> object:
        return self.existing

    def add(self, obj: object) -> None:
        self.added.append(obj)


def test_upsert_creates_a_new_article() -> None:
    from unbubble_pipeline.ingest import upsert_article

    session = _FakeSession()
    created = upsert_article(
        session,  # type: ignore[arg-type]
        outlet_id=uuid4(),
        feed_id=uuid4(),
        url="https://x.ch/a?utm_source=rss",
        title="T",
        teaser="t",
        language=Language.DE,
        published_at=None,
    )
    assert created is True
    assert session.added[0].url == "https://x.ch/a"  # type: ignore[attr-defined]


def test_upsert_enriches_rather_than_duplicates() -> None:
    """A sitemap entry can supply the date an RSS item lacked, and vice versa."""
    from unbubble_core.models import Article
    from unbubble_pipeline.ingest import upsert_article

    existing = Article(url="https://x.ch/a", title="", teaser=None, published_at=None)
    session = _FakeSession(existing)
    when = datetime(2026, 8, 18, tzinfo=UTC)
    created = upsert_article(
        session,  # type: ignore[arg-type]
        outlet_id=uuid4(),
        feed_id=None,
        url="https://x.ch/a",
        title="Real headline",
        teaser="Real teaser",
        language=Language.DE,
        published_at=when,
    )
    assert created is False
    assert not session.added
    assert existing.title == "Real headline"
    assert existing.teaser == "Real teaser"
    assert existing.published_at == when
