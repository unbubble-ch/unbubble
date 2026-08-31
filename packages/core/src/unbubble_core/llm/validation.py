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
from unbubble_core.llm.schemas import StorySynthesis, repeated_sentences

#: The buckets a validation report can fail into, in the order they matter: a
#: hard error vetoes the document, the others clear one field. Shared between
#: the pipeline's quality report and the methodology page's live guardrail
#: table, so the two can never quietly disagree about what a "failure" is.
BUCKETS = ("errors", "insight_errors", "insight_warnings", "blind_spot_errors")

#: Quoted literals (outlet slugs, language codes) are what make otherwise-
#: identical guardrail messages look like hundreds of one-offs.
_LITERAL = re.compile(r"'[^']*'")


def shape_of(message: str) -> str:
    """ "quote from 'srf-news' not found..." -> "quote from X not found..."."""
    return _LITERAL.sub("X", message)


@dataclass(slots=True)
class ValidationReport:
    """The verdict, split by what a failure actually costs.

    ``errors`` are claims that would be false if published -- a hallucinated
    outlet, a moved quote, a language region wrongly called silent. Those veto
    the whole synthesis, because a document containing a lie cannot be part-way
    published.

    ``insight_errors`` disqualify the insight itself without touching the rest.
    Only one thing lands here: a quotation mark, because a quote in that field
    carries no slug and nothing can check who said it. Clearing the field
    removes the risk, and vetoing the whole synthesis for it would throw away
    perfectly good perspectives, shared facts and blind spots -- the page falls
    back to the shared-facts section, exactly as it did before the field
    existed.

    ``blind_spot_errors`` work the same way for the "Was fehlt" section. A claim
    that a region went silent when it did not is false, but the falsehood is
    confined to that one sentence, and this is by far the most common failure
    the model produces. Rejecting the document for it meant the reader lost the
    insight, the shared facts and every perspective as well, and was served a
    stale synthesis from before the insight existed. Clearing the section
    removes the false claim completely and keeps everything that was right.

    ``insight_warnings`` are weaknesses, not faults. An insight that names no
    newsrooms is unverifiable by a reader and worth one more attempt, so a
    warning triggers the retry -- but it is not false, and deleting it left the
    page with no analysis at all, which is a worse answer to "what does the
    coverage look like" than a general one. On a wire-service poll story where
    every newsroom reports the same figures, "all of them report the numbers
    and each leaves something out" is the honest finding, and the model refuses
    to name names for it however hard it is pushed. So: try again, then publish
    what came back and leave the shortfall on the record for the reviewer.
    """

    ok: bool = True
    errors: list[str] = field(default_factory=list)
    insight_errors: list[str] = field(default_factory=list)
    insight_warnings: list[str] = field(default_factory=list)
    blind_spot_errors: list[str] = field(default_factory=list)
    quote_errors: list[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.ok = False
        self.errors.append(message)

    def fail_insight(self, message: str) -> None:
        self.insight_errors.append(message)

    def warn_insight(self, message: str) -> None:
        self.insight_warnings.append(message)

    def fail_blind_spots(self, message: str) -> None:
        self.blind_spot_errors.append(message)

    def fail_quote(self, message: str) -> None:
        """A quote that cannot be verified is removed, not a reason to bin the
        document.

        Attributing words to a newsroom that never wrote them is the worst
        failure this product can commit (CLAUDE.md 7.3), so an unverifiable
        quote must never be published -- but *deleting* it makes the document
        true again, and the framing paragraph around it is untouched. Vetoing
        instead threw away a whole trilingual synthesis over one misattributed
        sentence, and by the quality report that was 265 of 688 guardrail
        failures: the single largest cause, in four shapes that read as
        unrelated.

        A quote is a garnish here, not the argument. CLAUDE.md 7.2 allows "max
        one attributed quote" per newsroom -- allows, not requires.
        """
        self.quote_errors.append(message)

    @property
    def drop_insight(self) -> bool:
        return bool(self.insight_errors)

    @property
    def drop_blind_spots(self) -> bool:
        return bool(self.blind_spot_errors)

    @property
    def drop_quotes(self) -> bool:
        return bool(self.quote_errors)

    @property
    def wants_retry(self) -> bool:
        """Whether a second attempt is worth its price.

        Deliberately excludes `quote_errors`. Routing quote failures out of the
        hard-veto bucket also put them here, and the retry rate went from 30% to
        100% of quote-affected syntheses overnight -- roughly doubling Stage 2
        spend to buy another attempt at a decoration. A quote is a garnish
        (CLAUDE.md 7.2 allows one, it does not require one) and the fallback is
        simply to publish without it, so paying a full second call for it is the
        wrong trade. Every other bucket touches a section a reader actually
        reads, which is worth one retry.
        """
        return (
            not self.ok
            or bool(self.insight_errors)
            or bool(self.insight_warnings)
            or bool(self.blind_spot_errors)
        )

    def total_failures(self) -> int:
        return (
            len(self.errors)
            + len(self.insight_errors)
            + len(self.insight_warnings)
            + len(self.blind_spot_errors)
            + len(self.quote_errors)
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "insight_errors": list(self.insight_errors),
            "insight_warnings": list(self.insight_warnings),
            "blind_spot_errors": list(self.blind_spot_errors),
            "quote_errors": list(self.quote_errors),
        }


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
AMBIGUOUS_OUTLET_NAMES = frozenset({"blick", "watson", "le temps", "republik"})
#: `republik` joined the list on measurement rather than on principle: checking
#: 2389 headlines for outlet names, the single commonest "hit" was "Ebola-Ausbruch
#: in der Demokratischen Republik Kongo". A country is not a masthead.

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


#: Words that carry no identity on their own, so a bare match on one proves
#: nothing about which outlet was meant. "News" would otherwise let any
#: sentence containing the word count as naming SRF News, RTS Info and RSI News
#: all at once.
_GENERIC_NAME_WORDS = frozenset(
    {"news", "info", "zeitung", "neue", "der", "die", "das", "le", "la", "il", "lo", "the"}
)


def _mentions_outlet(normalised_text: str, slug: str, name: str) -> bool:
    """Whether the text names this outlet, allowing the natural short forms.

    Requiring the exact display name looked right and was wrong: a model
    writing good German says "Weltwoche", not "Die Weltwoche", and good Italian
    says "RSI", not "RSI News". Both are unambiguous to a reader, so rejecting
    them would have bought nothing except stilted prose. Accepting the slug too
    covers the case where the model reaches for the form readers actually use,
    like NZZ.

    Deliberately lenient: every alias only ever *grants* credit, so a false
    match costs one insight that named fewer newsrooms than we wanted, while a
    false miss costs a correct synthesis.
    """
    aliases = {_normalise(name), _normalise(slug), _normalise(slug.replace("-", " "))}
    # Slug segments carry the short forms readers and models actually write:
    # "srf-news" gives SRF, "rts-info" gives RTS, "rsi-news" gives RSI. Without
    # these, an insight reading "SRF und RTS berichten ..." was scored as
    # naming nobody and thrown away -- the check demanding names while refusing
    # to recognise the ones a fluent writer uses.
    aliases.update(
        part
        for part in _normalise(slug).split("-")
        if len(part) >= 3 and part not in _GENERIC_NAME_WORDS
    )
    aliases.update(
        word
        for word in _normalise(name).split()
        if len(word) >= 4 and word not in _GENERIC_NAME_WORDS
    )
    return any(
        alias and re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalised_text)
        for alias in aliases
    )


