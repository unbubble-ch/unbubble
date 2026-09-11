"""Whether a "nobody in that language region covered this" claim is true.

The claim this section exists to make is also the one the model gets wrong most
often, and it is the only claim on the page a reader can disprove by looking
three paragraphs up: a synthesis said "keine Berichterstattung aus der
Romandie" while RTS Info sat in the Perspektiven section above it, covering the
story in French. Everything here is deliberately conservative, because a false
positive throws away a correct synthesis while a miss costs a reviewer a moment
(docs/ARCHITECTURE.md 7.4).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from unbubble_core.enums import Language

#: How a language region gets named in prose, keyed by the region and then by
#: the *output* language of the synthesis. Deliberately generous with
#: synonyms: this check only ever fires on a false "zero coverage" claim, so a
#: missed synonym costs nothing and an over-eager match only sends one more
#: synthesis to human review.
REGION_MENTIONS: dict[str, dict[Language, tuple[str, ...]]] = {
    "de": {
        Language.DE: ("deutschschweiz", "deutschsprachige schweiz", "deutschsprachigen schweiz"),
        Language.FR: ("suisse alemanique", "suisse alémanique", "presse alemanique"),
        Language.IT: ("svizzera tedesca", "stampa di lingua tedesca"),
    },
    "fr": {
        Language.DE: (
            "romandie",
            "westschweiz",
            "welschschweiz",
            "französischsprachige schweiz",
            "franzoesischsprachige schweiz",
        ),
        Language.FR: ("romandie", "suisse romande", "presse romande"),
        Language.IT: ("romandia", "svizzera romanda", "svizzera francese"),
    },
    "it": {
        Language.DE: (
            "tessin",
            "svizzera italiana",
            "italienischsprachige schweiz",
            "italienischsprachigen schweiz",
        ),
        Language.FR: ("tessin", "suisse italienne", "svizzera italiana"),
        Language.IT: ("ticino", "svizzera italiana", "stampa di lingua italiana"),
    },
}

#: Negation cues near a region mention. A whole-word search within a character
#: window, not a parser -- this catches both "keine Berichterstattung aus der
#: Romandie" and "aus der Romandie liegt keine Berichterstattung vor" without
#: needing to parse the sentence.
_NEGATION_MARKERS: dict[Language, tuple[str, ...]] = {
    Language.DE: ("keine", "kein", "keiner", "keinerlei", "nichts"),
    Language.FR: ("aucune", "aucun", "pas de", "sans"),
    Language.IT: ("nessuna", "nessun", "nessuno", "priva di", "priva"),
}

#: The noun a negation has to be governing for this to be a coverage claim at
#: all. Without this, any negation anywhere near a region name counted --
#: including "no newsroom gives cost estimates", which is a statement about
#: content, not about whether a region reported.
#:
#: Nouns of *existence* only. "Redaktion" and its siblings are deliberately
#: absent: "keine Redaktion nennt die Kosten" is a claim about what was
#: written, and including the word made that sentence indistinguishable from
#: "keine Berichterstattung aus der Romandie". The cost is a known miss --
#: "keine Redaktion aus der Romandie hat berichtet" slips through -- taken
#: knowingly, because every synthesis is human-approved before publication and
#: a missed case costs a reviewer a moment while a false positive throws away
#: a correct synthesis.
_COVERAGE_NOUNS: dict[Language, tuple[str, ...]] = {
    Language.DE: ("berichterstattung", "artikel", "beitrag", "beiträge", "quellen"),
    Language.FR: ("couverture", "article", "articles", "sources"),
    Language.IT: ("copertura", "articolo", "articoli", "fonti"),
}

#: Words for "region" itself. A negation governing one of these is the
#: *universal* construction -- "keine Sprachregion ist ohne Berichterstattung",
#: "aucune région ne manque de couverture" -- which asserts the exact opposite
#: of a blind spot. The first version of this check fired on both of those and
#: rejected two of three otherwise-perfect syntheses, which is worse than not
#: checking: a guardrail that punishes the most accurate phrasing available
#: teaches you to ignore it.
_REGION_NOUNS: dict[Language, tuple[str, ...]] = {
    Language.DE: ("sprachregion", "sprachregionen", "region", "regionen"),
    Language.FR: ("region", "région", "regions", "régions"),
    Language.IT: ("regione", "regioni"),
}

#: How far the region name may sit from the negated coverage noun. Tight: the
#: claim has to be about *this* region, and a whole clause in between usually
#: means it is not.
_NEGATION_WINDOW = 60

#: How far after a negation its governed noun may sit ("keine Berichterstattung",
#: "aucune couverture", but also "keine einzige Redaktion").
_GOVERNS_WINDOW = 24


def claims_zero_coverage(prose: str, language: Language, region: str) -> bool:
    """Whether the prose asserts *no* coverage from a region, in this language.

    Deliberately conservative. It fires only on a negation that governs a
    coverage noun and sits beside the region's name -- not on any negation in
    the neighbourhood. The prompt carries the same rule, and every synthesis is
    human-approved before publication (docs/ARCHITECTURE.md 7.4), so a missed case costs a
    reviewer's attention while a false positive costs a correct synthesis.
    """
    negations = _NEGATION_MARKERS[language]
    coverage = _COVERAGE_NOUNS[language]
    regions = _REGION_NOUNS[language]

    for mention in REGION_MENTIONS[region][language]:
        for hit in re.finditer(rf"(?<!\w){re.escape(mention)}(?!\w)", prose):
            start = max(0, hit.start() - _NEGATION_WINDOW)
            end = min(len(prose), hit.end() + _NEGATION_WINDOW)
            window = prose[start:end]

            for marker in negations:
                for negation in re.finditer(rf"(?<!\w){re.escape(marker)}(?!\w)", window):
                    governed = window[negation.end() : negation.end() + _GOVERNS_WINDOW]
                    # "keine Sprachregion ..." quantifies over regions; it is
                    # not a claim that this region went silent.
                    if any(re.search(rf"(?<!\w){noun}(?!\w)", governed) for noun in regions):
                        continue
                    if any(re.search(rf"(?<!\w){noun}(?!\w)", governed) for noun in coverage):
                        return True
    return False


def false_blind_spots(
    normalised_prose: str, language: Language, covered_languages: Iterable[str]
) -> list[str]:
    """Regions the prose calls silent that the story's own coverage contradicts.

    ``covered_languages`` comes from ``story.language_coverage`` -- who actually
    filed -- rather than from the model's reading of its own input, because
    inference from the extracts is what produced the false claim in the first
    place.
    """
    return [
        f"blind_spots claims no coverage from {region!r}, "
        f"which the story's own language coverage contradicts"
        for region in sorted(set(covered_languages) & set(REGION_MENTIONS))
        if claims_zero_coverage(normalised_prose, language, region)
    ]
