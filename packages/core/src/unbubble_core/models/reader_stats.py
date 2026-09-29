"""Aggregate reader statistics, copied daily from Umami (docs/analytics.md).

Why a table of our own rather than asking Umami at request time: the public
statistics page must not depend on the analytics service being up, a month
that has closed must keep showing the numbers it closed with, and the small-
count rule (`unbubble_core.reader_stats.suppress`) must be applied in one
place to one stored set of figures. Umami is the source; this is the record.

Nothing here identifies a reader. Every value is a count over a period: page
views, visitors, clicks out to a newsroom, broken down by language, placement
or measured side. The counts are stored as Umami returned them; the API hides
the small ones (decision 0020).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from unbubble_core.models.base import Base, uuid_pk


class ReaderStats(Base):
    """One period's figures, for the whole site (`outlet_id` null) or one outlet.

    `period_kind` is `rolling_30d` -- the thirty days up to the last run,
    replaced every day -- or `month`, a closed calendar month in Swiss time,
    written once after it ends. Months match Umami's own visitor count, which
    starts every browser afresh on the first of the month.
    """

    __tablename__ = "reader_stats"
    __table_args__ = (
        UniqueConstraint(
            "period_kind",
            "period_start",
            "outlet_id",
            name="uq_reader_stats_period_outlet",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    period_kind: Mapped[str] = mapped_column(String(16))
    period_start: Mapped[date] = mapped_column(Date)
    #: Inclusive: the last day the figures cover.
    period_end: Mapped[date] = mapped_column(Date)
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("outlet.id", ondelete="CASCADE"), index=True
    )
    metrics: Mapped[dict[str, Any]]
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