#: The measurement idiom, per language. A lean word only counts as a *claim about
#: a measurement* when a measuring participle governs it.
#:
#: Matching a bare "links" or "rechts" is not an option in German: "Menschenrechte",
#: "Migrationsrecht", "Rechtsstaat" and "das Recht auf Abbruch" all occur in real
#: coverage, and two of those are live story headlines. Same discipline as
#: `_claims_zero_coverage`, which fires only on a negation governing a noun of
#: existence rather than on any negation near a region name.
_LEAN_CLAIM: dict[Language, tuple[str, ...]] = {
    Language.DE: (
        r"(?:als\s+|der\s+)?(?P<side>links|rechts|mitte)\s*-?\s*"
        r"(?:eingestuft\w*|gemessen\w*|positioniert\w*|verortet\w*|zugeordnet\w*)",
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


def _misstated_leans(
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
    study says it, with citation (CLAUDE.md 1.3) -- so a synthesis that misreports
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
        if claimed is not None:
            stop = hits[index + 1].start() if index + 1 < len(hits) else len(prose)
            # ... and at the end of the sentence. A claim does not reach past a
            # full stop: "der rechts gemessenen NZZ. In der Deutschschweiz geben
            # SRF News, Blick und Watson ..." filed three centre titles as
            # rechts on 2026-08-28 because the 170-character window ran on into
            # the next sentence, and the stripper -- which works by sentence --
            # then found nothing to remove. Abbreviations ("z.B.") are followed
            # by a lowercase letter and do not end a sentence here.
            sentence_end = re.search(r"[.!?](?=\s+[A-ZÀ-Ý«\"]|\s*$)", prose[hit.end() :])
            if sentence_end is not None:
                stop = min(stop, hit.end() + sentence_end.end())
            window = _normalise(prose[hit.end() : min(stop, hit.end() + _LEAN_CLAIM_WINDOW)])
            for slug, name in names.items():
                if not _mentions_outlet(window, slug, name):
                    continue
                # An outlet with no measurement on record is skipped, not
                # flagged: absent is not the same as unrated, and older input
                # snapshots predate this field entirely.
                measured = leans.get(slug)
                if measured is not None and measured != claimed:
                    offenders.append(
                        f"calls {name!r} {hit.group('side')} where fög measures it {measured}"
                    )
    return sorted(set(offenders))


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _drop_offending_sentences(
    prose: str,
    language: Language,
    names: Mapping[str, str],
    leans: Mapping[str, str | None],
) -> str:
    """The prose minus every sentence that misstates an outlet's measured side."""
    if not prose or not _misstated_leans(prose, language, names, leans):
        return prose
    kept = [
        sentence
        for sentence in _SENTENCE_END.split(prose)
        if not _misstated_leans(sentence, language, names, leans)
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
    unbubble never states a side the study did not measure (CLAUDE.md 1.3), and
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


def only_lean_failures(report: ValidationReport) -> bool:
    """True when every hard failure is a misstated-lean claim."""
    return bool(report.errors) and all(e.startswith("calls ") for e in report.errors)


def _claims_zero_coverage(prose: str, language: Language, region: str) -> bool:
    """Whether the prose asserts *no* coverage from a region, in this language.

    Deliberately conservative. It fires only on a negation that governs a
    coverage noun and sits beside the region's name -- not on any negation in
    the neighbourhood. The prompt carries the same rule, and every synthesis is
    human-approved before publication (CLAUDE.md 7.4), so a missed case costs a
    reviewer's attention while a false positive costs a correct synthesis.
    """
    negations = _NEGATION_MARKERS[language]
    coverage = _COVERAGE_NOUNS[language]
    regions = _REGION_NOUNS[language]

    for mention in _REGION_MENTIONS[region][language]:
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


#: A bracketed field name the model failed to fill -- `[Datum]`, `[Date]`,
#: `[NAME]`, `[xx.xx.xxxx]`. Bounded to one short token so ordinary editorial
#: brackets ("[sic]" is excluded by name, an inserted clarification is usually
#: several words) are not swept up with it.
_PLACEHOLDER = re.compile(r"\[(?!sic\b)[A-Za-z][A-Za-zÀ-ÿ.]{1,18}\]")


def validate_synthesis(
    synthesis: StorySynthesis,
    *,
    requested_language: Language,
    sources: Mapping[str, str],
    foreign_outlet_names: Iterable[str] = (),
    covering_outlets: Mapping[str, str],
    outlet_leans: Mapping[str, str | None] | None = None,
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

    # The Perspektiven section is the product. A synthesis without it is an
    # abstract and a blind-spot line, which is the thing a reader could already
    # get from any aggregator -- so an empty one is a hard failure, not a
    # section to clear and publish around.
    #
    # This exists because it happened. The per-newsroom paragraphs come from
    # their own calls, and a retry of the *main* call arrived carrying
    # `perspectives: []`; taking that retry discarded all eight paragraphs, and
    # every other check passed, so a story covered by eight newsrooms was queued
    # for review with an empty "Perspektiven" heading under it. The root cause is
    # fixed in stage2, and this is the check that should have caught it there.
    if sources and not synthesis.perspectives:
        report.fail("no perspectives: the story has sources but not one framing paragraph")

    if synthesis.language != requested_language:
        report.fail(f"output language {synthesis.language!r} != requested {requested_language!r}")

    # And the text must actually be in that language. The declared field is not
    # evidence: an Italian synthesis came back headlined "Grossbrand in einem
    # Restaurant in Thusis" with `language: "it"` set correctly, so every
    # field-level check passed. This is the "French article got German summary"
    # failure CLAUDE.md 5 wants caught by construction.
    body = " \n ".join(
        [synthesis.headline, synthesis.insight, synthesis.shared_facts, synthesis.blind_spots]
        + [paragraph.text for paragraph in synthesis.perspectives]
    )
    detected = detect(body)
    if detected is not None and detected != requested_language:
        report.fail(f"text is written in {detected.value!r}, not {requested_language.value!r}")
    elif detect(synthesis.headline) not in (None, requested_language):
        # Quotes stay in their original language by design, so only the headline
        # is checked on its own: it is the one line that must be the reader's.
        report.fail(f"headline is not in {requested_language.value!r}")

    # Sections that must be in the reader's language are also checked one at a
    # time. The pooled check above passes as long as *most* of the text is
    # right, and an Italian synthesis shipped with its blind-spots section in
    # German -- "Keine Berichterstattung aus der französischsprachigen Schweiz"
    # sitting under COSA MANCA on the Italian page. One stray sentence is
    # invisible to a majority vote and glaring to a reader.
    #
    # A section in the wrong language is routed to that section's own bucket
    # rather than vetoing the document, wherever a bucket exists. The rule in
    # CLAUDE.md 7.3 is that a document containing a *lie* cannot be
    # part-published -- and an untranslated paragraph is not a lie. Its claims
    # may be perfectly true; they are merely unreadable to this reader. So the
    # section is cleared, exactly as a weak insight already is, and the correct
    # perspectives, abstract and insight around it still publish.
    #
    # This was measured, not guessed. "blind_spots is written in 'de'" accounted
    # for 14 of 17 Italian rejections at prompt synthesis_v2 -- a field the story
    # page no longer even displays was destroying whole syntheses, and it is why
    # Italian readers were served text from a prompt three versions old.
    #
    # `shared_facts` stays a hard failure: it is the abstract, it leads the page,
    # and clearing it would leave nothing to publish.
    for name, section, mark in (
        ("insight", synthesis.insight, report.fail_insight),
        ("shared_facts", synthesis.shared_facts, report.fail),
        ("blind_spots", synthesis.blind_spots, report.fail_blind_spots),
    ):
        if not section.strip():
            if name == "shared_facts":
                report.fail("shared_facts is empty")
            continue
        section_language = detect(section)
        if section_language is not None and section_language != requested_language:
            mark(
                f"{name} is written in {section_language.value!r}, not {requested_language.value!r}"
            )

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
            report.fail_quote(f"quote from {slug!r} exceeds {quote_max_words} words")
        needle = _normalise(quote).strip("\"' ")
        haystack = normalised_sources.get(slug)
        if haystack is None:
            continue  # already reported as an unknown outlet above
        if needle not in haystack:
            found_in = [other for other, text in normalised_sources.items() if needle in text]
            if found_in:
                report.fail_quote(
                    f"quote attributed to {slug!r} actually belongs to {found_in[0]!r}"
                )
            else:
                report.fail_quote(f"quote from {slug!r} not found in its own extract")

    # 3. One quote per newsroom at most.
    seen: set[str] = set()
    for slug, _ in quotes:
        if slug in seen:
            report.fail_quote(f"more than one quote attributed to {slug!r}")
        seen.add(slug)

    # 4. Outlets named in the prose, not just in the slug fields. `insight`
    #    names newsrooms by design -- it is the one section whose whole job is
    #    to say who framed what -- so it is the section where naming an
    #    uninvolved outlet does the most damage, and it is checked here too.
    prose = " \n ".join(
        [synthesis.insight, synthesis.shared_facts, synthesis.blind_spots]
        + [p.text for p in synthesis.perspectives]
        + [c.claim for c in synthesis.claims]
    )
    normalised_prose = _normalise(prose)

    # 4a. Unfilled template placeholders. A synthesis that ships "Die
    #     Entscheidung wurde am [Datum] bekanntgegeben." is not a subtly wrong
    #     claim, it is visibly unfinished text, and it reached nine *published*
    #     stories before anyone noticed -- the guardrails read the prose only to
    #     hunt for outlet names and quotes, so a bracketed blank sailed through
    #     every one of them.
    #
    #     Nothing in `prompts/` contains the word; the model invented a slot it
    #     could not fill rather than omitting the sentence. That is a failure
    #     mode no amount of prompt wording reliably prevents, which is exactly
    #     what mechanical validation is for (CLAUDE.md 7.3).
    #
    #     Deliberately narrow: a *short* all-caps or capitalised token in square
    #     brackets. Real prose does use brackets -- "[sic]", an inserted
    #     clarification inside a quotation -- so matching every bracketed span
    #     would reject good output. The placeholder shape is a single word that
    #     reads as a field name.
    for placeholder in _PLACEHOLDER.findall(prose):
        report.fail(f"unfilled placeholder {placeholder!r} left in the text")

    # 4b. The headline must name the event, never the newsrooms.
    #
    # The prompt says so outright -- "Not any newsroom's headline and not a
    # summary of the disagreement" -- and the model obeys it 99.8% of the time,
    # which is precisely why this belongs in validation rather than in more
    # prompt wording. Measured over 2389 syntheses: about three genuinely named
    # an outlet, and one of them shipped as a page title reading "Familienkampagne
    # und Sondierung: NZZ porträtiert die Initianten als neutral, Corriere del
    # Ticino führt die Zahlen und ru" -- truncated at the schema's 120 characters
    # because a comparison does not fit in a headline.
    #
    # A title is also the one string a reader cannot check against anything: the
    # per-outlet cards below it carry their own bylines, but the headline speaks
    # in unbubble's voice about who framed what, which is the judgement CLAUDE.md
    # 1.3 reserves for the study. The other two languages of that same story were
    # clean, so a retry is very likely to fix it -- which a one-strike rejection
    # would never have found out.
    normalised_headline = _normalise(synthesis.headline)
    for name in [*foreign_outlet_names, *covering_outlets.values()]:
        needle = _normalise(name)
        if not needle or needle in AMBIGUOUS_OUTLET_NAMES:
            continue
        if re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", normalised_headline):
            report.fail(f"headline names {name!r}; a headline states the event, not who framed it")
            break

    for name in foreign_outlet_names:
        needle = _normalise(name)
        if not needle or needle in AMBIGUOUS_OUTLET_NAMES:
            continue
        if re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", normalised_prose):
            report.fail(f"names {name!r}, which did not cover this story")

    # 4b. And what is *claimed* about an outlet has to match what was measured.
    #
    #     The name checks answer "is this outlet in the story"; nothing answered
    #     "is this true of it". Measured on a live story, a claim read "die als
    #     links gemessenen Redaktionen wie SRF und RTS sowie die Romandie-Le
    #     Temps", about three newsrooms fög puts at 0, -2 and -6 -- every one of
    #     them centre, and every one of them carrying a "Mitte" badge on the same
    #     page. The prompt had given the resolved label; the model preferred the
    #     sign of the raw score printed beside it.
    #
    #     A hard failure rather than a cleared field: unbubble never states an
    #     outlet's political position in its own voice (CLAUDE.md 1.3), so this
    #     is the product asserting the one thing it refuses to assert, and a
    #     document containing a falsehood cannot be part-published.
    for problem in _misstated_leans(
        prose,
        requested_language,
        {slug: name for slug, name in covering_outlets.items() if name.strip()},
        outlet_leans or {},
    ):
        report.fail(problem)

    # 5. The blind-spots section is what makes this unbubble and not a summary.
    if not synthesis.blind_spots.strip():
        report.fail("blind_spots section is empty")

    # 5b. No quotation marks in `insight`.
    #
    #     Check 2 verifies every quote against the extract of the newsroom it
    #     is attributed to, but it can only do that for quotes carried in a
    #     structured field with a slug beside them -- `perspectives[].quote`
    #     and `claims[].quote`. A quoted sentence inside the insight prose has
    #     no slug attached, so nothing can confirm who said it or whether they
    #     said it at all. The prompt therefore forbids quoting there and this
    #     makes that mechanical: an unverifiable quotation in the most
    #     prominent text on the page is exactly the failure the quote checks
    #     exist to prevent.
    if re.search(r'["“”„«»]', synthesis.insight):
        report.fail_insight("insight contains a quotation mark; quotes there cannot be verified")
    for name, section in (("insight", synthesis.insight), ("shared_facts", synthesis.shared_facts)):
        loops = repeated_sentences(section)
        if loops:
            report.fail(f"{name} repeats a sentence ({loops[0][:60]!r}); a loop is not a paragraph")
    overlap = restates_abstract(synthesis.insight, synthesis.shared_facts)
    if overlap > ABSTRACT_OVERLAP_MAX:
        report.warn_insight(
            f"insight opens by restating the abstract ({overlap:.0%} of its first sentence's "
            "words are already in shared_facts); open on a difference between newsrooms instead"
        )

    # 5c. The insight has to name newsrooms.
    #
    #     Its whole job is to show a reader *who* framed the story which way.
    #     Left to itself the model wrote round it -- "die deutschsprachigen
    #     Redaktionen betonen die politische Dimension" -- which is unfalsifiable
    #     by the reader and unverifiable by us. Naming is also always safe:
    #     saying which newsrooms agree is as nameable as saying which disagree,
    #     so this cannot push the model into inventing a divide. Enforced
    #     mechanically because the client retries once with the failure in the
    #     prompt, which is a far stronger lever than asking politely.
    covering = {slug: name for slug, name in covering_outlets.items() if name.strip()}
    if synthesis.insight.strip() and len(covering) >= 2:
        normalised_insight = _normalise(synthesis.insight)
        named = {
            slug
            for slug, name in covering.items()
            if _mentions_outlet(normalised_insight, slug, name)
        }
        if len(named) < 2:
            report.warn_insight(
                f"insight names {len(named)} of {len(covering)} covering newsrooms; "
                f"it must name at least two so a reader can see who framed what"
            )

    # 6. A blind spot must be true. The blind-spots text is already known to be
    #    in ``requested_language`` by this point, or the language check above
    #    already failed the synthesis -- so that is the language its region
    #    mentions are checked against.
    for region in sorted(set(covered_languages) & set(_REGION_MENTIONS)):
        if _claims_zero_coverage(normalised_prose, requested_language, region):
            # Scoped to the section, not the document. This is by far the most
            # common failure -- the model keeps announcing that a region went
            # silent when it did not -- and rejecting the whole synthesis for it
            # meant the reader lost the insight, the shared facts and every
            # perspective too, and was served a stale pre-insight version
            # instead. The false sentence lives in one section, so clearing that
            # section removes the falsehood completely and keeps the rest. Same
            # reasoning as the insight checks above.
            report.fail_blind_spots(
                f"blind_spots claims no coverage from {region!r}, "
                f"which the story's own language coverage contradicts"
            )

    return report


# -- outlet slug repair -------------------------------------------------------

_SLUG_JUNK = re.compile(r"[^a-z0-9]+")


def _normalise_slug(candidate: str) -> str:
    """`' Blick Romandie'` -> `blick-romandie`: case, whitespace, punctuation, accents."""
    folded = unicodedata.normalize("NFKD", candidate).encode("ascii", "ignore").decode()
    return _SLUG_JUNK.sub("-", folded.lower()).strip("-")


def _edits(a: str, b: str) -> int:
    """Levenshtein distance; the strings here are a dozen characters long."""
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def repair_outlet_slug(
    candidate: str, known: Iterable[str], *, max_edits: int | None = None
) -> str | None:
    """The known slug this id was meant to be, or None.

    Cheap models misspell identifiers: GLM 5.3 flash produced `blic`,
    `blic-romandie`, `tagggnes-anzeiger` and `' Blick Romandie'` in one run
    (2026-08-28), each a typo in an id, not a claim about a newsroom. A repair
    is safe only when it is unambiguous: after normalisation the id must match
    exactly, or be within `max_edits` of exactly *one* known slug and closer to
    it than to any other. `watson-blick` matches nothing that way and stays an
    unknown outlet, which is what it is -- two newsrooms in one field.
    """
    known_list = sorted(set(known))
    normalised = _normalise_slug(candidate)
    if normalised in known_list:
        return normalised
    if len(normalised) < 4:
        return None
    # Two edits for a short id, three once it is long enough that three typos
    # still leave it unmistakable (`tagggnes-anzeiger`, 17 characters).
    budget = max_edits if max_edits is not None else (2 if len(normalised) < 10 else 3)
    ranked = sorted((_edits(normalised, slug), slug) for slug in known_list)
    if not ranked or ranked[0][0] > budget:
        return None
    if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
        return None
    return ranked[0][1]


def repair_outlet_slugs(
    synthesis: StorySynthesis, known: Iterable[str]
) -> tuple[StorySynthesis, list[str]]:
    """Return the synthesis with repairable slugs fixed, and a log of the repairs.

    Applied before validation, so the unknown-outlet check sees only what could
    not be repaired. The repairs are logged by the caller: a model that needs
    this often is a model to watch.
    """
    known_set = set(known)
    repairs: list[str] = []

    def fix(slug: str | None) -> str | None:
        if slug is None or slug in known_set:
            return slug
        repaired = repair_outlet_slug(slug, known_set)
        if repaired is not None and repaired != slug:
            repairs.append(f"{slug!r} -> {repaired!r}")
            return repaired
        return slug

    perspectives = [
        p.model_copy(update={"outlet_slug": fix(p.outlet_slug) or p.outlet_slug})
        for p in synthesis.perspectives
    ]
    claims = [
        c.model_copy(
            update={
                "outlet_slugs": [fix(slug) or slug for slug in c.outlet_slugs],
                "quote_outlet_slug": fix(c.quote_outlet_slug),
            }
        )
        for c in synthesis.claims
    ]
    if not repairs:
        return synthesis, []
    return synthesis.model_copy(update={"perspectives": perspectives, "claims": claims}), repairs


# -- the insight must not re-tell the abstract ---------------------------------

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«\"])")
_STOP_MIN_LEN = 4


def _content_words(text: str) -> set[str]:
    """Lower-cased words of four letters or more; digits count too (dates, tolls)."""
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) >= _STOP_MIN_LEN or w.isdigit()}


def restates_abstract(insight: str, shared_facts: str, *, threshold: float = 0.6) -> float:
    """How much of the insight's first sentence is already in the abstract.

    Returns the share of the opening sentence's content words that occur in
    `shared_facts`, so the caller can report the number. On the page the
    abstract stands directly above the insight; an opening sentence that
    repeats it ("Neun Jahre nach dem Bergsturz, der acht Wanderer das Leben
    kostete, beginnt der Prozess") is the owner's observation of 2026-08-28,
    and it was nearly universal because the prompt asked for it. The prompt
    no longer does; this catches the habit where it survives.
    """
    first = _SENTENCE_END.split(insight.strip(), maxsplit=1)[0] if insight.strip() else ""
    words = _content_words(first)
    if len(words) < 6:
        return 0.0
    abstract = _content_words(shared_facts)
    return len(words & abstract) / len(words)


ABSTRACT_OVERLAP_MAX = 0.6
