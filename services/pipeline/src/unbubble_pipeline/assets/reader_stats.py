"""Copy the day's reader statistics from Umami into `reader_stats` (decision 0020)."""

from datetime import date, datetime, timedelta

from dagster import AssetExecutionContext, Failure, Output, asset
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from unbubble_core.config import get_settings
from unbubble_core.models import Outlet, ReaderStats
from unbubble_core.reader_stats import (
    MONTH,
    ROLLING,
    TIMEZONE,
    bounds_ms,
    counted,
    previous_month,
    rolling_period,
)
from unbubble_pipeline.reader_stats import collect
from unbubble_pipeline.resources import PostgresResource
from unbubble_pipeline.umami import Umami


@asset(group_name="reader_stats", compute_kind="umami")
def reader_stats(context: AssetExecutionContext, db: PostgresResource) -> Output[int]:
    """The last thirty days, replaced daily, and last month once it has closed.

    Also the site's silence alarm. A day with no page view at all is not a quiet
    day on a public news site: it is a tracker that stopped reaching Umami, and
    from 2026-09-10 to 2026-09-29 that went unseen for nineteen days because
    nothing read the dashboard. The figures are written first and the run then
    fails, so the page keeps its numbers and the red run carries the reason.
    """
    settings = get_settings()
    if not settings.umami_configured:
        context.log.info("Umami is not configured; no reader statistics to copy")
        return Output(0, metadata={"configured": False})
    # Settings refuses a partial configuration at startup; this narrows the types.
    if not (settings.umami_website_id and settings.umami_username and settings.umami_password):
        raise Failure("Umami is half configured")

    today = datetime.now(TIMEZONE).date()
    month_start, month_end = previous_month(today)
    with db.session() as session:
        outlets = {slug: id_ for id_, slug in session.execute(select(Outlet.id, Outlet.slug))}
        month_done = session.scalar(
            select(ReaderStats.id).where(
                ReaderStats.period_kind == MONTH,
                ReaderStats.period_start == month_start,
                ReaderStats.outlet_id.is_(None),
            )
        )

    # Nothing before the events went live (COUNTING_SINCE): a period reaching
    # back further would set clicks from a few days against visitors from all.
    periods: list[tuple[str, date, date]] = []
    rolling = rolling_period(today)
    if rolling is not None:
        periods.append((ROLLING, *rolling))
    if month_done is None and counted(month_start):
        periods.append((MONTH, month_start, month_end))

    with Umami(
        settings.umami_api_base or "",
        settings.umami_website_id,
        settings.umami_username,
        settings.umami_password,
    ) as umami:
        results = [
            (kind, start, end, collect(umami, *bounds_ms(start, end), outlets))
            for kind, start, end in periods
        ]
        now_ms = int(datetime.now(TIMEZONE).timestamp() * 1000)
        last_day = umami.stats(now_ms - int(timedelta(days=1).total_seconds() * 1000), now_ms)[
            "pageviews"
        ]

    rows = 0
    with db.session() as session:
        for kind, start, end, (site, per_outlet) in results:
            if kind == ROLLING:
                session.execute(delete(ReaderStats).where(ReaderStats.period_kind == ROLLING))
            batch = [{"outlet_id": None, "metrics": site}] + [
                {"outlet_id": outlets[slug], "metrics": metrics}
                for slug, metrics in per_outlet.items()
            ]
            for row in batch:
                statement = insert(ReaderStats).values(
                    period_kind=kind, period_start=start, period_end=end, **row
                )
                session.execute(
                    statement.on_conflict_do_update(
                        constraint="uq_reader_stats_period_outlet",
                        set_={"metrics": statement.excluded.metrics, "period_end": end},
                    )
                )
            rows += len(batch)
            context.log.info(
                "%s %s..%s: %d visitors, %d clicks out",
                kind,
                start,
                end,
                site["visitors"],
                site["clicks"],
            )

    rolling_site = next((site for kind, _, _, (site, _) in results if kind == ROLLING), None)
    metadata = {
        "rows": rows,
        "periods": ", ".join(kind for kind, *_ in periods) or "none yet",
        "visitors_30d": rolling_site["visitors"] if rolling_site else 0,
        "clicks_30d": rolling_site["clicks"] if rolling_site else 0,
        "pageviews_last_24h": last_day,
    }
    if last_day == 0:
        raise Failure(
            "no page view reached Umami in the last 24 hours; check that the site's "
            "CSP still allows the analytics origin and that the tracker loads",
            metadata=metadata,
        )
    return Output(rows, metadata=metadata)


__all__ = ["reader_stats"]
