"""Story addresses for the sitemap, one Swiss month at a time.

Beside `/v1/stories` rather than built from it because a sitemap prints a slug
and a date per story, and a card costs a release, its sources and a headline
lookup to build. On the corpus of 2026-12-14 (3,292 published stories),
paging the feed for the first 2,000 of them took 40 requests and 14 s; one
month here is one query over two columns, about 30 ms for the largest month
(1,473 stories, 143 KB). Which month a story belongs to is
`unbubble_api.archive`, the same rule the archive pages file it by.
"""

from __future__ import annotations

from fastapi import APIRouter

from unbubble_api.archive import dated_stories, lastmod, month_bounds
from unbubble_api.deps import DbSession
from unbubble_api.routers.archive import Month, Year
from unbubble_api.schemas import SitemapStory
from unbubble_core.models import Story

router = APIRouter(prefix="/sitemap", tags=["sitemap"])


@router.get("/stories", summary="Story addresses of one month")
def list_sitemap_stories(db: DbSession, year: Year, month: Month) -> list[SitemapStory]:
    """Every published story first published in one Swiss calendar month.

    Ordered by first publication. ``lastmod`` is ``last_activity_at``, falling
    back to ``first_published_at``. A month without stories is an empty list
    rather than a 404: which months exist is `/v1/archive/days`, and a sitemap
    index built from it never asks for one that does not.
    """
    lo, hi = month_bounds(year, month)
    rows = db.execute(
        dated_stories(lo, hi)
        .with_only_columns(Story.slug, lastmod())
        .order_by(Story.first_published_at.asc(), Story.slug)
    ).all()
    return [SitemapStory(slug=slug, lastmod=modified) for slug, modified in rows]
