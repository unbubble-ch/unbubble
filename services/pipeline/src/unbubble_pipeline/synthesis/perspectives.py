"""The per-newsroom paragraphs: one model call per article, issued concurrently.

Its own module rather than part of the story orchestrator because it is the
only part of Stage 2 that fans out: a thread pool, a per-call language retry
and a failure policy that costs one card rather than the story. Mixed in with
the per-language cascade, those two concurrency stories read as one.
"""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import structlog
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import AnalysisScope, Language
from unbubble_core.llm.client import LlmClient, is_scaleway
from unbubble_core.llm.guardrails.terms import (
    strip_unverified_terms,
    term_key,
    unglossed_terms,
    unverified_terms,
)
from unbubble_core.llm.prompts import xml_element, xml_text
from unbubble_core.llm.schemas import ArticlePerspective, PerspectiveParagraph
from unbubble_core.models import Story
from unbubble_core.text import detect
from unbubble_pipeline.synthesis.ledger import record
from unbubble_pipeline.synthesis.policy import SYSTEM, ReleasePolicy
from unbubble_pipeline.synthesis.prompting import LANGUAGE_NAMES, terms_of

log = structlog.get_logger(__name__)

# A perspective is at most 600 characters by prompt and 900 by the validator on
# `ArticlePerspective`. Do not give it the global 12k-token synthesis allowance:
# a model ignoring the prose instruction can otherwise spend minutes and
# thousands of tokens filling an unconstrained JSON string before the
# application rejects it. 768 tokens is about twice what a 900-character German
# card with a quote needs, so the validator's cap -- a recoverable error that
# names the length -- fires before the token bound, which breaks the JSON.
PERSPECTIVE_MAX_OUTPUT_TOKENS = 768

#: What one worker hands back: the newsroom, its answer and call result, why it
#: failed if it did, and what the model was allowed to read.
_Outcome = tuple[str, bool, Any, Any, Exception | None, AnalysisScope | None]


def previous_cards(
    story: Story, language: Language, prompt_version: str
) -> dict[tuple[str, bool, str], PerspectiveParagraph]:
    """The newest earlier cards of this language at this prompt, by what they answered.

    Keyed by outlet, kind and the digest of the prompt the card came from, so a
    card is only ever offered for reuse against the identical question. Cards
    without a digest predate the bookkeeping and are never offered.
    """
    rows = [
        s for s in story.syntheses if s.language == language and s.prompt_version == prompt_version
    ]
    rows.sort(key=lambda s: s.version)
    cards: dict[tuple[str, bool, str], PerspectiveParagraph] = {}
    for row in rows:
        for item in (row.sections or {}).get("perspectives", []):
            card = PerspectiveParagraph(**item)
            if card.input_digest:
                cards[(card.outlet_slug, card.is_commentary, card.input_digest)] = card
    return cards


