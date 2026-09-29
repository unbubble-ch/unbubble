"""The statistics report hides what could point at a person, and nothing else.

Built from plain objects rather than a database, like the other routers'
builder tests: the rule is in the mapping, not in the query.
"""

import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

from unbubble_api.routers.statistics import (
    MONTHS_SHOWN,
    outlet_statistics_report,
    statistics_report,
)
from unbubble_core.reader_stats import MIN_COUNT

NZZ = SimpleNamespace(id=uuid.uuid4(), slug="nzz", name="NZZ", language="de")
RSI = SimpleNamespace(id=uuid.uuid4(), slug="rsi", name="RSI", language="it")
WOZ = SimpleNamespace(id=uuid.uuid4(), slug="woz", name="WOZ", language="de")
OUTLETS = [NZZ, RSI, WOZ]


def site_metrics(**over: Any) -> dict[str, Any]:
    return {
        "visitors": 400,
        "visits": 520,
        "pageviews": 1800,
        "visitors_by_language": {"de": 300, "fr": 80, "it": 20},
        "funnel": {"front": 350, "opened": 200, "engaged": 120, "clicked": 60},
        "readers_out": 60,
        "clicks": 95,
        "clicks_by_outlet": {"nzz": 60, "rsi": 30, "woz": 5},
        "clicks_by_zone": {"centre": 90, "left": 5},
        "clicks_cross_language": 31,
        "clicks_paywalled": 40,
        **over,
    }


def outlet_metrics(clicks: int, readers: int) -> dict[str, Any]:
    return {
        "clicks": clicks,
        "readers": readers,
        "clicks_by_site_lang": {"de": clicks},
        "clicks_by_placement": {"lead": clicks},
        "clicks_cross_language": 0,
        "clicks_paywalled": 0,
    }


def row(kind: str, start: date, metrics: dict[str, Any], outlet: Any = None) -> SimpleNamespace:
    return SimpleNamespace(
        period_kind=kind,
        period_start=start,
        period_end=start,
        outlet_id=outlet.id if outlet else None,
        metrics=metrics,
        computed_at=datetime(2026, 9, 29, tzinfo=UTC),
    )


def rolling(metrics: dict[str, Any], outlet: Any = None) -> SimpleNamespace:
    return row("rolling_30d", date(2026, 8, 30), metrics, outlet)


def test_nothing_collected_yet_is_an_empty_report_not_an_error() -> None:
    report = statistics_report([], OUTLETS)
    assert report.current is None
    assert report.months == []
    assert report.min_count == MIN_COUNT


def test_small_counts_are_withheld_with_a_second_cell_so_they_cannot_be_subtracted_back() -> None:
    rows = [
        rolling(site_metrics()),
        rolling(outlet_metrics(60, 41), NZZ),
        rolling(outlet_metrics(30, 22), RSI),
        rolling(outlet_metrics(5, 4), WOZ),
    ]
    current = statistics_report(rows, OUTLETS).current
    assert current is not None
    clicks = {o.outlet.slug: o.clicks for o in current.outlets}
    # WOZ's 5 is withheld; with only it withheld, NZZ 60 + RSI 30 = 90 of 95
    # would give it away, so the smaller of the rest goes too.
    assert clicks == {"nzz": 60, "rsi": None, "woz": None}
    readers = {o.outlet.slug: o.readers for o in current.outlets}
    assert readers == {"nzz": 41, "rsi": None, "woz": None}
    # Withheld outlets come last, alphabetically: the order must not rank them.
    assert [o.outlet.slug for o in current.outlets] == ["nzz", "rsi", "woz"]
    # The zone breakdown has every zone, with zeros shown as zeros.
    assert current.clicks_by_zone == {"left": None, "centre": None, "right": 0, "unmeasured": 0}


def test_zero_is_shown_because_it_identifies_nobody() -> None:
    current = statistics_report([rolling(site_metrics(clicks_paywalled=0))], OUTLETS).current
    assert current is not None
    assert current.clicks_paywalled == 0


def test_months_are_newest_first_and_capped_at_a_year() -> None:
    # Fifteen months from October 2026, the first whole counted month.
    months = [
        row("month", date(2026 + (m + 9) // 12, (m + 9) % 12 + 1, 1), site_metrics())
        for m in range(15)
    ]
    report = statistics_report(months, OUTLETS)
    assert report.current is None
    assert len(report.months) == MONTHS_SHOWN
    assert report.months[0].period.start == date(2027, 12, 1)


def test_outlet_report() -> None:
    report = outlet_statistics_report(RSI, [rolling(outlet_metrics(30, 22), RSI)])
    assert report.outlet.slug == "rsi"
    assert report.current is not None
    assert report.current.clicks == 30
    assert report.current.clicks_by_site_lang == {"de": 30, "fr": 0, "it": 0}


def test_a_month_before_the_events_existed_is_not_listed_as_a_month_of_no_clicks() -> None:
    before = row("month", date(2026, 9, 1), site_metrics())
    after = row("month", date(2026, 10, 1), site_metrics())
    report = statistics_report([before, after], OUTLETS)
    assert [m.period.start for m in report.months] == [date(2026, 10, 1)]
    outlet = outlet_statistics_report(
        RSI,
        [
            row("month", date(2026, 9, 1), outlet_metrics(30, 22), RSI),
            row("month", date(2026, 10, 1), outlet_metrics(30, 22), RSI),
        ],
    )
    assert [m.period.start for m in outlet.months] == [date(2026, 10, 1)]
