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
from typing import Any, cast

import structlog
from dagster import AssetExecutionContext, MetadataValue, Output, RetryPolicy, asset
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Delete
from sqlalchemy.sql.elements import ColumnElement

from unbubble_core.config import get_settings
from unbubble_core.enums import FeedKind, FulltextStatus, Language, PaywallModel
from unbubble_core.models import (
    Article,
    ArticleContent,
    DirectedScore,
    Feed,
    Outlet,
    PairScore,
    StoryArticle,
    StoryCommentary,
)
from unbubble_pipeline.assets._common import fail_if_nothing_worked
from unbubble_pipeline.crawl import (
    DisallowedByRobotsError,
    PoliteFetcher,
    collect,
    detect,
    extract,
    polite_client,
    public_preview,
)
from unbubble_pipeline.crawl.credit import find as find_credit
from unbubble_pipeline.crawl.preview import find as find_preview
from unbubble_pipeline.crawl.robots import RobotsUnreadableError
from unbubble_pipeline.ingest import (
    parse_rss,
    record_feed_failure,
    record_feed_success,
    upsert_article,
)
from unbubble_pipeline.resources import PostgresResource

log = structlog.get_logger(__name__)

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

            try:
                response = fetcher.head_only(feed.url, headers)
            except DisallowedByRobotsError:
                record_feed_failure(feed, "robots.txt disallows this URL")
                failures.append(feed.url)
                context.log.warning("robots.txt disallows %s", feed.url)
                continue
            except Exception as exc:  # noqa: BLE001  # per-feed: recorded on the row, counted below, all-fail raises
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

    fail_if_nothing_worked(
        asset="rss_poll", done=len(feeds) - len(failures), failed=len(failures), min_failed=1
    )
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
    discovered = titleless = 0
    failures: list[str] = []

    with db.session() as session, polite_client() as fetcher:
        feeds = _active_feeds(session, FeedKind.SITEMAP)
        context.log.info("polling %d active sitemaps", len(feeds))

        for feed in feeds:
            options: dict[str, Any] = feed.config or {}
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
                    exclude_pattern=options.get("exclude_pattern"),
                )
            except DisallowedByRobotsError:
                record_feed_failure(feed, "robots.txt disallows this URL")
                failures.append(feed.url)
                continue
            except Exception as exc:  # noqa: BLE001  # per-feed: recorded on the row, counted below, all-fail raises
                record_feed_failure(feed, f"{type(exc).__name__}: {exc}")
                failures.append(feed.url)
                context.log.warning("sitemap failed: %s (%s)", feed.url, exc)
                continue

            record_feed_success(feed)
            titleless += sum(1 for entry in entries if not entry.title)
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

    fail_if_nothing_worked(
        asset="sitemap_poll", done=len(feeds) - len(failures), failed=len(failures), min_failed=1
    )
    return Output(
        discovered,
        metadata={
            "titleless_discovered": titleless,
            "new_articles": discovered,
            "failed_feeds": MetadataValue.json(failures),
        },
    )


