"""The rules for published reader statistics (decision 0020)."""

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from unbubble_core.config import Settings
from unbubble_core.reader_stats import (
    COUNTING_SINCE,
    MIN_COUNT,
    TIMEZONE,
    bounds_ms,
    counted,
    previous_month,
    rolling_period,
    shown,
    shown_breakdown,
)


@pytest.mark.parametrize(
    ("count", "published"),
    [(None, None), (0, 0), (1, None), (MIN_COUNT - 1, None), (MIN_COUNT, MIN_COUNT), (250, 250)],
)
def test_small_counts_are_hidden_but_zero_is_not(count: int | None, published: int | None) -> None:
    assert shown(count) == published


def test_rolling_period_is_thirty_complete_days() -> None:
    period = rolling_period(date(2027, 1, 15))
    assert period is not None
    start, end = period
    assert end == date(2027, 1, 14)
    assert (end - start).days + 1 == 30


def test_nothing_reaches_back_before_the_events_went_live() -> None:
    # Before the first whole counted day is over there is no period at all;
    # in the first thirty days the window starts on that day, not before.
    assert rolling_period(COUNTING_SINCE) is None
    assert rolling_period(date(2026, 10, 5)) == (COUNTING_SINCE, date(2026, 10, 4))
    assert not counted(date(2026, 9, 1))
    assert counted(date(2026, 10, 1))


def test_previous_month_crosses_the_year() -> None:
    assert previous_month(date(2026, 1, 3)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert previous_month(date(2026, 3, 1)) == (date(2026, 2, 1), date(2026, 2, 28))


def test_bounds_follow_swiss_midnight_across_the_clock_change() -> None:
    # October 2026 ends on the night the clocks go back: the month is an hour
    # longer than 31 x 24 hours, and a UTC month would cut its last hour off.
    lo, hi = bounds_ms(date(2026, 10, 1), date(2026, 10, 31))
    assert datetime.fromtimestamp(lo / 1000, TIMEZONE) == datetime(2026, 10, 1, tzinfo=TIMEZONE)
    assert (hi + 1 - lo) / 3_600_000 == 31 * 24 + 1


def test_umami_is_all_or_nothing() -> None:
    assert not Settings(_env_file=None).umami_configured  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="half configured"):
        Settings(_env_file=None, umami_api_base="http://umami:3000")  # type: ignore[call-arg]
    full = Settings(  # type: ignore[call-arg]
        _env_file=None,
        umami_api_base="http://umami:3000",
        umami_website_id="w",
        umami_username="u",
        umami_password="p",
    )
    assert full.umami_configured


def test_one_hidden_part_takes_the_smallest_other_with_it() -> None:
    assert shown_breakdown({"de": 40, "fr": 12, "it": 3}) == {"de": 40, "fr": None, "it": None}
    # Two hidden parts already cannot be told apart by subtraction.
    assert shown_breakdown({"de": 40, "fr": 4, "it": 3}) == {"de": 40, "fr": None, "it": None}
    # Zeros are never the second cell: hiding a zero protects nothing.
    assert shown_breakdown({"de": 40, "fr": 0, "it": 3}) == {"de": None, "fr": 0, "it": None}
    assert shown_breakdown({"de": 40, "fr": 12}) == {"de": 40, "fr": 12}
