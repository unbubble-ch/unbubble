"""A site that hangs must reach an operator, not only Docker's health column."""

import httpx
import pytest

from unbubble_core.config import Settings
from unbubble_pipeline import health

URL = "http://api:8000/ready"


def _answering(monkeypatch: pytest.MonkeyPatch, outcome: int | Exception) -> None:
    monkeypatch.setattr(health, "get_settings", lambda: Settings(api_ready_url=URL))

    def get(url: str, *, timeout: float) -> httpx.Response:
        assert url == URL
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome)

    monkeypatch.setattr(health.httpx, "get", get)


def test_a_ready_api_is_healthy(monkeypatch: pytest.MonkeyPatch) -> None:
    _answering(monkeypatch, 200)
    assert health._api() == []


def test_an_api_that_does_not_answer_is_a_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    """Taken from production, 2026-12-10: the process was up and answered nothing."""
    _answering(monkeypatch, httpx.ReadTimeout("timed out"))
    assert health._api() == [f"API did not answer {URL} within 10s"]


def test_an_api_that_says_it_is_not_ready_is_a_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    _answering(monkeypatch, 503)
    assert health._api() == [f"API not ready: {URL} answered 503"]


def test_an_unreachable_api_is_a_problem_not_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    """One check of several: it must return, or the others go unanswered."""
    _answering(monkeypatch, httpx.ConnectError("connection refused"))
    assert health._api() == [f"API unreachable at {URL}: ConnectError"]


def test_without_a_configured_url_the_check_is_silent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A laptop running `make health` has no API to ask, and that is not a fault."""
    monkeypatch.setattr(health, "get_settings", lambda: Settings(api_ready_url=None))
    assert health._api() == []
