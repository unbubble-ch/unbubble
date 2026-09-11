"""The one pass over a Stage 2 output, composed from the checks around it.

Each check lives in its own module and answers one question; this file decides
what each answer costs. Keeping those two apart is what makes the bucketing
readable: the rule in docs/ARCHITECTURE.md 7.3 is that a document containing a *lie*
cannot be part-published, while a weakness or an untranslated paragraph clears
its own section and lets the rest of the page through.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping

from unbubble_core.enums import Language
from unbubble_core.llm.guardrails import insight as insight_checks
from unbubble_core.llm.guardrails import quotes as quote_checks
from unbubble_core.llm.guardrails import regions, text
from unbubble_core.llm.guardrails.leans import misstated_leans
from unbubble_core.llm.guardrails.outlets import names_outlet
from unbubble_core.llm.guardrails.report import ValidationReport
from unbubble_core.llm.langid import detect
from unbubble_core.llm.schemas import StorySynthesis, repeated_sentences

#: Slugs that are a formatting artefact rather than a claim about a newsroom.
#: Models sometimes render an absent optional as the *string* "null" rather than
#: the JSON literal, and an invented newsroom is not what that is.
_NON_SLUGS = frozenset({"null", "none", "nil", ""})


def _check_languages(
    synthesis: StorySynthesis, requested: Language, report: ValidationReport
) -> None:
    """That the reader gets the language they asked for, section by section.

    This is the one check whose whole design *is* the bucketing, which is why it
    is not a predicate returning messages: where a wrong-language section lands
    differs per section, and the reasoning belongs beside the table that decides
    it.
    """
    if synthesis.language != requested:
        report.fail(f"output language {synthesis.language!r} != requested {requested!r}")

    # And the text must actually be in that language. The declared field is not
    # evidence: an Italian synthesis came back headlined "Grossbrand in einem
    # Restaurant in Thusis" with `language: "it"` set correctly, so every
    # field-level check passed. This is the "French article got German summary"
    # failure docs/ARCHITECTURE.md 5 wants caught by construction.
    body = " \n ".join(
        [synthesis.headline, synthesis.insight, synthesis.shared_facts, synthesis.blind_spots]
        + [paragraph.text for paragraph in synthesis.perspectives]
    )
    detected = detect(body)
    if detected is not None and detected != requested:
        report.fail(f"text is written in {detected.value!r}, not {requested.value!r}")
    elif detect(synthesis.headline) not in (None, requested):
        # Quotes stay in their original language by design, so only the headline
        # is checked on its own: it is the one line that must be the reader's.
        report.fail(f"headline is not in {requested.value!r}")

    # Sections that must be in the reader's language are also checked one at a
    # time. The pooled check above passes as long as *most* of the text is
    # right, and an Italian synthesis shipped with its blind-spots section in
    # German -- "Keine Berichterstattung aus der französischsprachigen Schweiz"
    # sitting under COSA MANCA on the Italian page. One stray sentence is
    # invisible to a majority vote and glaring to a reader.
    #
    # A section in the wrong language is routed to that section's own bucket
    # rather than vetoing the document, wherever a bucket exists. The rule in
    # docs/ARCHITECTURE.md 7.3 is that a document containing a *lie* cannot be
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
    sections: tuple[tuple[str, str, Callable[[str], None]], ...] = (
        ("insight", synthesis.insight, report.fail_insight),
        ("shared_facts", synthesis.shared_facts, report.fail),
        ("blind_spots", synthesis.blind_spots, report.fail_blind_spots),
    )
    for name, section, mark in sections:
        if not section.strip():
            if name == "shared_facts":
                report.fail("shared_facts is empty")
            continue
        section_language = detect(section)
        if section_language is not None and section_language != requested:
            mark(f"{name} is written in {section_language.value!r}, not {requested.value!r}")


def _named_outlets(synthesis: StorySynthesis) -> set[str]:
    """Every outlet slug the structured fields refer to."""
    named = {p.outlet_slug for p in synthesis.perspectives}
    for claim in synthesis.claims:
        named.update(claim.outlet_slugs)
        if claim.quote_outlet_slug:
            named.add(claim.quote_outlet_slug)
    return named - _NON_SLUGS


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
    quotes, not full articles.

    ``covered_languages`` are the language codes ('de'/'fr'/'it') with at least
    one genuinely covering article, from ``story.language_coverage`` -- not the
    model's opinion of its own input.
    """
    report = ValidationReport()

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

    _check_languages(synthesis, requested_language, report)

    # Every outlet named in the output must exist in the input extracts. A
    # hallucinated "Blick schreibt..." is the worst possible failure.
    for slug in sorted(_named_outlets(synthesis) - set(sources)):
        report.fail(f"unknown outlet referenced: {slug!r}")

    normalised_sources = {slug: text.normalise(body) for slug, body in sources.items()}
    for problem in quote_checks.quote_problems(
        synthesis, sources=normalised_sources, quote_max_words=quote_max_words
    ):
        report.fail_quote(problem)

    # Outlets named in the prose, not just in the slug fields. `insight` names
    # newsrooms by design -- it is the one section whose whole job is to say who
    # framed what -- so it is the section where naming an uninvolved outlet does
    # the most damage, and it is checked here too.
    prose = " \n ".join(
        [synthesis.insight, synthesis.shared_facts, synthesis.blind_spots]
        + [p.text for p in synthesis.perspectives]
        + [c.claim for c in synthesis.claims]
    )
    normalised_prose = text.normalise(prose)

    for placeholder in text.unfilled_placeholders(prose):
        report.fail(f"unfilled placeholder {placeholder!r} left in the text")

    # The headline must name the event, never the newsrooms.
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
    # in unbubble's voice about who framed what, which is the judgement
    # docs/product.md 1.3 reserves for the study. The other two languages of that same story were
    # clean, so a retry is very likely to fix it -- which a one-strike rejection
    # would never have found out.
    normalised_headline = text.normalise(synthesis.headline)
    for name in [*foreign_outlet_names, *covering_outlets.values()]:
        if names_outlet(normalised_headline, name):
            report.fail(f"headline names {name!r}; a headline states the event, not who framed it")
            break

    for name in foreign_outlet_names:
        if names_outlet(normalised_prose, name):
            report.fail(f"names {name!r}, which did not cover this story")

    # And what is *claimed* about an outlet has to match what was measured. The
    # name checks answer "is this outlet in the story"; nothing answered "is
    # this true of it". A hard failure rather than a cleared field: unbubble
    # never states an outlet's political position in its own voice
    # (docs/product.md 1.3), so this is the product asserting the one thing it refuses to assert.
    named_outlets = {slug: name for slug, name in covering_outlets.items() if name.strip()}
    for problem in misstated_leans(prose, requested_language, named_outlets, outlet_leans or {}):
        report.fail(problem)

    # The blind-spots section is what makes this unbubble and not a summary.
    if not synthesis.blind_spots.strip():
        report.fail("blind_spots section is empty")

    if insight_checks.contains_quotation_mark(synthesis.insight):
        report.fail_insight("insight contains a quotation mark; quotes there cannot be verified")
    for name, section in (("insight", synthesis.insight), ("shared_facts", synthesis.shared_facts)):
        loops = repeated_sentences(section)
        if loops:
            report.fail(f"{name} repeats a sentence ({loops[0][:60]!r}); a loop is not a paragraph")
    overlap = insight_checks.restates_abstract(synthesis.insight, synthesis.shared_facts)
    if overlap > insight_checks.ABSTRACT_OVERLAP_MAX:
        report.warn_insight(
            f"insight opens by restating the abstract ({overlap:.0%} of its first sentence's "
            "words are already in shared_facts); open on a difference between newsrooms instead"
        )
    undernamed = insight_checks.undernamed_newsrooms(synthesis.insight, named_outlets)
    if undernamed is not None:
        report.warn_insight(undernamed)

    # A blind spot must be true. The blind-spots text is already known to be in
    # ``requested_language`` by this point, or the language check above already
    # failed the synthesis -- so that is the language its region mentions are
    # checked against.
    #
    # Scoped to the section, not the document. This is by far the most common
    # failure -- the model keeps announcing that a region went silent when it
    # did not -- and rejecting the whole synthesis for it meant the reader lost
    # the insight, the shared facts and every perspective too, and was served a
    # stale pre-insight version instead. The false sentence lives in one
    # section, so clearing that section removes the falsehood completely and
    # keeps the rest.
    for problem in regions.false_blind_spots(
        normalised_prose, requested_language, covered_languages
    ):
        report.fail_blind_spots(problem)

    return report
