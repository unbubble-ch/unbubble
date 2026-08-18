"""Phase 1: getting articles in, politely and lawfully.

Two discovery paths feed one store:

* ``rss_poll``     -- feeds the outlet publishes for polling.
* ``sitemap_poll`` -- Google News sitemaps and plain sitemaps. Planned as a
  fallback for the weeklies, this is in practice the *better* path for several
  outlets and the *only* path for others (docs/decisions/0005).

Then ``fetch_fulltext`` fills the analysis store for free articles only, and
``retention_purge`` empties it again on schedule.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from dagster import AssetExecutionContext, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from perspekt_core.config import get_settings
from perspekt_core.enums import FeedKind, FulltextStatus, Language, PaywallModel
from perspekt_core.models import Article, ArticleContent, Feed
from perspekt_pipeline.crawl import (
    DisallowedByRobotsError,
    PoliteFetcher,
    collect,
    detect,
    extract,
    polite_client,
)
from perspekt_pipeline.ingest import (
    parse_rss,
    record_feed_failure,
    record_feed_success,
    upsert_article,
)
from perspekt_pipeline.resources import PostgresResource

GROUP = "ingestion"
RETRY = RetryPolicy(max_retries=2, delay=30)

#: Below this, an extraction is a caption or a video stub, not an article.
#: Blick's video and gallery pages land here: not paywalled, just too thin to
#: be worth analysing. Keeping them out means the analysis store holds only
#: text that actually earns its retention window.
MIN_STORABLE_CHARS = 600


@asset(group_name=GROUP, compute_kind="rss", retry_policy=RETRY)
def rss_poll(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Poll every active RSS feed and record new article URLs plus teasers.

    Conditional requests (ETag / Last-Modified) mean a quiet feed costs one 304.
    A feed that fails is isolated: the error lands on its row and the remaining
    feeds still run, so one broken source never stops ingestion.
    """
    discovered = 0
    failures: list[str] = []

    with db.session() as session, polite_client() as fetcher:
        feeds = _active_feeds(session, FeedKind.RSS)
        context.log.info("polling %d active RSS feeds", len(feeds))

        for feed in feeds:
            headers: dict[str, str] = {}
            if feed.etag:
                headers["If-None-Match"] = feed.etag
            if feed.last_modified:
                headers["If-Modified-Since"] = feed.last_modified

            feed.last_polled_at = datetime.now(UTC)
            try:
                response = fetcher.head_only(feed.url, headers)
            except DisallowedByRobotsError:
                record_feed_failure(feed, "robots.txt disallows this URL")
                failures.append(feed.url)
                context.log.warning("robots.txt disallows %s", feed.url)
                continue
            except Exception as exc:
                record_feed_failure(feed, f"{type(exc).__name__}: {exc}")
                failures.append(feed.url)
                context.log.warning("feed failed: %s (%s)", feed.url, exc)
                continue

            if response.status_code == 304:
                record_feed_success(feed)
                continue
            if response.status_code >= 400:
                record_feed_failure(feed, f"HTTP {response.status_code}")
                failures.append(feed.url)
                continue

            feed.etag = response.headers.get("ETag")
            feed.last_modified = response.headers.get("Last-Modified")
            record_feed_success(feed)

            for item in parse_rss(response.text):
                if upsert_article(
                    session,
                    outlet_id=feed.outlet_id,
                    feed_id=feed.id,
                    url=item.url,
                    title=item.title,
                    teaser=item.teaser,
                    language=feed.outlet.language,
                    published_at=item.published_at,
                ):
                    discovered += 1

    return Output(
        discovered,
        metadata={
            "new_articles": discovered,
            "failed_feeds": MetadataValue.json(failures),
        },
    )


