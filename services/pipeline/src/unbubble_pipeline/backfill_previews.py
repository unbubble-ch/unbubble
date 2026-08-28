"""``python -m unbubble_pipeline.backfill_previews`` -- fetch missing previews.

Articles ingested before preview capture existed have no image URL, and
``fetch_fulltext`` only visits articles it has never fetched. Rather than make
that asset re-fetch everything on every run, this walks a bounded set once.

Politeness is unchanged: robots.txt is checked per URL and the per-host rate
limiter applies, so this is the same traffic pattern as normal ingestion, just
triggered by hand.
"""

import sys

import structlog
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_core.db import session_scope
from unbubble_core.models import Article, StoryArticle
from unbubble_pipeline.crawl import DisallowedByRobotsError, polite_client
from unbubble_pipeline.crawl.preview import find

log = structlog.get_logger(__name__)


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    story_members_only = "--all" not in sys.argv

    with session_scope() as session:
        stmt = (
            select(Article)
            .options(selectinload(Article.outlet))
            .where(Article.preview_image_url.is_(None), Article.title != "")
        )
        if story_members_only:
            # Only articles a reader can actually reach, so the crawl stays
            # proportional to what is displayed.
            stmt = stmt.join(StoryArticle, StoryArticle.article_id == Article.id)
        targets = [
            (article.id, article.canonical_url or article.url)
            for article in session.scalars(stmt.limit(limit))
        ]

    print(f"checking {len(targets)} articles for a publisher-nominated preview image")
    found = blocked = missing = failed = 0

    with polite_client() as fetcher:
        for article_id, url in targets:
            try:
                result = fetcher.get(url)
            except DisallowedByRobotsError:
                blocked += 1
                continue
            except Exception as exc:  # noqa: BLE001  # operator script; failures are counted and printed
                log.warning("preview.fetch_failed", url=url, error=str(exc)[:120])
                failed += 1
                continue
            if not result.ok:
                failed += 1
                continue

            image = find(result.text, result.final_url or url)
            if image is None:
                missing += 1
                continue
            with session_scope() as session:
                article = session.get(Article, article_id)
                if article is not None:
                    article.preview_image_url = image
            found += 1

    print(f"found {found}, none nominated {missing}, robots-blocked {blocked}, failed {failed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
