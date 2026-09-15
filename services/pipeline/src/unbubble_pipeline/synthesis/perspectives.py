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
from unbubble_core.llm.schemas import ArticlePerspective, PerspectiveParagraph
from unbubble_core.models import Story
from unbubble_core.text import detect
from unbubble_pipeline.synthesis.ledger import record
from unbubble_pipeline.synthesis.policy import SYSTEM, ReleasePolicy
from unbubble_pipeline.synthesis.prompting import LANGUAGE_NAMES

log = structlog.get_logger(__name__)

# A perspective is at most 600 characters by prompt and 900 by the defensive
# validator. Do not give it the global 12k-token synthesis allowance: a model
# ignoring the prose instruction can otherwise spend minutes and thousands of
# tokens filling an unconstrained JSON string before the application rejects
# it. 512 tokens comfortably holds the requested paragraph plus JSON.
PERSPECTIVE_MAX_OUTPUT_TOKENS = 512

#: What one worker hands back: the newsroom, its answer and call result, why it
#: failed if it did, and what the model was allowed to read.
_Outcome = tuple[str, bool, Any, Any, Exception | None, AnalysisScope | None]


def perspectives_for(
    session: Session,
    story: Story,
    snapshot: dict[str, Any],
    language: Language,
    client: LlmClient,
    settings: Settings,
    policy: ReleasePolicy,
) -> list[PerspectiveParagraph]:
    """One paragraph per newsroom, each from a call that saw only that article.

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
    def call(slug: str, kind: bool, entries: list[dict[str, Any]]) -> _Outcome:
        request = policy.perspective_request(slug, entries, language)
        if request is None:
            return slug, kind, None, None, ValueError("No usable framing evidence"), None
        scope = request.scope
        # The paragraph must be in the requested language. GLM answered one
        # perspective in Chinese (2026-08-28) and nothing checked: the section
        # checks cover insight, shared facts and blind spots, and a perspective
        # arrives from its own call. One corrective retry, then the paragraph is
        # dropped -- a card in the wrong language is worse than no card.
        prompt = request.user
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
            detected = detect(output.text)
            if detected is None or detected == language:
                return slug, kind, output, result, None, scope
            log.warning(
                "perspective.wrong_language",
                story=story.slug,
                outlet=slug,
                detected=detected.value,
                attempt=attempt,
            )
            prompt = (
                f"{request.user}\n\nDie vorige Antwort war auf {detected.value!r} statt "
                f"{LANGUAGE_NAMES[language]}. Schreibe `text` in {LANGUAGE_NAMES[language]}."
            )
        wrong = detected.value if detected is not None else "?"
        return (
            slug,
            kind,
            None,
            None,
            RuntimeError(f"perspective in {wrong!r}, not {language.value!r}"),
            scope,
        )

    # One card per outlet *and kind*: a newsroom's report and its commentary on
    # the same story are different pieces read for different things, and one
    # card for both described whichever happened to carry framing evidence.
    work: list[tuple[str, bool, list[dict[str, Any]]]] = []
    for slug, entries in snapshot["outlets"].items():
        for kind in (False, True):
            of_kind = [e for e in entries if bool(e.get("is_commentary")) is kind]
            if of_kind:
                work.append((slug, kind, of_kind))
    if not work:
        return []

    with ThreadPoolExecutor(max_workers=max(1, settings.llm_concurrency)) as pool:
        done = list(pool.map(lambda item: call(*item), work))

    written: list[PerspectiveParagraph] = []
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
            )
        )

    return written
