"""``python -m unbubble_pipeline.backfill_previews`` -- fetch missing previews.

Articles ingested before preview capture existed have no image URL, and
``fetch_fulltext`` only visits articles it has never fetched. Rather than make
that asset re-fetch everything on every run, this walks a bounded set once.

It fills the image's credit in the same pass, and for the same reason: the
credit can only be read from the page, the page is not kept, and an article
without one will not have its picture shown (``crawl.credit``). Articles that
already have an image but no credit are therefore targets too.

By default it walks the members of published stories, newest story first, so a
bounded run credits what a reader can actually see. ``--all`` walks every
article instead, newest article first, for the archive behind the front page.

Politeness is unchanged: robots.txt is checked per URL and the per-host rate
limiter applies, so this is the same traffic pattern as normal ingestion, just
triggered by hand.
"""

import sys
import uuid

import structlog
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus
from unbubble_core.models import Article, Story, StoryArticle
from unbubble_pipeline.crawl import DisallowedByRobotsError, polite_client
from unbubble_pipeline.crawl.credit import find as find_credit
from unbubble_pipeline.crawl.preview import find

log = structlog.get_logger(__name__)


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    story_members_only = "--all" not in sys.argv

    with session_scope() as session:
        stmt = (
            select(Article)
            .options(selectinload(Article.outlet))
            .where(
                or_(
                    Article.preview_image_url.is_(None),
                    Article.preview_image_credit.is_(None),
                ),
                Article.title != "",
            )
        )
        if story_members_only:
            # Members of *published* stories, newest story first. Not newest
            # article: the front page selects stories by section rule, so its
            # stories are routinely older than the newest articles ingested.
            # Ordering by article date credited hundreds of articles nobody was
            # looking at while 41 of 42 front-page tiles stayed blank -- found
            # in production, after the column that hides uncredited pictures
            # shipped.
            stmt = (
                stmt.join(StoryArticle, StoryArticle.article_id == Article.id)
                .join(Story, Story.id == StoryArticle.story_id)
                .where(Story.status == StoryStatus.PUBLISHED)
                .order_by(Story.last_activity_at.desc().nullslast())
            )
        else:
            stmt = stmt.order_by(Article.published_at.desc().nullslast())
        # An article in two stories arrives twice; fetching it twice would
        # spend the crawl budget on a page already read.
        seen: set[str] = set()
        targets: list[tuple[uuid.UUID, str]] = []
        for candidate in session.scalars(stmt.limit(limit * 2)):
            url = candidate.canonical_url or candidate.url
            if url in seen:
                continue
            seen.add(url)
            targets.append((candidate.id, url))
            if len(targets) == limit:
                break

    print(f"checking {len(targets)} articles for a publisher-nominated preview image")
    found = credited = blocked = missing = failed = 0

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
            credit = find_credit(result.text, image)
            with session_scope() as session:
                article = session.get(Article, article_id)
                if article is not None:
                    article.preview_image_url = image
                    if credit is not None and article.preview_image_credit is None:
                        article.preview_image_credit = credit.text
                        article.preview_image_credit_source = credit.source
            found += 1
            credited += credit is not None

    print(
        f"found {found} ({credited} credited), none nominated {missing}, "
        f"robots-blocked {blocked}, failed {failed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
