"""Mechanical guardrails on generated syntheses (CLAUDE.md 7.3).

These checks are deliberately *not* LLM-judged. They are cheap, deterministic
assertions about the relationship between the model's output and the input
extracts. A story page must never depend on the hardest LLM call succeeding:
two failures and the story publishes from extracts only, with the synthesis
flagged for review.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from unbubble_core.enums import Language
from unbubble_core.llm.langid import detect
from unbubble_core.llm.schemas import StorySynthesis


@dataclass(slots=True)
class ValidationReport:
    ok: bool = True
    errors: list[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.ok = False
        self.errors.append(message)

    def as_dict(self) -> dict[str, object]:
        return {"ok": self.ok, "errors": list(self.errors)}


def _normalise(text: str) -> str:
    """Fold case, whitespace and typographic quotes for substring matching."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = re.sub(r"[‘’‚‛′']", "'", folded)
    folded = re.sub(r"[“”„‟″«»\"]", '"', folded)
    return re.sub(r"\s+", " ", folded).strip()


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


#: Outlet names that are also ordinary words, so finding them in prose proves
#: nothing. "Blick" is German for glance and "Watson" is a surname; German
#: capitalises every noun, so capitalisation does not disambiguate either.
#: Excluded from the prose check rather than pretended about.
AMBIGUOUS_OUTLET_NAMES = frozenset({"blick", "watson", "le temps"})

#: How a language region gets named in prose, keyed by the region and then by
#: the *output* language of the synthesis. Deliberately generous with
#: synonyms: this check only ever fires on a false "zero coverage" claim, so a
#: missed synonym costs nothing and an over-eager match only sends one more
#: synthesis to human review.
_REGION_MENTIONS: dict[str, dict[Language, tuple[str, ...]]] = {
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

#: How far a negation may sit from the region mention and still count as
#: describing it. Wide enough to span "liegt keine Berichterstattung aus der
#: Romandie vor", tight enough that an unrelated negation two sentences away
#: does not trigger it.
_NEGATION_WINDOW = 80


def _claims_zero_coverage(prose: str, language: Language, region: str) -> bool:
    """Whether the prose asserts *no* coverage from a region, in this language."""
    for mention in _REGION_MENTIONS[region].get(language, ()):
        for match in re.finditer(rf"(?<!\w){re.escape(mention)}(?!\w)", prose):
            start = max(0, match.start() - _NEGATION_WINDOW)
            end = min(len(prose), match.end() + _NEGATION_WINDOW)
            window = prose[start:end]
            markers = _NEGATION_MARKERS[language]
            if any(re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", window) for marker in markers):
                return True
    return False


def validate_synthesis(
    synthesis: StorySynthesis,
    *,
    requested_language: Language,
    sources: Mapping[str, str],
    foreign_outlet_names: Iterable[str] = (),
    covered_languages: Iterable[str] = (),
    quote_max_words: int = 25,
) -> ValidationReport:
    """Check a Stage 2 output against its own inputs.

    ``foreign_outlet_names`` are outlets that exist in the world but not in
    this story. They must not appear in the prose: a sentence naming NZZ in a
    story NZZ never covered is false, and checking only the ``outlet_slug``
    fields misses it entirely. That gap was real -- the model copied an example
    sentence out of the prompt, naming two uninvolved outlets, and the
    slug-only check passed it.

    ``sources`` maps outlet slug to that outlet's Stage 1 extract -- claims and
    quotes, not full articles. Keyed by outlet on purpose: a quote has to be
    found in the extract of the outlet it is attributed to. Checking against
    the pooled text of every source lets the model move a real sentence from
    one newsroom to another, which reads as authoritative and is false. Apertus
    did exactly that on the first live run: it attributed an RTS quote, in
    French, to SRF.

    ``covered_languages`` are the language codes ('de'/'fr'/'it') with at least
    one genuinely covering article, from ``story.language_coverage`` -- not the
    model's opinion of its own input. A synthesis claiming "keine
    Berichterstattung aus der Romandie" while RTS Info sits three paragraphs
    above it in the Perspektiven section is a false statement about who
    covered a story, the same failure mode the outlet-name and quote checks
    above exist for, applied to regions instead of newsrooms.
    """
    report = ValidationReport()
    known_outlet_slugs = set(sources)
    normalised_sources = {slug: _normalise(text) for slug, text in sources.items()}

    if synthesis.language != requested_language:
        report.fail(f"output language {synthesis.language!r} != requested {requested_language!r}")

    # And the text must actually be in that language. The declared field is not
    # evidence: an Italian synthesis came back headlined "Grossbrand in einem
    # Restaurant in Thusis" with `language: "it"` set correctly, so every
    # field-level check passed. This is the "French article got German summary"
    # failure CLAUDE.md 5 wants caught by construction.
    body = " \n ".join(
        [synthesis.headline, synthesis.shared_facts, synthesis.blind_spots]
        + [paragraph.text for paragraph in synthesis.perspectives]
    )
    detected = detect(body)
    if detected is not None and detected != requested_language:
        report.fail(f"text is written in {detected.value!r}, not {requested_language.value!r}")
    elif detect(synthesis.headline) not in (None, requested_language):
        # Quotes stay in their original language by design, so only the headline
        # is checked on its own: it is the one line that must be the reader's.
        report.fail(f"headline is not in {requested_language.value!r}")

    # 1. Every outlet named in the output must exist in the input extracts.
    #    A hallucinated "Blick schreibt..." is the worst possible failure.
    named = {p.outlet_slug for p in synthesis.perspectives}
    for claim in synthesis.claims:
        named.update(claim.outlet_slugs)
        if claim.quote_outlet_slug:
            named.add(claim.quote_outlet_slug)
    # Models sometimes render an absent optional as the *string* "null" rather
    # than the JSON literal. That is a formatting artefact, not a claim about a
    # newsroom that does not exist, so it is dropped rather than reported.
    named -= {"null", "none", "nil", ""}
    for slug in sorted(named - known_outlet_slugs):
        report.fail(f"unknown outlet referenced: {slug!r}")

    # 2. Quotes: short, and actually present in the sources.
    quotes = [(p.outlet_slug, p.quote) for p in synthesis.perspectives if p.quote]
    quotes += [(c.quote_outlet_slug or "?", c.quote) for c in synthesis.claims if c.quote]
    for slug, quote in quotes:
        assert quote is not None  # narrowed by the comprehensions above
        if word_count(quote) > quote_max_words:
            report.fail(f"quote from {slug!r} exceeds {quote_max_words} words")
        needle = _normalise(quote).strip("\"' ")
        haystack = normalised_sources.get(slug)
        if haystack is None:
            continue  # already reported as an unknown outlet above
        if needle not in haystack:
            found_in = [other for other, text in normalised_sources.items() if needle in text]
            if found_in:
                report.fail(f"quote attributed to {slug!r} actually belongs to {found_in[0]!r}")
            else:
                report.fail(f"quote from {slug!r} not found in its own extract")

    # 3. One quote per newsroom at most.
    seen: set[str] = set()
    for slug, _ in quotes:
        if slug in seen:
            report.fail(f"more than one quote attributed to {slug!r}")
        seen.add(slug)

    # 4. Outlets named in the prose, not just in the slug fields.
    prose = " \n ".join(
        [synthesis.shared_facts, synthesis.blind_spots]
        + [p.text for p in synthesis.perspectives]
        + [c.claim for c in synthesis.claims]
    )
    normalised_prose = _normalise(prose)
    for name in foreign_outlet_names:
        needle = _normalise(name)
        if not needle or needle in AMBIGUOUS_OUTLET_NAMES:
            continue
        if re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", normalised_prose):
            report.fail(f"names {name!r}, which did not cover this story")

    # 5. The blind-spots section is what makes this unbubble and not a summary.
    if not synthesis.blind_spots.strip():
        report.fail("blind_spots section is empty")

    # 6. A blind spot must be true. The blind-spots text is already known to be
    #    in ``requested_language`` by this point, or the language check above
    #    already failed the synthesis -- so that is the language its region
    #    mentions are checked against.
    for region in sorted(set(covered_languages) & set(_REGION_MENTIONS)):
        if _claims_zero_coverage(normalised_prose, requested_language, region):
            report.fail(
                f"blind_spots claims no coverage from {region!r}, "
                f"which the story's own language coverage contradicts"
            )

    return report
