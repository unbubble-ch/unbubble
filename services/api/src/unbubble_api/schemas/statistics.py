"""Published reader statistics: what unbubble's readers did, counted (decision 0020).

Every number here is a count over a period, copied from the self-hosted Umami
by the pipeline and passed through the small-count rule on the way out. A
`None` count is never "unknown": it means fewer than `min_count`, withheld so
that a small number cannot point at a person.

The difference between the two kinds of count matters and is kept in the
names: `clicks` counts clicks, `readers` and `visitors` count distinct
browsers in the period. A reader who opens three NZZ articles is three clicks
and one reader.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from unbubble_core.schemas.common import DisplaySchema

#: Fewer than `min_count`, withheld. Zero is shown as zero.
Count = int | None


class StatsPeriod(DisplaySchema):
    #: `rolling_30d`: the thirty days before the last refresh; `month`: a closed
    #: calendar month, Swiss time.
    kind: Literal["rolling_30d", "month"]
    start: date
    #: Inclusive.
    end: date
    computed_at: datetime


class FunnelStep(DisplaySchema):
    """How many visitors got this far, in this order, within an hour."""

    #: `front`: saw the front page; `opened`: opened a story from it; `engaged`:
    #: stayed on a story page 15 seconds; `clicked`: went on to a newsroom.
    step: Literal["front", "opened", "engaged", "clicked"]
    visitors: Count


class StatsOutlet(DisplaySchema):
    slug: str
    name: str
    language: str


class OutletClicks(DisplaySchema):
    outlet: StatsOutlet
    clicks: Count
    readers: Count


class SiteStats(DisplaySchema):
    period: StatsPeriod
    visitors: Count
    visits: Count
    pageviews: Count
    #: Visitors by the site language they read in. A visitor who switches
    #: language counts in both, so these need not add up to `visitors`.
    visitors_by_language: dict[str, Count]
    funnel: list[FunnelStep]
    #: Visitors who clicked through to at least one newsroom.
    readers_out: Count
    clicks: Count
    #: Clicks to an article in another language than the page it was on.
    clicks_cross_language: Count
    clicks_paywalled: Count
    #: Clicks by the measured position of the outlet, as the spectrum draws it.
    clicks_by_zone: dict[str, Count]
    #: Every outlet readers were sent to, most clicked first; withheld counts
    #: last, alphabetically, so the order gives nothing away either.
    outlets: list[OutletClicks]


class StatisticsReport(DisplaySchema):
    min_count: int
    current: SiteStats | None
    #: Closed months, newest first.
    months: list[SiteStats]


class OutletStats(DisplaySchema):
    period: StatsPeriod
    clicks: Count
    readers: Count
    #: Clicks by the language of the page the reader came from.
    clicks_by_site_lang: dict[str, Count]
    #: Where on unbubble the link was: `lead` (the newsroom's article in the
    #: source list), `more` (its further pieces), `insight` (named in «Was
    #: auffällt», only in periods before those names became in-page links),
    #: `copy`, `rerun`, `photo-credit`.
    clicks_by_placement: dict[str, Count]
    clicks_cross_language: Count
    clicks_paywalled: Count


class OutletStatisticsReport(DisplaySchema):
    min_count: int
    outlet: StatsOutlet
    current: OutletStats | None
    months: list[OutletStats]
