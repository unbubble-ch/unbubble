"""The alerter takes the health check's verdict, not its console output."""

import pytest

from unbubble_pipeline import alert, health


def test_the_problems_are_the_reports_own(monkeypatch: pytest.MonkeyPatch) -> None:
    found = ["no successful hourly run for 91.5h", "run ab12 queued for 3.0h"]
    monkeypatch.setattr(health, "check", lambda: health.Report(list(found)))
    assert alert.run_health() == found


def test_a_healthy_report_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check", lambda: health.Report([]))
    assert alert.run_health() == []


def test_a_crash_is_itself_the_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    """The one thing worse than a broken pipeline is a broken monitor that
    reports nothing, so the exception becomes the message."""

    def explode() -> health.Report:
        raise RuntimeError("database gone")

    monkeypatch.setattr(health, "check", explode)
    problems = alert.run_health()
    assert len(problems) == 1
    assert "database gone" in problems[0]


def test_the_human_report_is_not_echoed_into_the_alert(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def noisy() -> health.Report:
        print("scheduler\n  queued 0\n" + "table row\n" * 50)
        return health.Report(["one thing"])

    monkeypatch.setattr(health, "check", noisy)
    assert alert.run_health() == ["one thing"]
    assert capsys.readouterr().out == ""


def test_a_report_with_problems_exits_non_zero() -> None:
    assert health.Report(["something"]).exit_code == 1
    assert health.Report([]).exit_code == 0
    assert health.Report([]).ok
