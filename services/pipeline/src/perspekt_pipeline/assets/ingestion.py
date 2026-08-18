"""Phase 1: getting articles in, politely and lawfully."""

from datetime import UTC, datetime, timedelta
from typing import Any

import feedparser
from dagster import AssetExecutionContext, MetadataValue, Output, asset
from sqlalchemy import select

from perspekt_core.config import get_settings
from perspekt_core.enums import FulltextStatus
from perspekt_core.models import Article, Feed
from perspekt_pipeline.resources import HttpResource, PostgresResource

GROUP = "ingestion"


@asset(group_name=GROUP, compute_kind="rss")
def rss_poll(
    context: AssetExecutionContext, db: PostgresResource, http: HttpResource
) -> Output[int]:
    """Poll every active feed and record new article URLs plus their teasers.

    Conditional requests (ETag / Last-Modified) mean a quiet feed costs one 304.
    A feed that fails is isolated: its error is recorded on the row and the
    remaining feeds still run, so one broken source never stops ingestion.
    """
    settings = get_settings()
    discovered = 0
    failures: list[str] = []

    with db.session() as session, http.client() as client:
        feeds = list(session.scalars(select(Feed).where(Feed.active.is_(True))))
        context.log.info("polling %d active feeds", len(feeds))

        for feed in feeds:
            headers: dict[str, str] = {}
            if feed.etag:
                headers["If-None-Match"] = feed.etag
            if feed.last_modified:
                headers["If-Modified-Since"] = feed.last_modified

            feed.last_polled_at = datetime.now(UTC)
            try:
                response = client.get(feed.url, headers=headers)
            except Exception as exc:
                feed.consecutive_failures += 1
                feed.last_error = f"{type(exc).__name__}: {exc}"
                failures.append(feed.url)
                context.log.warning("feed failed: %s (%s)", feed.url, exc)
                continue

            if response.status_code == 304:
                feed.last_success_at = datetime.now(UTC)
                feed.consecutive_failures = 0
                continue
            if response.status_code >= 400:
                feed.consecutive_failures += 1
                feed.last_error = f"HTTP {response.status_code}"
                failures.append(feed.url)
                continue

            feed.etag = response.headers.get("ETag")
            feed.last_modified = response.headers.get("Last-Modified")
            feed.last_success_at = datetime.now(UTC)
            feed.consecutive_failures = 0
            feed.last_error = None

            for entry in feedparser.parse(response.text).entries:
                url = str(entry.get("link") or "").strip()
                if not url:
                    continue
                if session.scalar(select(Article.id).where(Article.url == url)) is not None:
                    continue
                session.add(
                    Article(
                        outlet_id=feed.outlet_id,
                        feed_id=feed.id,
                        url=url,
                        title=str(entry.get("title") or "").strip(),
                        # Capped here, at the boundary: a teaser is a pointer to
                        # the article, never a substitute for it (CLAUDE.md 2.2).
                        teaser=_teaser(entry, settings.teaser_max_chars),
                        language=feed.outlet.language,
                        published_at=_published_at(entry),
                        fulltext_status=FulltextStatus.PENDING,
                    )
                )
                discovered += 1

    return Output(
        discovered,
        metadata={
            "new_articles": discovered,
            "failed_feeds": MetadataValue.json(failures),
        },
    )


def _teaser(entry: Any, max_chars: int) -> str | None:
    raw = str(entry.get("summary") or entry.get("description") or "").strip()
    if not raw:
        return None
    import re

    text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars] if text else None


def _published_at(entry: Any) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed is None:
        return None
    from calendar import timegm

    return datetime.fromtimestamp(timegm(parsed), tz=UTC)


@asset(group_name=GROUP, compute_kind="trafilatura", deps=[rss_poll])
def fetch_fulltext(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """Fetch and extract full text for free articles into the analysis store.

    Phase 1. Must, before anything else:
      * check robots.txt for the URL and skip if disallowed,
      * honour the per-feed crawl delay,
      * detect paywalls and mark those articles ``teaser_only`` -- never
        circumvent a paywall or registration wall,
      * write ``ArticleContent`` with ``purge_after = published_at + retention``.
    """
    settings = get_settings()
    with db.session() as session:
        pending = session.scalars(
            select(Article).where(Article.fulltext_status == FulltextStatus.PENDING).limit(200)
        ).all()
    context.log.info(
        "fetch_fulltext not implemented yet (Phase 1): %d articles pending, "
        "retention window %d days",
        len(pending),
        settings.fulltext_retention_days,
    )
    return Output(0, metadata={"pending": len(pending), "phase": "1 - not implemented"})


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

    This is the job that makes "we process but do not republish" true over
    time rather than only on day one.
    """
    now = datetime.now(UTC)
    with db.session() as session:
        from perspekt_core.models import ArticleContent

        expired = session.scalars(
            select(ArticleContent).where(ArticleContent.purge_after <= now)
        ).all()
        for content in expired:
            content.article.fulltext_status = FulltextStatus.PURGED
            session.delete(content)
        purged = len(expired)

    context.log.info("purged full text for %d articles", purged)
    return Output(
        purged,
        metadata={
            "purged": purged,
            "retention_days": get_settings().fulltext_retention_days,
            "next_expiry_window": MetadataValue.text(str(now + timedelta(days=1))),
        },
    )
