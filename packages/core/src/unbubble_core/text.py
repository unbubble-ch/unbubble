"""Which of DE / FR / IT is this text written in?

Filed under `text` rather than `llm` because nothing here involves a model.
It is a frequency count over function words, it is used by the headline rules
as much as by the synthesis guardrails, and sitting inside the LLM package
implied a dependency it does not have.

Deliberately tiny: function-word frequency over the three languages unbubble
serves. No dependency, no model, and it only has to separate three languages
that differ sharply in their commonest words.

It exists because a synthesis can declare ``language: "it"`` and be written in
German. Apertus did exactly that -- an Italian synthesis of a Grisons fire came
back with the headline "Grossbrand in einem Restaurant in Thusis". The
structured field said `it`, so every field-level check passed. This is the
"French article got German summary" failure docs/ARCHITECTURE.md 5 wants caught by
construction.
"""

import re
from collections import Counter

from unbubble_core.enums import Language

__all__ = [
    "detect",
    "score",
]

#: Function words that are common in one of the three languages and rare in the
#: other two. Content words are useless here -- Swiss news shares proper nouns
#: across all three languages by definition.
MARKERS: dict[Language, frozenset[str]] = {
    Language.DE: frozenset(
        [
            "der",
            "die",
            "das",
            "den",
            "dem",
            "des",
            "ein",
            "eine",
            "einer",
            "und",
            "oder",
            "aber",
            "ist",
            "sind",
            "war",
            "waren",
            "wird",
            "werden",
            "wurde",
            "wurden",
            "hat",
            "haben",
            "hatte",
            "nicht",
            "auch",
            "noch",
            "schon",
            "nach",
            "vor",
            "bei",
            "mit",
            "von",
            "zum",
            "zur",
            "für",
            "auf",
            "aus",
            "über",
            "unter",
            "gegen",
            "sich",
            "dass",
            "weil",
            "sowie",
            "beim",
            "ihre",
            "seine",
            "diese",
            "dieser",
            "jedoch",
            "zwei",
            "drei",
            "alle",
            "mehr",
        ]
    ),
    Language.FR: frozenset(
        [
            "le",
            "la",
            "les",
            "des",
            "du",
            "un",
            "une",
            "et",
            "ou",
            "mais",
            "est",
            "sont",
            "était",
            "étaient",
            "sera",
            "seront",
            "a",
            "ont",
            "avait",
            "pas",
            "aussi",
            "encore",
            "déjà",
            "après",
            "avant",
            "chez",
            "avec",
            "de",
            "pour",
            "sur",
            "par",
            "sous",
            "contre",
            "se",
            "que",
            "qui",
            "dont",
            "ainsi",
            "leur",
            "leurs",
            "cette",
            "ces",
            "plus",
            "deux",
            "trois",
            "tous",
            "n'est",
            "c'est",
            "d'un",
            "d'une",
            "l'a",
        ]
    ),
    Language.IT: frozenset(
        [
            "il",
            "lo",
            "la",
            "gli",
            "le",
            "un",
            "uno",
            "una",
            "dei",
            "delle",
            "degli",
            "e",
            "o",
            "ma",
            "è",
            "sono",
            "era",
            "erano",
            "sarà",
            "saranno",
            "ha",
            "hanno",
            "aveva",
            "non",
            "anche",
            "ancora",
            "già",
            "dopo",
            "prima",
            "presso",
            "con",
            "di",
            "per",
            "su",
            "da",
            "sotto",
            "contro",
            "si",
            "che",
            "chi",
            "cui",
            "così",
            "loro",
            "questa",
            "queste",
            "più",
            "due",
            "tre",
            "tutti",
            "nel",
            "nella",
            "alla",
        ]
    ),
}

_WORD = re.compile(r"[a-zà-öø-ÿ']+", re.I)

#: How much the best language must beat the runner-up before we act on it.
#: Short text is genuinely ambiguous, and a false accusation would reject a
#: perfectly good synthesis.
MIN_MARGIN = 2


def score(text: str) -> dict[Language, int]:
    words = Counter(word.casefold() for word in _WORD.findall(text))
    return {
        language: sum(words[marker] for marker in markers) for language, markers in MARKERS.items()
    }


def detect(text: str) -> Language | None:
    """The language, or None when the evidence is too thin to be sure."""
    scores = score(text)
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    best, runner_up = ranked[0], ranked[1]
    if best[1] < MIN_MARGIN or best[1] - runner_up[1] < MIN_MARGIN:
        return None
    return best[0]
