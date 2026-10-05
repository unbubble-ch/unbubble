"""What happens to a synthesis between the model answering and the row being written.

The mechanical checks themselves live in `unbubble_core.llm.validation`; what
lives here is the cascade that acts on their verdict, and the order of it is
load-bearing. Cheap unambiguous repairs first, then one retry with the failures
spelled out, then the partial deletions that let a document publish without the
one sentence that was false.

The bias throughout: a claim that would be false if published vetoes the whole
synthesis, because a document containing a lie cannot be part-published; a
section that merely fails its own quality bar costs that section. Vetoing
everything over a lead paragraph threw away good perspectives and blind spots,
and the page already falls back to the shared-facts section.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

import structlog
from sqlalchemy.orm import Session

from unbubble_core.enums import Language
from unbubble_core.llm.client import LlmClient
from unbubble_core.llm.guardrails.terms import INSIGHT_FAILURE, strip_unverified_terms
from unbubble_core.llm.guardrails.text import SENTENCE_END
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis
from unbubble_core.llm.validation import (
    ValidationReport,
    only_lean_failures,
    repair_outlet_slugs,
    strip_lean_claims,
    validate_synthesis,
)
from unbubble_core.models import Story
from unbubble_pipeline.synthesis.ledger import record
from unbubble_pipeline.synthesis.policy import (
    SYNTHESIS_CORRECTION_PROMPT,
    correction_turns,
    system_prompt,
)

log = structlog.get_logger(__name__)

#: Ask the model again with its answer and the failures spelled out, or None if
#: it could not be reached. A failed retry leaves the first attempt's verdict
#: standing.
Retry = Callable[[list[str], StorySynthesis], StorySynthesis | None]


@dataclass(frozen=True, slots=True)
class Checks:
    """Everything a synthesis is compared against, built once per story.

    Language-independent by construction: the study's measured value, the
    outlets that covered the story and the regions that did are facts about the
    story, so all three calls are held to exactly the same evidence.
    """

    sources: dict[str, str]
    foreign_outlet_names: list[str]
    covering: dict[str, str]
    leans: dict[str, str | None]
    covered_languages: set[str]
    quote_max_words: int
    #: Slug -> the verified terms the insight may quote (`prompting.quotable_terms`).
    terms: dict[str, list[str]] = field(default_factory=dict)
    #: A term's `term_key` -> its article's language (`prompting.term_languages`).
    term_languages: dict[str, str] = field(default_factory=dict)
    #: Language code -> the subject's earlier headlines in it
    #: (`prompting.earlier_headlines`), which a follow-up's must not repeat.
    earlier: dict[str, list[str]] = field(default_factory=dict)

    def run(self, candidate: StorySynthesis, language: Language) -> ValidationReport:
        return validate_synthesis(
            candidate,
            requested_language=language,
            sources=self.sources,
            foreign_outlet_names=self.foreign_outlet_names,
            covering_outlets=self.covering,
            outlet_leans=self.leans,
            covered_languages=self.covered_languages,
            quote_max_words=self.quote_max_words,
            quotable_terms=self.terms,
            term_languages=self.term_languages,
            earlier_headlines=self.earlier.get(language.value, []),
        )


@dataclass(slots=True)
class Checked:
    """The synthesis as it will be stored, its verdict, and what it cost.

    `counts` carries the same keys the asset reports, so a repair that happens
    here is visible in the run metadata rather than only in the log.
    """

    output: StorySynthesis
    report: ValidationReport
    counts: dict[str, int] = field(default_factory=dict)

    def note(self, key: str, amount: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + amount


def check_and_repair(
    *,
    output: StorySynthesis,
    language: Language,
    checks: Checks,
    paragraphs: list[PerspectiveParagraph],
    retry: Retry,
    story_slug: str,
) -> Checked:
    """Run the guardrails and salvage what can honestly be salvaged."""
    result = Checked(output=output, report=ValidationReport())

    # Identifier typos are repaired before anything is judged: `blic` is a
    # misspelling of an id, not a claim about a newsroom, and rejecting the
    # synthesis for it threw away sound text (GLM, 2026-08-28: five of
    # eight rejections). Only unambiguous repairs happen; the log says which.
    result.output, repairs = repair_outlet_slugs(result.output, checks.covering)
    if repairs:
        log.info(
            "synthesis.slugs_repaired",
            story=story_slug,
            language=language.value,
            repairs=repairs,
        )
        result.note("slugs_repaired", len(repairs))

    result.report = checks.run(result.output, language)

    # One retry with the failures fed back, which is what docs/ARCHITECTURE.md 5
    # specifies for LLM output and what `client.structured` already does
    # for schema violations -- these checks are the other half of the same
    # contract, and without the retry a guardrail was a one-strike
    # rejection.
    #
    # Insight failures have to trigger it too. They are soft, so they leave
    # `ok` true, and gating the retry on `ok` alone meant the one failure a
    # second attempt actually fixes never got one: the insight was cleared
    # on the first try and the story lost its lead paragraph silently.
    # A misstated lean that is the *only* hard failure is stripped before any
    # retry is considered. The retry cannot add anything here: the study's
    # value is what it is, and the sentence that contradicts it goes either
    # way. Measured 2026-08-28 on GLM: 25 of 30 syntheses took the retry,
    # most of them for exactly this, at a full second synthesis call each
    # (~45 s, ~$0.0012) -- so the strip moved in front of it.
    _strip_leans(result, language, checks, story_slug)
    # The same reasoning, measured the same way, for an unprovable quotation:
    # on 20 stories (2026-09-24) 40 of 44 first attempts that failed on a
    # quotation failed on nothing else, and the retry cleared the quotation in
    # about 10 of them. A second full call to maybe save one sentence is the
    # wrong trade, so the sentence goes first and the retry is kept for faults
    # it can fix. Unless the deletion would leave a stub: an insight cut to
    # one sentence read worse than a retry costs, so below three sentences
    # the retry gets its chance first.
    _strip_terms(result, language, checks, story_slug, min_sentences=PRE_RETRY_MIN_SENTENCES)

    if result.report.wants_retry:
        retried = retry(
            result.report.errors
            + result.report.insight_errors
            + result.report.insight_warnings
            + result.report.headline_warnings
            + result.report.blind_spot_errors,
            result.output,
        )
        if retried is not None:
            # Carry the paragraphs onto the retry before checking it.
            #
            # The retry re-runs the *main* call, and that prompt no longer
            # asks for perspectives -- they come from their own per-newsroom
            # calls, which the retry does not repeat. So a retried output
            # arrives with `perspectives: []`, and taking it discarded every
            # paragraph the separate calls had just produced. A live story
            # covered by eight newsrooms published with an empty
            # "Perspektiven" heading and nothing under it, which is the one
            # section the product exists for.
            #
            # Nothing else needs this treatment: insight, shared facts,
            # blind spots and claims all come from the main call, so a retry
            # replacing them is exactly the point.
            retried = retried.model_copy(update={"perspectives": paragraphs})
            second = checks.run(retried, language)
            # Take the retry when it is strictly better: valid where the
            # first was not, or fewer failures of either kind.
            if is_better(second, result.report):
                result.output, result.report = retried, second

    # After the retry, a misstated lean that is the *only* remaining hard
    # failure costs the sentence, not the synthesis (see strip_lean_claims).
    _strip_leans(result, language, checks, story_slug)
    # And a retry that brought a new unprovable quotation costs that sentence,
    # not the paragraph (see strip_unverified_terms).
    _strip_terms(result, language, checks, story_slug)

    # An insight that fails its own quality bar is cleared, and the rest of
    # the synthesis publishes without it. Discarding good perspectives
    # because the lead paragraph named no newsrooms was the wrong trade --
    # the page falls back to the shared-facts section, which is what it
    # showed before the insight existed.
    if result.report.drop_insight:
        log.info(
            "synthesis.insight_dropped",
            story=story_slug,
            language=language.value,
            reasons=result.report.insight_errors,
        )
        result.output = result.output.model_copy(update={"insight": ""})
        result.note("insight_dropped")

    # A blind-spots section that names a covered region as silent is false,
    # and the falsehood is confined to that section. Clearing it publishes a
    # story without its "Was fehlt" line, which is a smaller loss than
    # withholding the insight and every perspective as well.
    if result.report.drop_blind_spots:
        log.info(
            "synthesis.blind_spots_dropped",
            story=story_slug,
            language=language.value,
            reasons=result.report.blind_spot_errors,
        )
        result.output = result.output.model_copy(update={"blind_spots": ""})
        result.note("blind_spots_dropped")

    # An unverifiable quote is removed rather than allowed to sink the
    # document. Attributing words to a newsroom that never wrote them is the
    # worst thing this product can do, so it must not be published -- but
    # deleting the quote makes the document true, and the framing paragraph
    # around it never depended on it. By the quality report this one class
    # accounted for 265 of 688 guardrail failures.
    if result.report.drop_quotes:
        log.info(
            "synthesis.quotes_dropped",
            story=story_slug,
            language=language.value,
            reasons=result.report.quote_errors,
        )
        result.output = without_quotes(result.output)
        result.note("quotes_dropped")

    return result


#: The fewest sentences an insight may keep when a quotation is deleted instead
#: of retried. The prompt asks for four to eight; three still compares.
PRE_RETRY_MIN_SENTENCES = 3


def _strip_terms(
    result: Checked,
    language: Language,
    checks: Checks,
    story_slug: str,
    *,
    min_sentences: int = 1,
) -> None:
    """Delete the sentences whose quotation marks cannot be proved, if that is all that is wrong.

    Letting the insight quote a newsroom's own words invites it to quote more
    than it may: on a 20-story sample (2026-09-24) the model put headlines and
    whole sentences in quotation marks, the retry rarely removed them, and
    clearing the paragraph for it cost readers «Was auffällt» on most languages
    of the stories where it happened. The quotation is the risk, so its
    sentence goes; the rest was checked and stands, and it is checked again
    here before it is kept.
    """
    errors = result.report.insight_errors
    if not errors or not all(e.startswith(INSIGHT_FAILURE) for e in errors):
        return
    insight = strip_unverified_terms(result.output.insight, checks.terms, checks.covering)
    if len([s for s in SENTENCE_END.split(insight.strip()) if s]) < min_sentences:
        return
    stripped = result.output.model_copy(update={"insight": insight})
    second = checks.run(stripped, language)
    if second.insight_errors or not second.ok:
        return
    log.info(
        "synthesis.quoted_sentences_stripped",
        story=story_slug,
        language=language.value,
        removed=errors,
    )
    result.output, result.report = stripped, second
    result.note("quoted_sentences_stripped")


def _strip_leans(result: Checked, language: Language, checks: Checks, story_slug: str) -> None:
    """Delete a sentence that contradicts the measured value, if that is all that is wrong.

    Only when it is the sole hard failure, and only when the stripped document
    then passes: unbubble never states a position in its own voice, so a
    sentence putting a newsroom on the wrong side of the study has to go, but
    everything around it was checked and stands.
    """
    if not only_lean_failures(result.report):
        return
    stripped = strip_lean_claims(
        result.output,
        language=language,
        covering_outlets=checks.covering,
        outlet_leans=checks.leans,
    )
    second = checks.run(stripped, language)
    if second.errors:
        return
    log.info(
        "synthesis.lean_claims_stripped",
        story=story_slug,
        language=language.value,
        removed=result.report.errors,
    )
    result.output, result.report = stripped, second
    result.note("lean_claims_stripped")


def without_quotes(output: StorySynthesis) -> StorySynthesis:
    """The same synthesis with every quotation removed.

    All of them, not just the offending one. The guardrail knows which quote
    failed, but a document that misattributed one sentence has demonstrated it
    is guessing, and the remaining quotes passed a substring check rather than
    an authorship check -- the cheap, safe move is to publish the prose without
    quotations at all and let the next run try again.
    """
    return output.model_copy(
        update={
            "perspectives": [p.model_copy(update={"quote": None}) for p in output.perspectives],
            "claims": [
                c.model_copy(update={"quote": None, "quote_outlet_slug": None})
                for c in output.claims
            ],
        }
    )


def is_better(candidate: ValidationReport, previous: ValidationReport) -> bool:
    """Whether a retry is worth taking over the first attempt.

    Compared on both kinds of failure, so a retry that fixes the naming but
    introduces nothing new wins, and one that trades a soft failure for a hard
    one loses.
    """
    if candidate.ok != previous.ok:
        return candidate.ok
    return candidate.total_failures() < previous.total_failures()


def retry_with_errors(
    *,
    client: LlmClient,
    model: str,
    user: str,
    errors: list[str],
    previous: StorySynthesis,
    covering: dict[str, str],
    session: Session,
    story: Story,
) -> StorySynthesis | None:
    """Ask again in the same conversation, with the answer and its failures.

    The correction is a prompt file (`correct_synthesis.md`), versioned with
    Stage 2 and published on `/ai` like every other instruction. It used to
    be a string in this function that told the model to fix "your previous
    answer" without sending it; the model then rewrote from scratch, and "fix
    exactly these points" had nothing to be exact about. The answer goes in
    as the assistant turn, the system prompt and the evidence stay a
    recurring prefix for the provider's cache.

    The covering outlets are listed again, verbatim. Telling the model only
    that it "names 0 of 8 covering newsrooms" left it to go back and find
    them in a long extract block, and it kept returning the same nameless
    prose; handing it the exact strings it is allowed to use is what actually
    fixed it.

    Returns None on any provider trouble: a failed retry must leave the first
    attempt's verdict standing, never take the story down with it.
    """
    history = correction_turns(
        previous,
        SYNTHESIS_CORRECTION_PROMPT,
        errors,
        # The cards come from their own calls; the writer never wrote them.
        leave_out=frozenset({"perspectives"}),
        covering_outlets=", ".join(sorted(covering.values())),
    )
    try:
        retried, result = client.structured(
            model=model,
            system=system_prompt(story.kind),
            user=user,
            schema=StorySynthesis,
            temperature=0.2,
            history=history,
        )
    except Exception as exc:  # noqa: BLE001  # the first attempt stands; the failure is recorded in llm_call, not dropped
        record(
            session, purpose="synthesize_retry", model=model, subject_id=story.id, error=str(exc)
        )
        log.warning("synthesis.retry_failed", story=story.slug, error=str(exc)[:200])
        return None
    record(session, purpose="synthesize_retry", model=model, subject_id=story.id, result=result)
    return retried
