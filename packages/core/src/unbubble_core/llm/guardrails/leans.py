"""What the prose claims about an outlet's measured political position.

unbubble never states an outlet's position in its own voice -- the study says
it, with citation (docs/product.md 1.3) -- so a synthesis that misreports the
measurement asserts exactly what the product refuses to assert, in front of a
badge on the same page that a reader can check it against.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from unbubble_core.enums import Language
from unbubble_core.llm.guardrails.outlets import mentions_outlet
from unbubble_core.llm.guardrails.text import SENTENCE_END, normalise
from unbubble_core.llm.schemas import StorySynthesis

#: The placement idiom, per language. A lean word only counts as a *claim about
#: a position* when a placing participle governs it. "eingeordnet" is the
#: German the prompts ask for when unbubble, not a study, placed a title, so a
#: wrong side in that wording is caught like any other.
#:
#: Matching a bare "links" or "rechts" is not an option in German: "Menschenrechte",
#: "Migrationsrecht", "Rechtsstaat" and "das Recht auf Abbruch" all occur in real
#: coverage, and two of those are live story headlines. Same discipline as the
#: region check, which fires only on a negation governing a noun of existence
#: rather than on any negation near a region name.
_LEAN_CLAIM: dict[Language, tuple[str, ...]] = {
    Language.DE: (
        r"(?:als\s+|der\s+)?(?P<side>links|rechts|mitte)\s*-?\s*"
        r"(?:eingestuft\w*|eingeordnet\w*|gemessen\w*|positioniert\w*|verortet\w*"
        r"|zugeordnet\w*)",
    ),
    Language.FR: (
        r"(?:class[ée]\w*|mesur[ée]\w*|situ[ée]\w*|positionn[ée]\w*)"
        r"\s+(?:[àa]u?x?\s+)?(?P<side>gauche|droite|centre)",
    ),
    Language.IT: (
        r"(?:classificat\w*|misurat\w*|collocat\w*|posizionat\w*)"
        r"\s+(?:al|a)\s+(?P<side>sinistra|destra|centro)",
    ),
}

#: Which measured bucket each lean word asserts.
#: The centre words earn their place twice over, and the second reason is the
#: one that matters. They make a wrong "Mitte" claim checkable like any other --
#: and they terminate the preceding claim's window. Without them, "classees a
#: droite comme Blick, tandis que les redactions situees au centre comme SRF et
#: le Tages-Anzeiger ..." let the *droite* claim reach across the contrast and
#: convict SRF and the Tages-Anzeiger of a side the sentence had just placed them
#: correctly on: one real fault in that sentence, two invented ones.
_SIDE_OF_WORD = {
    "links": "left",
    "gauche": "left",
    "sinistra": "left",
    "mitte": "centre",
    "centre": "centre",
    "centro": "centre",
    "rechts": "right",
    "droite": "right",
    "destra": "right",
}

#: How far after the claim an outlet name may sit and still be governed by it.
#: "rechts eingestufte Medien wie die Weltwoche und die NZZ" needs room for a
#: group noun, "wie", and two names.
_LEAN_CLAIM_WINDOW = 170


def misstated_leans(
    prose: str,
    language: Language,
    names: Mapping[str, str],
    leans: Mapping[str, str | None],
) -> list[str]:
    """Outlets the prose files on a side the study did not measure them on.

    The gap this closes is the same one a false blind spot was: the guardrails
    checked *who* was named and never what was claimed about them. Measured on
    a live story, the insight wrote "die als links gemessenen Redaktionen wie SRF
    und RTS sowie die Romandie-Le Temps" about three newsrooms fög puts at 0, -2
    and -6 -- all centre. The prompt had told it `Einstufung: Mitte` for each;
    the model derived a side from the sign of the raw score sitting beside it.

    unbubble never states an outlet's political position in its own voice -- the
    study says it, with citation (docs/product.md 1.3) -- so a synthesis that misreports
    the measurement is asserting exactly what the product refuses to assert, and
    a reader can check it against the badge on the same page.

    An unrated outlet is included: claiming any side for a title fög never
    measured is the same fault in a stronger form.
    """
    # Every claim in the text, in order, so each one's reach can be stopped at the
    # next. Without that a contrasting sentence -- "links gemessene Redaktionen
    # wie X, waehrend rechts eingestufte wie Y ..." -- has the first claim's
    # window swallow Y and reject the sentence for saying exactly the right
    # thing. That is the correct way to write this, so the check must not punish
    # it; the region check needed the same narrowing for the same reason.
    hits = sorted(
        (hit for pattern in _LEAN_CLAIM[language] for hit in re.finditer(pattern, prose, re.I)),
        key=lambda hit: hit.start(),
    )
    offenders: list[str] = []
    for index, hit in enumerate(hits):
        claimed = _SIDE_OF_WORD.get(hit.group("side").lower())
        if claimed is None:
            continue
        stop = hits[index + 1].start() if index + 1 < len(hits) else len(prose)
        # ... and at the end of the sentence. A claim does not reach past a
        # full stop: "der rechts gemessenen NZZ. In der Deutschschweiz geben
        # SRF News, Blick und Watson ..." filed three centre titles as
        # rechts on 2026-08-28 because the 170-character window ran on into
        # the next sentence, and the stripper -- which works by sentence --
        # then found nothing to remove. Abbreviations ("z.B.") are followed
        # by a lowercase letter and do not end a sentence here, which is the
        # same rule `SENTENCE_END` applies when the stripper splits.
        sentence_end = re.search(r"[.!?](?=\s+[A-ZÀ-Ý«\"]|\s*$)", prose[hit.end() :])
        if sentence_end is not None:
            stop = min(stop, hit.end() + sentence_end.end())
        window = normalise(prose[hit.end() : min(stop, hit.end() + _LEAN_CLAIM_WINDOW)])
        for slug, name in names.items():
            if not mentions_outlet(window, slug, name):
                continue
            # An outlet with no measurement on record is skipped, not
            # flagged: absent is not the same as unrated, and older input
            # snapshots predate this field entirely.
            measured = leans.get(slug)
            if measured is not None and measured != claimed:
                # Not "where fög measures it": the position may be unbubble's
                # own classification, and this text is shown to the model on
                # its retry, which would then repeat the claim.
                offenders.append(
                    f"calls {name!r} {hit.group('side')} where its <position> is {measured}"
                )
    return sorted(set(offenders))


def _drop_offending_sentences(
    prose: str,
    language: Language,
    names: Mapping[str, str],
    leans: Mapping[str, str | None],
) -> str:
    """The prose minus every sentence that misstates an outlet's measured side."""
    if not prose or not misstated_leans(prose, language, names, leans):
        return prose
    kept = [
        sentence
        for sentence in SENTENCE_END.split(prose)
        if not misstated_leans(sentence, language, names, leans)
    ]
    return " ".join(part.strip() for part in kept if part.strip())


