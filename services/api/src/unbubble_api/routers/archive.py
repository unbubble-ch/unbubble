"""The archive: every published story, filed under the Swiss day it began.

The front page links a few dozen stories and the rest would be reachable only
through the sitemap; a crawler weighs a page it can reach by following links
above one it is merely told about. These routes give every published story a
path of links: archive, day, story. Which day a story belongs to is
`unbubble_api.archive`.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Path, Query
from fastapi.exceptions import RequestValidationError
from sqlalchemy import func

from unbubble_api.archive import dated_stories, day_bounds, lastmod, month_bounds, neighbours
from unbubble_api.archive import swiss_day as swiss_day_of
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_api.errors import NOT_FOUND, not_found
from unbubble_api.routers.stories import story_cards
from unbubble_api.schemas import ArchiveDay, ArchiveDayPage
from unbubble_core.models import Story

router = APIRouter(prefix="/archive", tags=["archive"])

#: Wide enough for any date the site can hold, narrow enough that the bounds
#: arithmetic cannot overflow `datetime` (31 December 9999 has no next day).
FIRST_YEAR, LAST_YEAR = 2000, 2999
Year = Annotated[int, Query(ge=FIRST_YEAR, le=LAST_YEAR)]
Month = Annotated[int, Query(ge=1, le=12)]

#: Exactly ``YYYY-MM-DD``. A plain `date` parameter would also accept
#: ``2026-12-10T00:00`` and serve the same page under a second address, which
#: a crawler counts as a duplicate of the first.
IsoDate = Annotated[
    str,
    Path(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="A Swiss calendar day, `YYYY-MM-DD`.",
        examples=["2026-12-10"],
    ),
]


def invalid(where: tuple[str, str], message: str, given: object) -> RequestValidationError:
    """A 422 in the shape FastAPI gives its own, which the client already knows."""
    return RequestValidationError(
        [{"type": "value_error", "loc": where, "msg": message, "input": given}]
    )


@router.get("/days", summary="Days with stories")
def list_archive_days(
    db: DbSession, year: Year | None = None, month: Month | None = None
) -> list[ArchiveDay]:
    """Every Swiss calendar day with at least one published story, newest first.

    One row per day and no pagination: the list grows by one row a day, 81
    rows on the corpus of 2026-12-14. ``year`` restricts it to one year, and
    ``month`` together with ``year`` to one month. ``last_activity_at`` is the
    day page's ``lastmod``.
    """
    if month is not None and year is None:
        raise invalid(("query", "month"), "month is only valid together with year.", month)
    lo: dt.datetime | None = None
    hi: dt.datetime | None = None
    if year is not None:
        lo, hi = (
            month_bounds(year, month)
            if month is not None
            else day_bounds(dt.date(year, 1, 1), dt.date(year + 1, 1, 1))
        )
    day = swiss_day_of()
    rows = db.execute(
        dated_stories(lo, hi)
        .with_only_columns(day, func.count(), func.max(lastmod()))
        .group_by(day)
        .order_by(day.desc())
    ).all()
    return [
        ArchiveDay(date=date, story_count=count, last_activity_at=latest)
        for date, count, latest in rows
    ]


@router.get("/days/{date}", summary="Stories of one day", responses=NOT_FOUND)
def get_archive_day(
    date: IsoDate, db: DbSession, language: CurrentLanguage, settings: AppSettings
) -> ArchiveDayPage:
    """Every published story first published on one Swiss calendar day, as cards.

    In the order the stories began, so the day reads top to bottom as it
    happened, and not capped: the busiest day on the corpus of 2026-12-14 held
    69 stories, a 58 KB response built in about 0.33 s. A day without stories
    is a 404 rather than an empty page, so no address in the archive answers
    with nothing on it. ``previous_date`` and ``next_date`` skip empty days.
    """
    try:
        day = dt.date.fromisoformat(date)
    except ValueError:
        raise invalid(("path", "date"), "Not a calendar day.", date) from None
    if not FIRST_YEAR <= day.year <= LAST_YEAR:
        # A real day, and one on which nothing was published.
        raise not_found("archive day")
    lo, hi = day_bounds(day, day + dt.timedelta(days=1))
    items = story_cards(
        db,
        dated_stories(lo, hi).order_by(Story.first_published_at.asc(), Story.slug),
        language,
        settings,
    )
    if not items:
        raise not_found("archive day")
    previous_date, next_date = neighbours(db, day)
    return ArchiveDayPage(date=day, items=items, previous_date=previous_date, next_date=next_date)
