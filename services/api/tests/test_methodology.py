"""The methodology page's arithmetic, without a database.

`build_parameters` is checked against a real `Settings` instance so a renamed
or removed config field fails here rather than silently reading `None` on the
live page. The three aggregation builders take pre-fetched rows, mirroring how
`balance._scope` is tested -- the ranking and rate arithmetic is what is worth
getting right, not the SQL that feeds it.
"""

from unbubble_api.routers.methodology import (
    build_cost_stats,
    build_guardrail_stats,
    build_parameters,
    build_triage_stats,
)
from unbubble_core.config import Settings


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_build_parameters_reads_every_group_from_settings() -> None:
    settings = _settings(
        story_gate_min_newsrooms=3,
        lean_left_max=-15.0,
        lean_right_min=15.0,
        UNBUBBLE_MODEL_SYNTHESIS="deepseek/deepseek-v4-flash",
    )
    parameters = build_parameters(settings)

    assert parameters.story_gate.min_newsrooms == 3
    assert parameters.frontpage.lean_left_max == -15.0
    assert parameters.frontpage.lean_right_min == 15.0
    assert parameters.synthesis.model_synthesis == "deepseek/deepseek-v4-flash"
    # A parameter never typed into prose by hand: the ±15 cut travels with the
    # config that actually decides it.
    assert parameters.embedding.model == settings.model_embedding


def test_build_parameters_never_carries_secrets_or_endpoints() -> None:
    """The page must not become a map of the infrastructure it runs on."""
    dumped = build_parameters(_settings()).model_dump()
    rendered = str(dumped)
    for forbidden in ("api_base", "api_key", "database_url", "qdrant_url", "sentry_dsn"):
        assert forbidden not in rendered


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
