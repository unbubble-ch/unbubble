"""What the Stage 1 schema refuses, and what that refusal costs.

Every bound here is a veto over a whole article extraction: the model gets one
retry with the validation error fed back, and then the article is dead-lettered
with no `key_claims`, no `diction`, no gists. So a bound has to be set where a
correct answer is comfortably inside it, not where a tidy answer would sit.
"""

import pytest
from pydantic import ValidationError

from unbubble_core.llm.schemas import ArticleExtraction

_LINE = {"de": "Der Bundesrat nimmt die Vorlage an.", "fr": "Le Conseil", "it": "Il Consiglio"}


def _extraction(**overrides: object) -> ArticleExtraction:
    """A minimal valid extraction, so each test varies exactly one field."""
    base: dict[str, object] = {
        "key_claims": ["Der Bundesrat hat die Vorlage angenommen."],
        "frame": "costs",
        "tone": "measured",
        "is_opinion": False,
        "gists": _LINE,
        "headlines": _LINE,
    }
    return ArticleExtraction.model_validate(base | overrides)


def test_diction_accepts_the_length_the_model_actually_writes() -> None:
    """The regression, stated as the number that caused it.

    Across 1946 extractions before the 2026-09-10 provider switch, `diction`
    averaged 184-198 characters against a 200-character cap -- the model wrote
    to the edge every time and the previous one happened to stop there. The
    official DeepSeek Flash API does not, and each overflow cost the entire
    extraction: 1661 failures in 31 hours, 58% of Stage 1, none of them visible
    as anything but a falling success rate.
    """
    assert _extraction(diction="x" * 320).diction == "x" * 320


def test_diction_is_still_bounded() -> None:
    """The cap exists because this is one line of evidence feeding an insight.

    Raising it was about where the tripwire sat, not about removing it: an
    unbounded field lets one pathological response carry a paragraph into a
    prompt that budgets a sentence for it.
    """
    with pytest.raises(ValidationError):
        _extraction(diction="x" * 401)


def test_an_absent_diction_is_not_a_failure() -> None:
    """It is evidence, not a required finding.

    An article whose register says nothing interesting should return nothing
    rather than invent a sentence -- the same permission `omissions` needed
    before it stopped repeating one specimen answer across every article.
    """
    assert _extraction().diction == ""
