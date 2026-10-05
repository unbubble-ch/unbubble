"""A follow-up's headline must name its own step (docs/decisions/0032).

Every article on a later step of a subject recaps the first one, so a writer
naming the story from its articles named the first step again, and the
front page showed the two headlines side by side under one subject name.
The writer is shown the earlier headlines; these checks catch what the
prompt alone did not: on the production copy of 2026-10-05, «Neue Details
zum Flydubai-Copiloten» came back twice with the rule against it in the
prompt. A miss is a weak headline, not a false one, so it asks for one more
attempt and never vetoes the synthesis.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from unbubble_core.llm.guardrails import text

#: Openings that name no step at all, in the three languages a headline is
#: written in. Matched at the start, where a headline commits to its subject.
VAGUE = re.compile(
    r"^(?:neue|weitere)\s+(?:details|einzelheiten|entwicklungen|erkenntnisse|informationen)\b"
    r"|^(?:nouveaux|nouvelles|autres)\s+(?:détails|développements|révélations|informations|éléments)\b"
    r"|^(?:nuovi|ulteriori|altri)\s+(?:dettagli|sviluppi|elementi)\b"
    r"|^(?:nuove|ulteriori)\s+(?:informazioni|rivelazioni)\b",
    re.IGNORECASE,
)
#: Share of the shorter headline's words (over two letters) that the two
#: share, from which a new headline reads as the earlier one again. Measured
#: on the published German headlines of the 28 follow-up stories on the
#: production copy of 2026-10-05: the four repeats a reader could not tell
#: apart scored 0.80 to 0.88 (the two Tennessee «… löst Debatte über
#: Todesstrafe aus», the two Flydubai «Angriff im Cockpit …», Cornell, and
#: Parmelin «Nachfolge … Nachfolge»), and the closest headline that does name
#: a new step («Flydubai-Copilot soll Anschlag … geplant haben» against
#: «… attackiert Piloten …») scored 0.78.
SAME_HEADLINE = 0.8


def _words(headline: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.normalise(headline)) if len(w) > 2}


def headline_problems(headline: str, earlier: Iterable[str]) -> list[str]:
    """Why a follow-up's headline does not name its own step, empty when it does."""
    problems: list[str] = []
    stripped = headline.strip()
    if VAGUE.match(stripped):
        problems.append(
            f"headline {stripped!r} says only that there is news; name the new decision, "
            "finding or development itself"
        )
    mine = _words(stripped)
    for before in earlier:
        theirs = _words(before)
        if not mine or not theirs:
            continue
        shared = len(mine & theirs) / min(len(mine), len(theirs))
        if shared >= SAME_HEADLINE:
            problems.append(
                f"headline repeats the earlier step {before!r}; name what this story "
                "reports that the earlier one did not"
            )
            break
    return problems


__all__ = ["SAME_HEADLINE", "VAGUE", "headline_problems"]
