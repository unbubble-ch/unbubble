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


def test_clean_text_decodes_what_the_feed_escaped() -> None:
    """Live WOZ and Le Courrier teasers, as they were stored before decoding."""
    assert clean_text("Vergleich über 16,68&nbsp;Milliarden") == "Vergleich über 16,68 Milliarden"
    assert clean_text("seine Version von&#8230; Der Beitrag") == "seine Version von… Der Beitrag"
    # Escaped markup is the publisher's text, not a tag to strip.
    assert clean_text("a &lt;b&gt; c") == "a <b> c"


def test_clean_text_decodes_a_summary_escaped_twice() -> None:
    """A feed that escapes an already escaped summary delivers «&amp;nbsp;»."""
    assert clean_text("50&amp;nbsp;km au sud") == "50 km au sud"
    assert clean_text("a &amp;lt;b&amp;gt; c") == "a <b> c"
    assert clean_text("<p>Procter &amp; Gamble, M&A</p>") == "Procter & Gamble, M&A"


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


def test_upsert_creates_a_new_article(fake_session) -> None:  # type: ignore[no-untyped-def]
    from unbubble_pipeline.ingest import upsert_article

    inserted_id = uuid4()
    session = fake_session(None, inserted_id)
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


def test_upsert_enriches_rather_than_duplicates(fake_session) -> None:  # type: ignore[no-untyped-def]
    """A sitemap entry can supply the date an RSS item lacked, and vice versa."""
    from unbubble_core.models import Article
    from unbubble_pipeline.ingest import upsert_article

    existing = Article(url="https://x.ch/a", title="", teaser=None, published_at=None)
    session = fake_session(existing)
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


def test_upsert_enriches_the_winner_of_a_concurrent_insert(fake_session) -> None:  # type: ignore[no-untyped-def]
    """A URL conflict is a normal discovery race, not a failed poll."""
    from unbubble_core.models import Article
    from unbubble_pipeline.ingest import upsert_article

    winner = Article(url="https://x.ch/a", title="", teaser=None, published_at=None)
    # Initial lookup misses, INSERT ... ON CONFLICT returns no id, final lookup
    # sees the row committed by the competing transaction.
    session = fake_session(None, None, winner)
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
    assert "paywall_model" in sql
    assert "'free'" in sql


# The shapes below are real rows from production, 2026-09-29: the same Le Temps
# article reached through `articles.rss` and through the monthly sitemap.
LE_TEMPS_RSS = "https://www.letemps.ch/articles/deux-marine-qui-cachent-mal-la-foret"
LE_TEMPS_SITEMAP = "https://www.letemps.ch/opinions/chroniques/deux-marine-qui-cachent-mal-la-foret"


def test_le_temps_rss_and_sitemap_addresses_share_one_key() -> None:
    from unbubble_pipeline.ingest import article_key

    assert article_key(LE_TEMPS_RSS) == LE_TEMPS_RSS
    assert article_key(LE_TEMPS_SITEMAP) == LE_TEMPS_RSS


def test_a_le_temps_article_moved_between_sections_keeps_its_key() -> None:
    """Le Temps re-files articles; the old section path 308s to the new one,
    and the sitemap listed both on 2026-09-09."""
    from unbubble_pipeline.ingest import article_key

    slug = "au-texas-les-elections-de-mi-mandat-se-jouent-entre-la-mosquee-et-le-barbecue"
    keys = {
        article_key(f"https://www.letemps.ch/monde/{slug}"),
        article_key(f"https://www.letemps.ch/monde/ameriques/{slug}"),
        article_key(f"https://www.letemps.ch/articles/{slug}"),
        article_key(f"https://letemps.ch/monde/ameriques/{slug}/?utm_source=rss"),
    }
    assert keys == {f"https://www.letemps.ch/articles/{slug}"}


def test_le_temps_pages_that_are_not_articles_keep_their_address() -> None:
    """A section front has no slug to key on; guessing one would merge it
    with whatever article happened to share the word."""
    from unbubble_pipeline.ingest import article_key

    for url in (
        "https://www.letemps.ch/suisse",
        "https://www.letemps.ch/monde/ameriques",
        "https://www.letemps.ch/",
        "https://www.letemps.ch/articles.rss",
        "https://www.letemps.ch/suisse/un-article?page=2",
    ):
        assert article_key(url) == url


def test_other_outlets_are_keyed_by_their_cleaned_address() -> None:
    """Measured 2026-09-29: sharing a last path segment is not identity
    elsewhere -- Republik had 367 same-segment pairs, none of them one article."""
    from unbubble_pipeline.ingest import article_key

    url = "https://www.blick.ch/schweiz/bern/x-id22258429.html?utm_source=rss"
    assert article_key(url) == "https://www.blick.ch/schweiz/bern/x-id22258429.html"


def test_the_sitemap_copy_of_an_rss_article_is_recognised(fake_session) -> None:  # type: ignore[no-untyped-def]
    from unbubble_core.models import Article
    from unbubble_pipeline.ingest import upsert_article

    existing = Article(url=LE_TEMPS_RSS, canonical_url=None, title="T", teaser=None)
    session = fake_session(existing)
    created = upsert_article(
        session,  # type: ignore[arg-type]
        outlet_id=uuid4(),
        feed_id=None,
        url=LE_TEMPS_SITEMAP,
        title="T",
        teaser=None,
        language=Language.FR,
        published_at=None,
    )

    assert created is False
    assert len(session.statements) == 1
    # The sitemap's section path is a real page, and a better reader link than
    # the permalink until a fetch records where that lands.
    assert existing.canonical_url == LE_TEMPS_SITEMAP


def test_an_rss_article_already_found_in_the_sitemap_is_not_inserted_again(fake_session) -> None:  # type: ignore[no-untyped-def]
    from unbubble_core.models import Article
    from unbubble_pipeline.ingest import upsert_article

    existing = Article(url=LE_TEMPS_RSS, canonical_url=LE_TEMPS_SITEMAP, title="T")
    session = fake_session(existing)
    created = upsert_article(
        session,  # type: ignore[arg-type]
        outlet_id=uuid4(),
        feed_id=None,
        url=LE_TEMPS_RSS,
        title="T",
        teaser="t",
        language=Language.FR,
        published_at=None,
    )

    assert created is False
    assert existing.canonical_url == LE_TEMPS_SITEMAP


def test_a_sitemap_article_is_stored_under_its_permalink(fake_session) -> None:  # type: ignore[no-untyped-def]
    from unbubble_pipeline.ingest import upsert_article

    session = fake_session(None, uuid4())
    upsert_article(
        session,  # type: ignore[arg-type]
        outlet_id=uuid4(),
        feed_id=None,
        url=LE_TEMPS_SITEMAP,
        title="T",
        teaser=None,
        language=Language.FR,
        published_at=None,
    )

    lookup = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
    # The cleaned address is looked up too, for a row stored before the key rule.
    assert LE_TEMPS_RSS in lookup and LE_TEMPS_SITEMAP in lookup
    params = session.statements[1].compile().params  # type: ignore[attr-defined]
    assert params["url"] == LE_TEMPS_RSS
    assert params["canonical_url"] == LE_TEMPS_SITEMAP