def strip_lean_claims(
    synthesis: StorySynthesis,
    *,
    language: Language,
    covering_outlets: Mapping[str, str],
    outlet_leans: Mapping[str, str | None],
) -> StorySynthesis:
    """The synthesis with every misstated-lean sentence removed.

    Used after the one retry, when the misstated lean is the *only* thing still
    wrong. Measured on Qwen over 1,423 syntheses (25-27 Aug 2026), that single
    check accounted for 13% of German, 15% of French and 19% of Italian rows
    being rejected -- each rejection costing a second 8,000-token call and,
    after three, leaving a published story with no synthesis at all.

    Removing the sentence rather than the synthesis keeps the rule intact:
    unbubble never states a side the study did not measure (docs/product.md 1.3), and
    after this the text does not. What is lost is one comparative sentence; what
    was lost before was the whole page. The same trade the insight quality bar
    already makes, applied to the one remaining hard failure the model cannot
    reliably get right.
    """

    def clean(text: str) -> str:
        return _drop_offending_sentences(text, language, covering_outlets, outlet_leans)

    return synthesis.model_copy(
        update={
            "insight": clean(synthesis.insight),
            "shared_facts": clean(synthesis.shared_facts),
            "blind_spots": clean(synthesis.blind_spots),
            "perspectives": [
                p.model_copy(update={"text": clean(p.text)}) for p in synthesis.perspectives
            ],
        }
    )
