"""A follow-up's headline names its own step (docs/decisions/0032)."""

from __future__ import annotations

import pytest

from unbubble_core.llm.guardrails.report import ValidationReport
from unbubble_core.llm.guardrails.steps import headline_problems


@pytest.mark.parametrize(
    "headline",
    [
        "Neue Details zum Flydubai-Copiloten",
        "Weitere Entwicklungen im Fall Cornell",
        "Nouveaux détails sur le copilote de Flydubai",
        "Nuovi dettagli sul copilota",
    ],
)
def test_a_headline_that_names_no_step_is_sent_back(headline: str) -> None:
    assert headline_problems(headline, ["Angriff im Cockpit"]) != []


def test_a_headline_repeating_the_earlier_step_is_sent_back() -> None:
    problems = headline_problems(
        "Misslungene Hinrichtung in Tennessee löst Debatte über Todesstrafe aus",
        ["Gescheiterte Hinrichtung in Tennessee löst Debatte über Todesstrafe aus"],
    )

    assert len(problems) == 1 and "earlier step" in problems[0]


def test_a_headline_naming_the_new_step_passes_though_it_shares_names() -> None:
    # 0.78 on the production copy: the closest a good follow-up came.
    assert (
        headline_problems(
            "Flydubai-Copilot soll Anschlag auf Flug nach Tel Aviv geplant haben",
            ["Flydubai-Copilot attackiert Piloten auf Flug nach Tel Aviv"],
        )
        == []
    )


def test_a_story_with_no_earlier_steps_is_not_checked_for_repeats() -> None:
    assert headline_problems("Angriff im Cockpit eines Flydubai-Flugs", []) == []


def test_a_headline_warning_asks_for_a_retry_and_vetoes_nothing() -> None:
    report = ValidationReport()
    report.warn_headline("headline repeats the earlier step")

    assert report.wants_retry and report.ok
    assert report.as_dict()["headline_warnings"] == ["headline repeats the earlier step"]
