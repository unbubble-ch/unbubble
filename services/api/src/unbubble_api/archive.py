"""Which calendar day a published story belongs to, decided once.

The archive pages and the sitemap both file stories by day and by month, and a
story listed under 9 December in one and 10 December in the other would be a
contradiction a crawler can see. So the rule lives here and both read it.

The day is the Swiss one: a story first published at 23:30 UTC on 9 December
appeared at 00:30 on the 10th for every reader of the site, and filing it by
UTC would put it under a date no reader saw it on. It is the day of
`first_published_at`, the earliest member article, rather than of the latest
activity, so that a story does not walk through the calendar as coverage
arrives. That field only ever moves earlier (`clustering.stories`), so the one
way a story changes day is a late-attached article that was itself published
on an earlier day.

A published story without `first_published_at` belongs to no day and is left
out of both. The pipeline sets it from the members' publication times whenever
it forms a story, so such a row has no member with a date at all. On the
corpus of 2026-12-14 two of 3,292 published stories had none, and both were
written by a test rather than formed by the pipeline. Inventing a day for one
would file it under a date nobody published it on.

Day boundaries are computed in Python and compared against the indexed
column, rather than converting every row's timestamp in SQL, so a single day
or month is a range scan of `ix_story_status_published`.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, Select, cast, func
from sqlalchemy.orm import Session

from unbubble_api.queries import published_stories
from unbubble_core.models import Story

__all__ = [
    "SWISS_TIME",
    "dated_stories",
    "day_bounds",
    "day_of",
    "lastmod",
    "month_bounds",
    "neighbours",
    "swiss_day",
]

SWISS_TIME = ZoneInfo("Europe/Zurich")


def day_of(moment: dt.datetime) -> dt.date:
    """The Swiss calendar day an aware timestamp falls on."""
    return moment.astimezone(SWISS_TIME).date()


def day_bounds(first: dt.date, after_last: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """Swiss midnight at the start of ``first`` to Swiss midnight at ``after_last``.

    Half-open, so consecutive ranges neither overlap nor leave a gap. Built from
    the zone rather than as UTC plus an offset because the offset is one hour in
    winter and two in summer, and a day that contains the switch is 23 or 25
    hours long.
    """
    return (
        dt.datetime.combine(first, dt.time.min, SWISS_TIME),
        dt.datetime.combine(after_last, dt.time.min, SWISS_TIME),
    )


def month_bounds(year: int, month: int) -> tuple[dt.datetime, dt.datetime]:
    """The Swiss calendar month as a half-open range of instants."""
    first = dt.date(year, month, 1)
    after = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    return day_bounds(first, after)


def swiss_day() -> Any:
    """The SQL expression for a story's Swiss calendar day, for grouping."""
    return cast(func.timezone(SWISS_TIME.key, Story.first_published_at), Date)


def lastmod() -> Any:
    """When a story last changed, as a sitemap states it.

    `last_activity_at` is written in the same step that dates a story, so the
    fallback is for a row that predates it rather than for a common case.
    """
    return func.coalesce(Story.last_activity_at, Story.first_published_at)


def dated_stories(lo: dt.datetime | None = None, hi: dt.datetime | None = None) -> Select[Any]:
    """Published stories that have a day, optionally within ``[lo, hi)``."""
    stmt = published_stories().where(Story.first_published_at.is_not(None))
    if lo is not None:
        stmt = stmt.where(Story.first_published_at >= lo)
    if hi is not None:
        stmt = stmt.where(Story.first_published_at < hi)
    return stmt


def neighbours(db: Session, day: dt.date) -> tuple[dt.date | None, dt.date | None]:
    """The nearest earlier and later days that have stories.

    Read as the nearest timestamps on either side of the day rather than as
    the neighbouring calendar dates, so a page links past days with nothing
    on them instead of to a 404.
    """
    lo, hi = day_bounds(day, day + dt.timedelta(days=1))
    before = db.scalar(dated_stories(hi=lo).with_only_columns(func.max(Story.first_published_at)))
    after = db.scalar(dated_stories(lo=hi).with_only_columns(func.min(Story.first_published_at)))
    return (
        day_of(before) if before is not None else None,
        day_of(after) if after is not None else None,
    )
