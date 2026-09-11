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
    """Minimal stand-in that returns one response per scalar statement."""

    def __init__(self, *responses: object) -> None:
        self.responses = list(responses)
        self.statements: list[object] = []

    def scalar(self, stmt: object) -> object:
        self.statements.append(stmt)
        return self.responses.pop(0) if self.responses else None


def test_upsert_creates_a_new_article() -> None:
    from unbubble_pipeline.ingest import upsert_article

    inserted_id = uuid4()
    session = _FakeSession(None, inserted_id)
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
    params = session.statements[1].compile().params  # type: ignore[attr-defined]
    assert params["url"] == "https://x.ch/a"
    assert "ON CONFLICT" in str(session.statements[1])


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
    assert len(session.statements) == 1
    assert existing.title == "Real headline"
    assert existing.teaser == "Real teaser"
    assert existing.published_at == when


def test_upsert_enriches_the_winner_of_a_concurrent_insert() -> None:
    """A URL conflict is a normal discovery race, not a failed poll."""
    from unbubble_core.models import Article
    from unbubble_pipeline.ingest import upsert_article

    winner = Article(url="https://x.ch/a", title="", teaser=None, published_at=None)
    # Initial lookup misses, INSERT ... ON CONFLICT returns no id, final lookup
    # sees the row committed by the competing transaction.
    session = _FakeSession(None, None, winner)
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
    assert len(session.statements) == 3
    assert winner.title == "Real headline"
    assert winner.teaser == "Real teaser"
    assert winner.published_at == when


def test_fetchable_takes_untried_articles_and_retryable_teasers() -> None:
    """`teaser_only` used to be terminal, so one bad fetch was permanent."""
    from unbubble_pipeline.assets.ingestion import fetchable

    sql = str(fetchable(3).compile(compile_kwargs={"literal_binds": True}))
    assert "'pending'" in sql
    assert "'teaser_only'" in sql
    assert "fulltext_attempts < 3" in sql


def test_fetchable_only_retries_outlets_we_call_free() -> None:
    """A wall does not open on the second attempt, so retrying a metered or
    hard outlet would be load spent on a verdict that is already right."""
    from unbubble_pipeline.assets.ingestion import fetchable

    sql = str(fetchable(3).compile(compile_kwargs={"literal_binds": True}))
    assert "paywall_model" in sql and "'free'" in sql