@asset(group_name=GROUP, compute_kind="sitemap", retry_policy=RETRY)
def sitemap_poll(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Discover articles from sitemaps.

    Google News sitemaps carry title, publication date and language directly,
    which makes them a better source than RSS where both exist.
    """
    discovered = 0
    failures: list[str] = []

    with db.session() as session, polite_client() as fetcher:
        feeds = _active_feeds(session, FeedKind.SITEMAP)
        context.log.info("polling %d active sitemaps", len(feeds))

        for feed in feeds:
            options: dict[str, Any] = feed.config or {}
            feed.last_polled_at = datetime.now(UTC)
            # A sitemap the outlet's own robots.txt names is permitted even if
            # it lives on a CDN host that serves no robots.txt of its own.
            fetcher.grant_declared_sitemaps(feed.outlet.url)
            try:
                entries = collect(
                    fetcher,
                    feed.url,
                    lookback_days=int(options.get("lookback_days", 3)),
                    child_pattern=options.get("child_pattern"),
                    max_children=int(options.get("max_children", 3)),
                )
            except DisallowedByRobotsError:
                record_feed_failure(feed, "robots.txt disallows this URL")
                failures.append(feed.url)
                continue
            except Exception as exc:
                record_feed_failure(feed, f"{type(exc).__name__}: {exc}")
                failures.append(feed.url)
                context.log.warning("sitemap failed: %s (%s)", feed.url, exc)
                continue

            record_feed_success(feed)
            for entry in entries:
                # A sitemap without news metadata gives no title; the title is
                # filled in later by fetch_fulltext rather than guessed here.
                if upsert_article(
                    session,
                    outlet_id=feed.outlet_id,
                    feed_id=feed.id,
                    url=entry.url,
                    title=entry.title or "",
                    teaser=None,
                    language=_language_of(entry.language, feed.outlet.language),
                    published_at=entry.published_at,
                ):
                    discovered += 1

    return Output(
        discovered,
        metadata={
            "new_articles": discovered,
            "failed_feeds": MetadataValue.json(failures),
        },
    )


@asset(
    group_name=GROUP,
    compute_kind="trafilatura",
    deps=[rss_poll, sitemap_poll],
    retry_policy=RETRY,
)
def fetch_fulltext(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Fetch article pages and fill the analysis store, free articles only.

    Every request is checked against robots.txt and rate limited. A page that
    turns out to be behind a wall is recorded as ``teaser_only`` and its text is
    discarded -- perspekt never stores what it was not freely given.
    """
    settings = get_settings()
    fetched = teaser_only = blocked = failed = 0
    batch_size = 150

    with db.session() as session, polite_client() as fetcher:
        pending = session.scalars(
            select(Article)
            .where(Article.fulltext_status == FulltextStatus.PENDING)
            .order_by(Article.published_at.desc().nullslast())
            .limit(batch_size)
        ).all()
        context.log.info("fetching full text for %d articles", len(pending))

        for article in pending:
            outcome = _fetch_one(session, fetcher, article, settings.fulltext_retention_days)
            if outcome == FulltextStatus.FETCHED:
                fetched += 1
            elif outcome == FulltextStatus.TEASER_ONLY:
                teaser_only += 1
            elif outcome is None:
                blocked += 1
            else:
                failed += 1

    return Output(
        fetched,
        metadata={
            "fetched": fetched,
            "teaser_only": teaser_only,
            "robots_blocked": blocked,
            "failed": failed,
            "retention_days": settings.fulltext_retention_days,
        },
    )


def _fetch_one(
    session: Session,
    fetcher: PoliteFetcher,
    article: Article,
    retention_days: int,
) -> FulltextStatus | None:
    """Fetch one article. Returns its new status, or None if robots blocked it."""
    try:
        result = fetcher.get(article.url)
    except DisallowedByRobotsError:
        # Not a failure to retry: it is a decision to respect.
        article.fulltext_status = FulltextStatus.TEASER_ONLY
        article.fetched_at = datetime.now(UTC)
        return None
    except Exception:
        return FulltextStatus.PENDING

    article.fetched_at = datetime.now(UTC)
    # RSI feeds link to short /s/<id> URLs that redirect to a slug URL. Record
    # where we actually landed so the story page can link readers to the real
    # article address rather than to a redirector.
    if result.final_url and result.final_url != article.url:
        article.canonical_url = result.final_url
    if not result.ok:
        article.fulltext_status = FulltextStatus.TEASER_ONLY
        return FulltextStatus.TEASER_ONLY

    extraction = extract(result.text, article.url)

    # Backfill metadata the discovery step could not supply.
    if not article.title and extraction.title:
        article.title = extraction.title
    if article.published_at is None and extraction.published_at is not None:
        article.published_at = extraction.published_at

    verdict = detect(
        result.text,
        extraction.text,
        outlet_paywall_model=(article.outlet.paywall_model or PaywallModel.FREE).value,
    )
    # `paywalled` records what the publisher does, not what we managed to get.
    # A thin free page is not a paywalled page and must not be labelled as one.
    article.paywalled = verdict.paywalled

    if verdict.paywalled or not extraction.ok:
        article.fulltext_status = FulltextStatus.TEASER_ONLY
        return FulltextStatus.TEASER_ONLY

    assert extraction.text is not None
    if len(extraction.text) < MIN_STORABLE_CHARS:
        article.fulltext_status = FulltextStatus.TEASER_ONLY
        return FulltextStatus.TEASER_ONLY

    published = article.published_at or datetime.now(UTC)
    content = session.get(ArticleContent, article.id)
    if content is None:
        content = ArticleContent(article_id=article.id)
        session.add(content)
    content.fulltext = extraction.text
    content.fetched_at = datetime.now(UTC)
    # The purge date is set at write time, so no row can ever exist without one.
    content.purge_after = published + timedelta(days=retention_days)

    article.fulltext_status = FulltextStatus.FETCHED
    return FulltextStatus.FETCHED


@asset(group_name=GROUP, compute_kind="python", deps=[fetch_fulltext])
def syndication_detect(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Collapse syndicated copies into one ``syndication_group_id``.

    Phase 2. Tamedia's shared Mantel means the same text appears under many
    mastheads; counting it once is what makes "7 Artikel, 3 Redaktionen"
    honest, and surfacing it is itself a media-literacy feature.
    """
    del db
    context.log.info("syndication_detect not implemented yet (Phase 2)")
    return Output(0, metadata={"phase": "2 - not implemented"})


@asset(group_name="retention", compute_kind="python")
def retention_purge(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Delete analysis-store rows past their retention date. Runs nightly.

    This is the job that makes "we process but do not republish" true over time
    rather than only on day one.
    """
    now = datetime.now(UTC)
    with db.session() as session:
        expired = session.scalars(
            select(ArticleContent).where(ArticleContent.purge_after <= now)
        ).all()
        for content in expired:
            content.article.fulltext_status = FulltextStatus.PURGED
            session.delete(content)
        purged = len(expired)
        remaining = session.scalar(select(func.count()).select_from(ArticleContent))

    context.log.info("purged full text for %d articles", purged)
    return Output(
        purged,
        metadata={
            "purged": purged,
            "still_stored": remaining or 0,
            "retention_days": get_settings().fulltext_retention_days,
        },
    )


def _active_feeds(session: Session, kind: FeedKind) -> Sequence[Feed]:
    return session.scalars(
        select(Feed).where(Feed.active.is_(True), Feed.kind == kind).order_by(Feed.url)
    ).all()


def _language_of(declared: str | None, fallback: Language) -> Language:
    if declared:
        try:
            return Language(declared.strip().lower()[:2])
        except ValueError:
            pass
    return fallback
