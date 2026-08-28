"""The alerter reads the health report the way a human would."""

from unbubble_pipeline.alert import problems_in


def test_problem_lines_are_extracted() -> None:
    report = (
        "scheduler\n  queued 0\n\nPROBLEMS (2):\n"
        "  - no successful hourly run for 91.5h\n  - run ab12 queued for 3.0h\n"
    )
    assert problems_in(report) == ["no successful hourly run for 91.5h", "run ab12 queued for 3.0h"]


def test_healthy_report_has_no_problems() -> None:
    assert problems_in("last activity\n  ...\nhealthy\n") == []


def test_a_report_with_no_verdict_is_itself_a_problem() -> None:
    assert problems_in("traceback garbage") == ["health check produced no verdict"]
