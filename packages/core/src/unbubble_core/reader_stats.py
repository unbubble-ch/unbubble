"""The rules for published reader statistics, in one place (decision 0020).

The pipeline writes the counts and the API shows them; both need to agree on
what a period is and which counts may be shown, so neither defines its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

#: A count below this is shown as "fewer than", never as its value.
#:
#: The figures are anonymous, but a small one can still point at a person: a
#: newsroom told "3 readers from Ticino clicked your article this month" may
#: know who they are. Ten is a round, cautious floor chosen for that reason; it
#: is a convention, not a measurement.
MIN_COUNT = 10

#: Swiss time, because a reader's "September" ends at midnight in Zurich.
TIMEZONE = ZoneInfo("Europe/Zurich")

#: The first whole day on which the site sent the events of decision 0019.
#:
#: They went live on 2026-09-29, partway through the day. Before this date
#: Umami counted visitors but no story opens and no clicks out, so any period
#: reaching back further would compare visitors from thirty days with clicks
#: from a few, and a month from before would read as a month in which nobody
#: went on to a newsroom. Periods start here at the earliest.
COUNTING_SINCE = date(2026, 9, 30)

ROLLING = "rolling_30d"
MONTH = "month"
ROLLING_DAYS = 30


def shown(count: int | None) -> int | None:
    """The count as it may be published: zero stays zero, 1-9 become `None`.

    Zero is shown because it identifies nobody, and "no reader went there" is
    the honest answer a newsroom is owed.
    """
    if count is None or count == 0 or count >= MIN_COUNT:
        return count
    return None


def shown_breakdown(counts: Mapping[str, int]) -> dict[str, int | None]:
    """A breakdown as it may be published, with its parts hidden as a set.

    Hiding one small part is not enough when the total and the other parts
    are shown: "15 clicks, 12 from German pages" gives the hidden French count
    away as 3. So when exactly one part is hidden, the smallest other non-zero
    part is hidden with it, and no subtraction recovers either.
    """
    out = {key: shown(value) for key, value in counts.items()}
    hidden = [key for key, value in out.items() if value is None]
    if len(hidden) == 1:
        visible = [(value, key) for key, value in out.items() if value]
        if visible:
            out[min(visible)[1]] = None
    return out


def rolling_period(today: date) -> tuple[date, date] | None:
    """The thirty complete days before `today`, inclusive at both ends.

    Shorter while fewer than thirty days have been counted, and `None` before
    the first whole day is over.
    """
    end = today - timedelta(days=1)
    start = max(end - timedelta(days=ROLLING_DAYS - 1), COUNTING_SINCE)
    return (start, end) if start <= end else None


def counted(start: date) -> bool:
    """Whether a period starting on `start` lies wholly inside the counting."""
    return start >= COUNTING_SINCE


def previous_month(today: date) -> tuple[date, date]:
    """The calendar month before the one `today` is in, inclusive at both ends."""
    end = today.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def bounds_ms(start: date, end: date) -> tuple[int, int]:
    """Epoch milliseconds from `start` 00:00 to the end of `end`, Swiss time."""
    lo = datetime.combine(start, time.min, TIMEZONE)
    hi = datetime.combine(end + timedelta(days=1), time.min, TIMEZONE)
    return int(lo.timestamp() * 1000), int(hi.timestamp() * 1000) - 1
