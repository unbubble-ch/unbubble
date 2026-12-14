"""The archive by calendar day, and the sitemap's list of story addresses.

Both exist so that every published story has an address a crawler can reach
by following links: the archive from the front page, the sitemap from
`robots.txt`. Both bucket by the Swiss calendar day a story was first
published (`unbubble_api.archive`), so a story is filed under the same day in
each.
"""

from __future__ import annotations

import datetime as dt

from pydantic import Field

from unbubble_core.schemas import StoryCard
from unbubble_core.schemas.common import DisplaySchema


class ArchiveDay(DisplaySchema):
    """One Swiss calendar day on which at least one published story began."""

    date: dt.date
    story_count: int = Field(ge=1)
    #: The latest `last_activity_at` among the day's stories, falling back to a
    #: story's `first_published_at` where it has none: a day page's `lastmod`.
    last_activity_at: dt.datetime


class ArchiveDayPage(DisplaySchema):
    """Every published story of one Swiss calendar day, in the order they began.

    Not paginated: a day holds what the newsrooms covered in one day, which is
    bounded by the news rather than by the age of the corpus.
    """

    date: dt.date
    items: list[StoryCard]
    #: The nearest earlier day that has stories, skipping empty ones, so a page
    #: never links to a day that answers 404.
    previous_date: dt.date | None = None
    #: The nearest later day that has stories.
    next_date: dt.date | None = None


class SitemapStory(DisplaySchema):
    """One story address for a sitemap, and nothing a sitemap does not print."""

    slug: str
    #: `last_activity_at`, or `first_published_at` for a story that has none.
    lastmod: dt.datetime