def fetchable(max_attempts: int) -> ColumnElement[bool]:
    """Which articles the fetcher should try: never tried, or worth trying again.

    A `teaser_only` result used to be terminal, because the selection asked
    only for `PENDING`. One thin extraction or one interrupted fetch therefore
    marked an article teaser-only for good -- and, with the paywall length
    heuristic as it was, showed the reader "Bezahlartikel" on a free article
    for ever.

    Only free outlets are retried. A wall does not open on the second attempt,
    so re-fetching a metered or hard outlet would be load spent on a verdict
    that is already right. The attempt cap stops a page that genuinely is thin
    -- Blick's video pages yield 180-390 characters -- from being re-fetched
    for the rest of its retention window.
    """
    return or_(
        Article.fulltext_status == FulltextStatus.PENDING,
        and_(
            Article.fulltext_status == FulltextStatus.TEASER_ONLY,
            Article.fulltext_attempts < max_attempts,
            Article.outlet.has(Outlet.paywall_model == PaywallModel.FREE),
        ),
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
    discarded -- unbubble never stores what it was not freely given.
    """
    settings = get_settings()
    fetched = teaser_only = blocked = failed = robots_unreadable = 0
    batch_size = settings.fetch_batch_size

    with db.session() as session, polite_client() as fetcher:
        pending = session.scalars(
            select(Article)
            .where(fetchable(settings.fulltext_max_attempts))
            .order_by(
                # Never let a retry backlog starve articles never tried at all.
                (Article.fulltext_status == FulltextStatus.PENDING).desc(),
                (
                    select(StoryArticle.article_id)
                    .where(StoryArticle.article_id == Article.id)
                    .exists()
                    | select(StoryCommentary.article_id)
                    .where(StoryCommentary.article_id == Article.id)
                    .exists()
                ).desc(),
                Article.published_at.desc().nullslast(),
            )
            .limit(batch_size)
        ).all()
        context.log.info("fetching full text for %d articles", len(pending))

        for index, article in enumerate(pending, start=1):
            if index % 50 == 0:
                # A Dagster event every fifty fetches: this step runs for up to
                # 24 minutes at polite crawl delays, and the health check reads
                # a half-hour of event silence as a dead worker.
                context.log.info("fetched %d/%d", index, len(pending))
            try:
                outcome = _fetch_one(
                    session,
                    fetcher,
                    article,
                    settings.fulltext_retention_days,
                    settings.teaser_max_chars,
                )
            except RobotsUnreadableError:
                # Left PENDING and retried next run; counted apart from real refusals.
                robots_unreadable += 1
                continue
            if outcome == FulltextStatus.FETCHED:
                fetched += 1
            elif outcome == FulltextStatus.TEASER_ONLY:
                teaser_only += 1
            elif outcome is None:
                blocked += 1
            else:
                failed += 1

    fail_if_nothing_worked(
        asset="fetch_fulltext", done=len(pending) - failed, failed=failed, min_failed=1
    )
    return Output(
        fetched,
        metadata={
            "fetched": fetched,
            "teaser_only": teaser_only,
            "robots_blocked": blocked,
            "robots_unreadable": robots_unreadable,
            "failed": failed,
            "retention_days": settings.fulltext_retention_days,
        },
    )


def _fetch_one(
    session: Session,
    fetcher: PoliteFetcher,
    article: Article,
    retention_days: int,
    teaser_max_chars: int,
) -> FulltextStatus | None:
    """Fetch one article. Returns its new status, or None if robots blocked it."""
    try:
        result = fetcher.get(article.url)
    except DisallowedByRobotsError:
        # Not a failure to retry: it is a decision to respect.
        article.fulltext_status = FulltextStatus.TEASER_ONLY
        article.fetched_at = datetime.now(UTC)
        article.fulltext_attempts += 1
        return None
    except RobotsUnreadableError:
        raise
    except Exception as exc:  # noqa: BLE001  # per-article: stays PENDING for the next run; logged, counted by the asset, all-fail raises
        log.warning(
            "fulltext.fetch_failed",
            url=article.url,
            error=type(exc).__name__,
            detail=str(exc)[:160],
        )
        return FulltextStatus.PENDING

    article.fetched_at = datetime.now(UTC)
    article.fulltext_attempts += 1
    # RSI feeds link to short /s/<id> URLs that redirect to a slug URL. Record
    # where we actually landed so the story page can link readers to the real
    # article address rather than to a redirector.
    if result.final_url and result.final_url != article.url:
        article.canonical_url = result.final_url
    if not result.ok:
        article.fulltext_status = FulltextStatus.TEASER_ONLY
        return FulltextStatus.TEASER_ONLY

    extraction = extract(result.text, article.url)

    # RSS entries usually carry a teaser; sitemap entries do not. The fetched
    # page commonly exposes an abstract or opening paragraph even when the rest
    # is gated. Keep only the same bounded preview the display store permits,
    # before the paywall branch deliberately discards the retrieved body.
    if article.teaser is None:
        article.teaser = public_preview(extraction, teaser_max_chars)

    # Recorded whatever the paywall verdict: the publisher nominated this image
    # for previews, and a teaser-only article still deserves one.
    if article.preview_image_url is None:
        article.preview_image_url = find_preview(result.text, result.final_url or article.url)

    # The credit has to be read here or not at all: the page is not kept, so
    # nothing downstream can go back and look. An article whose credit stays
    # NULL is one whose picture will not be shown -- see crawl.credit.
    if article.preview_image_url is not None and article.preview_image_credit is None:
        credit = find_credit(result.text, article.preview_image_url)
        if credit is not None:
            article.preview_image_credit = credit.text
            article.preview_image_credit_source = credit.source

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


def _deleted(session: Session, statement: Delete) -> int:
    """Rows a bulk DELETE removed. Typed as a plain Result upstream, hence the cast."""
    return cast("CursorResult[Any]", session.execute(statement)).rowcount


@asset(group_name="retention", compute_kind="python")
def retention_purge(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Delete analysis-store rows past their retention date. Runs nightly.

    This is the job that makes "we process but do not republish" true over time
    rather than only on day one.
    """
    now = datetime.now(UTC)
    retention_days = get_settings().fulltext_retention_days
    with db.session() as session:
        expired = session.scalars(
            select(ArticleContent).where(ArticleContent.purge_after <= now)
        ).all()
        for content in expired:
            content.article.fulltext_status = FulltextStatus.PURGED
            session.delete(content)
        purged = len(expired)
        remaining = session.scalar(select(func.count()).select_from(ArticleContent))

        # The reranker caches are derived data with a short useful life: a pair
        # is only ever asked about again while its articles sit inside the
        # clustering, tracking or commentary windows, all of them under two
        # weeks. Measured 2026-09-15, `pair_score` had grown to 117 MB in eight
        # days with nothing ever removing a row. The full-text retention is the
        # longest window anything in the pipeline looks back over, so a score
        # older than that cannot be read again.
        stale = now - timedelta(days=retention_days)
        pairs_purged = _deleted(session, delete(PairScore).where(PairScore.created_at < stale))
        directed_purged = _deleted(
            session, delete(DirectedScore).where(DirectedScore.created_at < stale)
        )

    context.log.info(
        "purged full text for %d articles and %d cached reranker scores",
        purged,
        pairs_purged + directed_purged,
    )
    return Output(
        purged,
        metadata={
            "purged": purged,
            "still_stored": remaining or 0,
            "retention_days": retention_days,
            "pair_scores_purged": pairs_purged,
            "directed_scores_purged": directed_purged,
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
            log.warning("sitemap.unknown_language", declared=declared, fallback=fallback.value)
    return fallback
