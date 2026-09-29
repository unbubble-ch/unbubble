"""Reader statistics: how many readers unbubble sent where (decision 0020).

The pipeline copies the counts from Umami once a day (`reader_stats`); this
router only reads that table and applies the small-count rule, so the page
works whether or not the analytics service is up. `unbubble_core.reader_stats`
holds the rule; nothing here decides what may be shown.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from fastapi import APIRouter
from sqlalchemy import or_, select

from unbubble_api.deps import DbSession
from unbubble_api.errors import NOT_FOUND, not_found
from unbubble_api.schemas import (
    FunnelStep,
    OutletClicks,
    OutletStatisticsReport,
    OutletStats,
    SiteStats,
    StatisticsReport,
    StatsOutlet,
    StatsPeriod,
)
from unbubble_core.models import Outlet, ReaderStats
from unbubble_core.reader_stats import MIN_COUNT, MONTH, ROLLING, counted, shown, shown_breakdown

router = APIRouter(prefix="/statistics", tags=["statistics"])

#: A year of closed months: enough to see a trend, few enough to read.
MONTHS_SHOWN = 12

_FUNNEL = ("front", "opened", "engaged", "clicked")
_ZONES = ("left", "centre", "right", "unmeasured")
_LANGUAGES = ("de", "fr", "it")


def _period(row: Any) -> StatsPeriod:
    return StatsPeriod(
        kind=row.period_kind,
        start=row.period_start,
        end=row.period_end,
        computed_at=row.computed_at,
    )


def _fixed(counts: Mapping[str, int], keys: Iterable[str]) -> dict[str, int]:
    """Every expected key, zero where Umami had nothing, plus anything else it had."""
    return {**dict.fromkeys(keys, 0), **counts}


def _stats_outlet(outlet: Any) -> StatsOutlet:
    return StatsOutlet(slug=outlet.slug, name=outlet.name, language=str(outlet.language))


def site_stats(row: Any, outlet_rows: Mapping[str, Any], outlets: Mapping[str, Any]) -> SiteStats:
    """One period for the whole site. `outlet_rows` and `outlets` are keyed by slug."""
    m = row.metrics
    clicks = shown_breakdown({s: n for s, n in m["clicks_by_outlet"].items() if s in outlets})
    listed = []
    for slug, count in clicks.items():
        readers = outlet_rows[slug].metrics["readers"] if slug in outlet_rows else None
        listed.append(
            OutletClicks(
                outlet=_stats_outlet(outlets[slug]),
                clicks=count,
                readers=shown(readers) if count is not None else None,
            )
        )
    listed.sort(key=lambda o: (o.clicks is None, -(o.clicks or 0), o.outlet.name))
    return SiteStats(
        period=_period(row),
        visitors=shown(m["visitors"]),
        visits=shown(m["visits"]),
        pageviews=shown(m["pageviews"]),
        visitors_by_language=shown_breakdown(_fixed(m["visitors_by_language"], _LANGUAGES)),
        funnel=[FunnelStep(step=step, visitors=shown(m["funnel"][step])) for step in _FUNNEL],
        readers_out=shown(m["readers_out"]),
        clicks=shown(m["clicks"]),
        clicks_cross_language=shown(m["clicks_cross_language"]),
        clicks_paywalled=shown(m["clicks_paywalled"]),
        clicks_by_zone=shown_breakdown(_fixed(m["clicks_by_zone"], _ZONES)),
        outlets=listed,
    )


def outlet_stats(row: Any) -> OutletStats:
    m = row.metrics
    return OutletStats(
        period=_period(row),
        clicks=shown(m["clicks"]),
        readers=shown(m["readers"]),
        clicks_by_site_lang=shown_breakdown(_fixed(m["clicks_by_site_lang"], _LANGUAGES)),
        clicks_by_placement=shown_breakdown(m["clicks_by_placement"]),
        clicks_cross_language=shown(m["clicks_cross_language"]),
        clicks_paywalled=shown(m["clicks_paywalled"]),
    )


def statistics_report(rows: Iterable[Any], outlets: Iterable[Any]) -> StatisticsReport:
    by_id = {outlet.id: outlet for outlet in outlets}
    by_slug = {outlet.slug: outlet for outlet in by_id.values()}
    site = [row for row in rows if row.outlet_id is None]
    per_period: dict[tuple[str, Any], dict[str, Any]] = {}
    for row in rows:
        if row.outlet_id in by_id:
            key = (row.period_kind, row.period_start)
            per_period.setdefault(key, {})[by_id[row.outlet_id].slug] = row

    def build(row: Any) -> SiteStats:
        return site_stats(row, per_period.get((row.period_kind, row.period_start), {}), by_slug)

    current = next((row for row in site if row.period_kind == ROLLING), None)
    months = sorted(
        (row for row in site if row.period_kind == MONTH and counted(row.period_start)),
        key=lambda r: r.period_start,
    )
    return StatisticsReport(
        min_count=MIN_COUNT,
        current=build(current) if current is not None else None,
        months=[build(row) for row in reversed(months[-MONTHS_SHOWN:])],
    )


def outlet_statistics_report(outlet: Any, rows: Iterable[Any]) -> OutletStatisticsReport:
    rows = list(rows)
    current = next((row for row in rows if row.period_kind == ROLLING), None)
    months = sorted(
        (row for row in rows if row.period_kind == MONTH and counted(row.period_start)),
        key=lambda r: r.period_start,
    )
    return OutletStatisticsReport(
        min_count=MIN_COUNT,
        outlet=_stats_outlet(outlet),
        current=outlet_stats(current) if current is not None else None,
        months=[outlet_stats(row) for row in reversed(months[-MONTHS_SHOWN:])],
    )


@router.get("", summary="Reader statistics for the whole site")
def get_statistics(db: DbSession) -> StatisticsReport:
    rows = db.scalars(select(ReaderStats)).all()
    return statistics_report(rows, db.scalars(select(Outlet)).all())


@router.get("/outlets/{slug}", summary="Readers unbubble sent to one outlet", responses=NOT_FOUND)
def get_outlet_statistics(slug: str, db: DbSession) -> OutletStatisticsReport:
    outlet = db.scalar(select(Outlet).where(Outlet.slug == slug))
    if outlet is None:
        raise not_found("outlet")
    rows = db.scalars(
        select(ReaderStats).where(
            ReaderStats.outlet_id == outlet.id,
            or_(ReaderStats.period_kind == ROLLING, ReaderStats.period_kind == MONTH),
        )
    ).all()
    return outlet_statistics_report(outlet, rows)
