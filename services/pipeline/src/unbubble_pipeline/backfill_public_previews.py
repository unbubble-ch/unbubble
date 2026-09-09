"""Fetch bounded public previews for existing articles that have none."""

import argparse

import structlog
from sqlalchemy import select

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.models import Article, Story, StoryArticle
from unbubble_pipeline.crawl import (
    DisallowedByRobotsError,
    extract,
    polite_client,
    public_preview,
)

log = structlog.get_logger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--story", help="Restrict the crawl to one story slug")
    args = parser.parse_args()
    settings = get_settings()

    with session_scope() as session:
        stmt = (
            select(Article)
            .join(StoryArticle, StoryArticle.article_id == Article.id)
            .where(Article.teaser.is_(None), Article.title != "")
        )
        if args.story:
            stmt = stmt.join(Story, Story.id == StoryArticle.story_id).where(
                Story.slug == args.story
            )
        targets = [
            (article.id, article.canonical_url or article.url)
            for article in session.scalars(stmt.limit(args.limit)).unique()
        ]

    print(f"checking {len(targets)} articles for a public preview")
    found = blocked = missing = failed = 0
    with polite_client() as fetcher:
        for article_id, url in targets:
            try:
                result = fetcher.get(url)
            except DisallowedByRobotsError:
                blocked += 1
                continue
            except Exception as exc:  # noqa: BLE001 -- bounded operator script
                log.warning("public_preview.fetch_failed", url=url, error=str(exc)[:120])
                failed += 1
                continue
            if not result.ok:
                failed += 1
                continue
            preview = public_preview(
                extract(result.text, result.final_url or url), settings.teaser_max_chars
            )
            if preview is None:
                missing += 1
                continue
            with session_scope() as session:
                article = session.get(Article, article_id)
                if article is not None and article.teaser is None:
                    article.teaser = preview
            found += 1

    print(f"found {found}, none exposed {missing}, robots-blocked {blocked}, failed {failed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
