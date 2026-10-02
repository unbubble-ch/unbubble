"""The methodology page's counts: their arithmetic, and the stored set.

The three aggregation builders take pre-fetched rows, mirroring how
`balance._scope` is tested -- the ranking and rate arithmetic is what is worth
getting right, not the SQL that feeds it. The store is checked against a real
Postgres, because "the API reads what the pipeline wrote" is a property of the
table, not of either function alone.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from unbubble_core.methodology import (
    build_cost_stats,
    build_guardrail_stats,
    build_triage_stats,
    compute_figures,
    latest_figures,
    store_figures,
)
from unbubble_core.schemas.methodology import MethodologyFigures


def test_guardrail_shapes_are_ranked_and_normalised() -> None:
    reports: list[dict[str, object]] = [
        {"errors": ["quote from 'srf-news' not found in its own extract"]},
        {"errors": ["quote from 'blick' not found in its own extract"]},
        {"insight_warnings": ["insight names 1 of 3 covering newsrooms"]},
        {},  # a clean synthesis: counted towards the denominator, not the failures
    ]

    stats = build_guardrail_stats(reports, window_days=30)

    assert stats.syntheses_checked == 4
    assert stats.total_failures == 3
    # The two quote messages differ only by outlet slug and must collapse to
    # one shape -- that is the entire point of `shape_of`.
    top = stats.top[0]
    assert top.bucket == "errors"
    assert top.shape == "quote from X not found in its own extract"
    assert top.count == 2
    assert top.share == 2 / 3


def test_guardrail_stats_on_an_empty_window_divides_by_nothing() -> None:
    stats = build_guardrail_stats([], window_days=7)
    assert stats.total_failures == 0
    assert stats.top == []


def test_triage_rate_is_raised_over_judged_not_over_everything() -> None:
    stats = build_triage_stats([("approve", 8), ("raise", 92)], window_days=1)
    assert stats.approved == 8
    assert stats.raised == 92
    assert stats.raise_rate == 92 / 100


def test_triage_stats_on_an_empty_window_divides_by_nothing() -> None:
    stats = build_triage_stats([], window_days=1)
    assert stats.raise_rate == 0.0


def test_cost_stats_sort_by_spend_and_compute_cache_hit_share() -> None:
    rows = [
        ("perspective", 1065, 1065, 191.7, 1_000_000, 520_000),
        ("synthesize", 120, 120, 211.2, 400_000, None),
        ("extract", 10, 10, 6.6, None, None),
    ]

    stats = build_cost_stats(rows, window_days=30, spend_today_usd=6.96, daily_cap_usd=25.0)

    assert [row.purpose for row in stats.by_purpose] == ["synthesize", "perspective", "extract"]
    assert stats.spend_usd == 191.7 + 211.2 + 6.6
    assert stats.spend_today_usd == 6.96
    assert stats.daily_cap_usd == 25.0
    perspective = next(row for row in stats.by_purpose if row.purpose == "perspective")
    assert perspective.cache_hit_share == 0.52
    # No prompt-token figure at all (calls made before cache tracking shipped)
    # must read as "unknown", never as a false 0% hit rate.
    synthesize = next(row for row in stats.by_purpose if row.purpose == "synthesize")
    assert synthesize.cache_hit_share is None


def test_every_part_of_a_computed_set_covers_the_same_window(session: Session) -> None:
    figures = compute_figures(session, daily_cap_usd=25.0, window_days=3)

    assert figures.window_days == 3
    assert figures.guardrails.window_days == 3
    assert figures.triage.window_days == 3
    assert figures.cost.window_days == 3
    assert figures.cost.daily_cap_usd == 25.0
    session.rollback()


def test_the_stored_set_is_what_is_read_back_and_a_new_run_replaces_it(session: Session) -> None:
    """A window no real run uses, and rolled back, so a developer's own stored
    figures survive the test run."""
    window = 9_999
    first = compute_figures(session, daily_cap_usd=25.0, window_days=window)
    taken = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)
    store_figures(session, first, generated_at=taken)
    session.flush()

    stored = latest_figures(session, window)
    assert stored is not None
    assert stored == (first, taken)

    later = datetime(2026, 10, 2, 13, 0, tzinfo=UTC)
    second = MethodologyFigures.model_validate(
        first.model_dump() | {"corpus": first.corpus.model_copy(update={"articles_total": -1})}
    )
    store_figures(session, second, generated_at=later)
    session.flush()
    session.expire_all()

    replaced = latest_figures(session, window)
    assert replaced is not None
    assert replaced[0].corpus.articles_total == -1
    assert replaced[1] == later
    session.rollback()


def test_nothing_stored_reads_as_nothing_rather_than_as_zeros(session: Session) -> None:
    assert latest_figures(session, 9_998) is None
    session.rollback()
