"""``python -m unbubble_api.capacity`` -- can the front page fill its sections?

Runs the real selection and placement over every story the pipeline has produced,
candidates included, which separates two questions that need different fixes:

    the algorithm cannot fill these sections
    human review has not caught up yet

Written as a tool rather than a throwaway because it has answered that question
at every threshold change so far, and answering it from the real scorers is the
only way to avoid reasoning about the front page from a guess.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.mappers import story_summary
from unbubble_api.queries import published_headlines, release_loads
from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import Language, StoryStatus
from unbubble_core.frontpage import (
    SECTIONS,
    balance_shortfall,
    distribute,
    fits,
    relevance,
)
from unbubble_core.frontpage import (
    select as select_pool,
)
from unbubble_core.models import Article, Newsroom, Outlet, Story, StoryArticle


def _working_view(story: Story) -> Story:
    """Give the capacity audit a release-shaped view of an unpublished candidate."""
    if story.published_release is not None:
        return story
    sources = [
        SimpleNamespace(
            article=membership.article,
            is_commentary=False,
            topic_similarity=None,
            event_score=None,
        )
        for membership in story.story_articles
    ]
    return SimpleNamespace(  # type: ignore[return-value]
        id=story.id,
        slug=story.slug,
        status=story.status,
        first_published_at=story.first_published_at,
        last_activity_at=story.last_activity_at,
        published_release=SimpleNamespace(
            sources=sources,
            language_coverage=list(story.language_coverage),
            topic_tags=list(story.topic_tags),
        ),
    )


def report(statuses: list[StoryStatus], label: str) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    cap = settings.frontpage_section_cap

    with session_scope() as db:
        stories = list(
            db.scalars(
                select(Story)
                .where(Story.status.in_(statuses))
                .options(
                    *release_loads(),
                    selectinload(Story.story_articles)
                    .selectinload(StoryArticle.article)
                    .selectinload(Article.outlet)
                    .selectinload(Outlet.newsroom)
                    .selectinload(Newsroom.owner),
                    selectinload(Story.story_articles)
                    .selectinload(StoryArticle.article)
                    .selectinload(Article.outlet)
                    .selectinload(Outlet.ratings),
                )
            ).unique()
        )
        if not stories:
            print(f"\n{label}: no stories")
            return

        heads = published_headlines(db, [s.id for s in stories], Language.DE)
        tracked = tracked_newsrooms(db)
        summaries = [
            story_summary(
                _working_view(story),
                heads.get(story.id),
                Language.DE,
                settings,
                tracked,
            )
            for story in stories
        ]

    pool = select_pool(summaries, limit=len(SECTIONS) * cap + 1, now=now, settings=settings)
    ranked = sorted(pool, key=lambda s: -relevance(s, now=now, settings=settings))
    matrix = {s.id: fits(s, now=now, settings=settings) for s in ranked[1:]}
    placed = distribute(matrix, order=lambda i: 0.0)

    print(f"\n=== {label}: {len(stories)} stories, {len(pool)} reach the page ===")
    print(f"    available per class: {balance_shortfall(summaries)}")
    empty = []
    for name in SECTIONS:
        n = len(placed.get(name, []))
        if n == 0:
            flag = "  <-- EMPTY"
        elif n >= cap:
            flag = "  (capped)"
        else:
            flag = ""
        print(f"    {name:22s} {n:3d} {'#' * min(n, cap)}{flag}")
        if n == 0:
            empty.append(name)
    print(f"    empty: {len(empty)}/{len(SECTIONS)} {empty}")


def main() -> int:
    report([StoryStatus.PUBLISHED], "published only (what a reader sees today)")
    report(
        [StoryStatus.PUBLISHED, StoryStatus.CANDIDATE],
        "published + candidates (what the pipeline has produced)",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
