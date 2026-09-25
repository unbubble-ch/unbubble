"""Stage 2: one comparative synthesis per story, per language.

Three calls with identical input; only the output language differs. The input is
the Stage 1 extracts in their *original* languages -- Apertus reads DE/FR/IT
natively, and translating first would flatten exactly the nuance this product
exists to show (docs/ARCHITECTURE.md 7.1).

Syntheses are append-only. A prompt change ships as a backfill that writes
version n+1; version n keeps its reviews so the two can be compared on numbers.

This module is the coordinator only. Each step it calls is a module of its own,
because they answer questions that change for different reasons:

    policy       which prompts this release mode uses, and what they are shown
    selection    which stories a batch spends itself on
    prompting    the frozen input snapshot and the prose built from it
    perspectives the per-newsroom paragraphs, one call each
    guardrails   what is repaired, retried, cleared or refused
    persist      the append-only row and the document a reviewer reads
"""

from typing import Any

import structlog
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import ALL_LANGUAGES, Language
from unbubble_core.llm.client import LlmClient, LlmError
from unbubble_core.llm.prompts import render
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis
from unbubble_core.models import Story
from unbubble_pipeline.synthesis import guardrails, persist, prompting
from unbubble_pipeline.synthesis.ledger import dead_letter, record
from unbubble_pipeline.synthesis.perspectives import perspectives_for
from unbubble_pipeline.synthesis.policy import (
    INPUT_POLICY_VERSION,
    PERSPECTIVE_PROMPT,
    PROMPT,
    ReleasePolicy,
    current_prompt_version,
    policy_for,
    system_prompt,
)

log = structlog.get_logger(__name__)

#: The prompt names and the version function are re-exported rather than moved
#: out of reach: the Dagster observable source asset and the quality report ask
#: "what version is Stage 2 producing", which is a question about the stage. That
#: the answer depends on the release mode is this module's business, not theirs.
__all__ = [
    "INPUT_POLICY_VERSION",
    "PERSPECTIVE_PROMPT",
    "PROMPT",
    "current_prompt_version",
    "synthesise_story",
]

#: Reached through the stage by `packages/core`'s guardrail tests, which own the
#: check that decides when every quotation goes. The rule is Stage 2 behaviour
#: whichever module holds the function, so the name stays addressable here.
_without_quotes = guardrails.without_quotes


def synthesise_story(
    session: Session,
    story: Story,
    client: LlmClient,
    settings: Settings,
) -> dict[str, int]:
    """Produce and persist up to three syntheses. Never raises on model trouble."""
    built = prompting.build_input(story, settings)
    if built is None:
        return {"skipped": 1}  # build_input logged the actual reason

    snapshot, sources = built
    policy = policy_for(settings)
    prompt_version = policy.prompt_version()
    coverage, covered_languages = prompting.coverage_summary(story)
    extracts = prompting.render_extracts(snapshot)
    checks = guardrails.Checks(
        sources=sources,
        foreign_outlet_names=prompting.foreign_outlet_names(session, set(sources)),
        covering=prompting.covering_outlets(snapshot),
        leans=prompting.outlet_leans(snapshot),
        covered_languages=covered_languages,
        quote_max_words=settings.quote_max_words,
        terms=prompting.quotable_terms(snapshot),
        term_languages=prompting.term_languages(snapshot),
    )
    counts = {
        "published": 0,
        "rejected": 0,
        "failed": 0,
        "perspectives_failed": 0,
        "perspectives_reused": 0,
        "insight_dropped": 0,
        "blind_spots_dropped": 0,
        "quotes_dropped": 0,
        "lean_claims_stripped": 0,
        "quoted_sentences_stripped": 0,
        "slugs_repaired": 0,
    }

    for language in ALL_LANGUAGES:
        counted = _synthesise_language(
            session,
            story=story,
            language=language,
            snapshot=snapshot,
            coverage=coverage,
            extracts=extracts,
            checks=checks,
            policy=policy,
            prompt_version=prompt_version,
            client=client,
            settings=settings,
        )
        for key, value in counted.items():
            counts[key] = counts.get(key, 0) + value
    return counts