def perspectives_for(
    session: Session,
    story: Story,
    snapshot: dict[str, Any],
    language: Language,
    client: LlmClient,
    settings: Settings,
    policy: ReleasePolicy,
    *,
    prompt_version: str | None = None,
    reused: list[PerspectiveParagraph] | None = None,
) -> list[PerspectiveParagraph]:
    """One paragraph per newsroom, each from a call that saw only that article.

    A card whose question is unchanged since the story's previous version at
    this prompt is copied rather than asked again: ``prompt_version`` turns the
    lookup on, and ``reused`` receives the copies so the caller can count
    them. Measured over two production weeks, cards were 53 410 of 71 000 model
    calls, written afresh on every re-write although a re-write changes one
    outlet's article and leaves the other eight where they were.

    This used to be part of the single Stage 2 call, and writing eight
    paragraphs in sequence produced exactly what writing prose in sequence
    produces: cohesion. A live synthesis said "nennt die gleichen Zahlen" --
    the same as whom? On the story page each paragraph is an independent card in
    an unpredictable order, so the antecedent does not exist and the sentence
    says nothing.

    Isolation fixes it by construction rather than by instruction: a model shown
    one article cannot compare it to another. It also makes misattribution
    impossible, because the caller knows which newsroom it asked about instead
    of trusting a slug in the answer.

    One newsroom's failure costs that paragraph, not the story: the card falls
    back to no "Unsere Einordnung", which is what it showed before this section
    existed.
    """
    model = f"openai/{settings.model_synthesis}"

    # Issued concurrently, and this is the one place in the pipeline where that
    # is unambiguously safe: each call sees exactly one article *by design* --
    # the isolation described above is what stops the model comparing newsrooms
    # it was not asked about -- so they share no state and their order cannot
    # matter. They also dominate the call count, 32 per story against ~7 for
    # everything else, so serialising them was most of a story's wall time.
    #
    # Only the model calls run in threads. `record()` and the session stay on
    # the calling thread: a SQLAlchemy Session is not thread-safe, and the
    # ordering of the log rows is worth nothing next to the risk.
    digests: dict[tuple[str, bool], str] = {}

    def call(slug: str, kind: bool, entries: list[dict[str, Any]]) -> _Outcome:
        request = policy.perspective_request(slug, entries, language)
        if request is None:
            return slug, kind, None, None, ValueError("No usable framing evidence"), None
        digests[(slug, kind)] = request.digest
        scope = request.scope
        # The paragraph must be in the requested language. GLM answered one
        # perspective in Chinese (2026-08-28) and nothing checked: the section
        # checks cover insight, shared facts and blind spots, and a perspective
        # arrives from its own call. One corrective retry, then the paragraph is
        # dropped -- a card in the wrong language is worse than no card.
        prompt = request.user
        terms = {slug: terms_of(entries)}
        source_language = str(entries[0].get("language") or "")
        languages = {term_key(t): source_language for t in terms[slug]} if source_language else {}
        failure: RuntimeError | None = None
        #: The last answer whose only fault was its quotation marks, kept for the salvage.
        quoted: tuple[ArticlePerspective, Any] | None = None
        for attempt in range(2):
            try:
                output, result = client.structured(
                    model=model,
                    system=SYSTEM,
                    user=prompt,
                    schema=ArticlePerspective,
                    temperature=0.2,
                    max_tokens=PERSPECTIVE_MAX_OUTPUT_TOKENS,
                    # Scaleway's schema decoder expanded this short paragraph
                    # until the token limit; the identical prompt with JSON
                    # object mode finished in 70 tokens (2026-09-05 canary).
                    # Pydantic still validates every answer and corrective
                    # retries keep the original cacheable message prefix.
                    response_format=(
                        "json_object" if is_scaleway(settings.llm_api_base) else "json_schema"
                    ),
                )
            except Exception as exc:  # noqa: BLE001  # handed back to the caller, which records it in llm_call
                return slug, kind, None, None, exc, scope
            # Two ways a card can be unpublishable and one retry fixes both.
            # The paragraph must be in the requested language: GLM answered one
            # perspective in Chinese (2026-08-28) and nothing checked. And a
            # word in quotation marks must be one of the terms Stage 1 proved
            # against this article, or the card attributes wording to a
            # newsroom that may never have used it. A card in the wrong
            # language after the retry is dropped: worse than no card. One that
            # still quotes what it may not loses those sentences instead (below).
            detected = detect(output.text)
            if detected is not None and detected != language:
                log.warning(
                    "perspective.wrong_language",
                    story=story.slug,
                    outlet=slug,
                    detected=detected.value,
                    attempt=attempt,
                )
                failure = RuntimeError(f"perspective in {detected.value!r}, not {language.value!r}")
                correction = (
                    f"Your previous answer was written in {detected.value!r}, not in "
                    f"{LANGUAGE_NAMES[language]}. Write `text` in {LANGUAGE_NAMES[language]}."
                )
            else:
                problems = unverified_terms(output.text, terms)
                if problems:
                    # Deleted, not retried, for the reason `guardrails._strip_terms`
                    # gives: the retry rarely removes the quotation.
                    stripped = strip_unverified_terms(output.text, terms)
                    if stripped.strip() and not unverified_terms(stripped, terms):
                        log.info(
                            "perspective.quoted_sentences_stripped", story=story.slug, outlet=slug
                        )
                        output = output.model_copy(update={"text": stripped})
                        problems = []
                unglossed = unglossed_terms(output.text, languages, language.value)
                if not problems and (not unglossed or attempt == 1):
                    return slug, kind, output, result, None, scope
                if not problems:
                    # Only a translation is missing: worth one retry, never the card.
                    correction = "\n".join(unglossed)
                    prompt = f"{request.user}\n\n" + xml_element(
                        "correction",
                        "The automatic checks found a quoted word without its meaning:\n"
                        f"{xml_text(correction)}\n"
                        "Fix exactly this and change nothing else.",
                    )
                    continue
                log.warning(
                    "perspective.unverified_term", story=story.slug, outlet=slug, attempt=attempt
                )
                failure = RuntimeError(f"perspective quotes unverified wording: {problems[0]}")
                quoted = (output, result)
                correction = "\n".join(problems)
            prompt = f"{request.user}\n\n" + xml_element(
                "correction",
                "The automatic checks rejected your previous answer:\n"
                f"{xml_text(correction)}\n"
                "Fix exactly this and change nothing else.",
            )
        # The retry left quotation marks the article cannot prove. Each one puts
        # attribution at risk in its own sentence, so those sentences go and
        # the rest of the card, which passed every other check, is kept. On a
        # 20-story sample (2026-09-24) dropping the card instead cost 67 of 228
        # cards, and six story-languages lost every card and were rejected.
        if quoted is not None and failure is not None and "quotes unverified" in str(failure):
            last, last_result = quoted
            text = strip_unverified_terms(last.text, terms)
            if text.strip() and not unverified_terms(text, terms):
                log.info("perspective.quoted_sentences_stripped", story=story.slug, outlet=slug)
                return slug, kind, last.model_copy(update={"text": text}), last_result, None, scope
        return slug, kind, None, None, failure, scope

    # One card per outlet *and kind*: a newsroom's report and its commentary on
    # the same story are different pieces read for different things, and one
    # card for both described whichever happened to carry framing evidence.
    earlier = previous_cards(story, language, prompt_version) if prompt_version is not None else {}
    copied: list[PerspectiveParagraph] = []
    work: list[tuple[str, bool, list[dict[str, Any]]]] = []
    for slug, entries in snapshot["outlets"].items():
        for kind in (False, True):
            of_kind = [e for e in entries if bool(e.get("is_commentary")) is kind]
            if not of_kind:
                continue
            request = policy.perspective_request(slug, of_kind, language)
            previous = earlier.get((slug, kind, request.digest)) if request is not None else None
            if previous is not None:
                copied.append(previous)
                continue
            work.append((slug, kind, of_kind))
    if reused is not None:
        reused.extend(copied)
    if copied:
        log.info("perspective.reused", story=story.slug, language=language.value, cards=len(copied))
    if not work:
        return copied

    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        done = list(pool.map(lambda item: call(*item), work))

    written: list[PerspectiveParagraph] = list(copied)
    for slug, kind, output, result, exc, scope in done:
        if exc is not None:
            record(
                session,
                purpose="perspective",
                model=model,
                subject_id=story.id,
                error=str(exc),
            )
            log.warning("perspective.failed", story=story.slug, outlet=slug, error=str(exc)[:160])
            continue
        record(session, purpose="perspective", model=model, subject_id=story.id, result=result)
        written.append(
            PerspectiveParagraph(
                outlet_slug=slug,
                text=output.text,
                quote=output.quote,
                evidence_scope=scope or AnalysisScope.FULL_TEXT,
                is_commentary=kind,
                input_digest=digests.get((slug, kind)),
            )
        )

    return written
