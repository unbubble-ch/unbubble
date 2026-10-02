"""The methodology endpoint, without a database.

`build_parameters` is checked against a real `Settings` instance so a renamed
or removed config field fails here rather than silently reading `None` on the
live page. The counts are the pipeline's (`unbubble_core.methodology`, tested
in core); what is checked here is that the endpoint serves the stored set and
its date, and refuses to stand in zeros for a set that was never taken.
"""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from unbubble_api.routers import methodology
from unbubble_api.routers.methodology import build_parameters, get_methodology_report
from unbubble_core.config import Settings
from unbubble_core.schemas.methodology import (
    CostStats,
    GuardrailStats,
    MethodologyFigures,
    TriageStats,
)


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


def test_the_report_serves_the_stored_counts_and_when_they_were_taken(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    taken = datetime(2026, 10, 2, 12, 50, tzinfo=UTC)
    figures = MethodologyFigures(
        window_days=30,
        guardrails=GuardrailStats(window_days=30, syntheses_checked=51_811),
        triage=TriageStats(window_days=30, approved=8, raised=2, raise_rate=0.2),
        cost=CostStats(window_days=30, spend_usd=12.5),
    )
    monkeypatch.setattr(methodology, "latest_figures", lambda db: (figures, taken))

    report = get_methodology_report(Mock(), _settings())

    assert report.guardrails.syntheses_checked == 51_811
    assert report.triage.raise_rate == 0.2
    assert report.cost.spend_usd == 12.5
    # The date the page prints is the date the numbers are true for, not the
    # moment this response happened to be built.
    assert report.generated_at == taken


def test_no_stored_counts_is_an_error_not_a_page_of_zeros(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(methodology, "latest_figures", lambda db: None)

    with pytest.raises(HTTPException) as raised:
        get_methodology_report(Mock(), _settings())

    assert raised.value.status_code == 503