def _synthesise_language(
    session: Session,
    *,
    story: Story,
    language: Language,
    snapshot: dict[str, Any],
    coverage: str,
    extracts: str,
    checks: guardrails.Checks,
    policy: ReleasePolicy,
    prompt_version: str,
    client: LlmClient,
    settings: Settings,
) -> dict[str, int]:
    """One language of one story, from the model call to the stored row."""
    model = f"openai/{settings.model_synthesis}"
    user = render(
        policy.synthesis_template(story.kind),
        target_language=language.value,
        target_language_name=prompting.LANGUAGE_NAMES[language],
        coverage_summary=coverage,
        extracts=extracts,
    )
    output = _ask(
        session,
        story=story,
        language=language,
        model=model,
        system=system_prompt(story.kind),
        user=user,
        client=client,
    )
    if output is None:
        return {"failed": 1}

    # The per-newsroom paragraphs come from their own calls, one article
    # each, and are attached before validation so every downstream check --
    # outlet exists, quote verified, language correct -- still runs over one
    # complete synthesis.
    reused: list[PerspectiveParagraph] = []
    paragraphs = perspectives_for(
        session,
        story,
        snapshot,
        language,
        client,
        settings,
        policy,
        prompt_version=prompt_version,
        reused=reused,
    )
    expected = sum(1 for entries in snapshot["outlets"].values() if entries)
    output = output.model_copy(update={"perspectives": paragraphs})

    checked = guardrails.check_and_repair(
        output=output,
        language=language,
        checks=checks,
        paragraphs=paragraphs,
        retry=lambda errors: guardrails.retry_with_errors(
            client=client,
            model=model,
            user=user,
            errors=errors,
            covering=checks.covering,
            session=session,
            story=story,
        ),
        story_slug=story.slug,
    )

    # A synthesis that fails the mechanical checks is stored as rejected,
    # never silently dropped: the review UI needs to see what was wrong,
    # and the story still publishes from extracts (docs/ARCHITECTURE.md 7.3).
    persist.persist(
        session,
        story=story,
        language=language,
        output=checked.output,
        snapshot=snapshot,
        model=settings.model_synthesis,
        prompt_version=prompt_version,
        report=checked.report.as_dict(),
        ok=checked.report.ok,
    )
    if not checked.report.ok:
        log.warning(
            "synthesis.rejected",
            story=story.slug,
            language=language.value,
            errors=checked.report.errors,
        )
    return {
        **checked.counts,
        "perspectives_failed": max(0, expected - len(paragraphs)),
        "perspectives_reused": len(reused),
        "published" if checked.report.ok else "rejected": 1,
    }


def _ask(
    session: Session,
    *,
    story: Story,
    language: Language,
    model: str,
    system: str,
    user: str,
    client: LlmClient,
) -> StorySynthesis | None:
    """The main call, or None with the failure recorded where it can be counted.

    A provider failure is never allowed to abort the story: the other two
    languages may well succeed, and the asset fails the run only when nothing
    worked at all.
    """
    try:
        output, result = client.structured(
            model=model, system=system, user=user, schema=StorySynthesis, temperature=0.2
        )
    except LlmError as exc:
        record(session, purpose="synthesize", model=model, subject_id=story.id, error=str(exc))
        dead_letter(
            session,
            stage="synthesize",
            subject_id=story.id,
            payload={"story": story.slug, "language": language.value},
            error=str(exc),
        )
        return None
    except Exception as exc:  # noqa: BLE001  # recorded in llm_call, counted as failed; the asset raises when nothing worked
        record(session, purpose="synthesize", model=model, subject_id=story.id, error=str(exc))
        log.warning("synthesis.provider_error", story=story.slug, error=str(exc)[:200])
        return None
    record(session, purpose="synthesize", model=model, subject_id=story.id, result=result)
    return output
