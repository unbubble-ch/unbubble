"""Revising a raised draft with the reviewer's findings, in the writer's own conversation.

A raise used to earn the story a fresh attempt after a cooldown: the same
prompt again, hoping for a better draw, never shown the draft or what was wrong
with it. This module replaces that. The writer's conversation is continued --
system prompt, the input it saw, the draft it returned, then the reviewer's
quoted sentences with their reasons -- and the model is asked to change those
sentences and nothing else. The whole earlier exchange is a recurring prefix
for the provider's cache, and the model corrects its own text with the
evidence in front of it (docs/decisions/0013).

Perspective cards are written by their own calls from one article's framing
findings, so a finding that points into a card is answered in *that* card's
conversation, the same way.

Nothing here decides the verdict: the revised version is persisted as the next
draft and the reviewer reads it again. A revision that changes more than it
was asked to is discarded and the original stands, because "fix these
sentences" is only a useful contract if it is checked.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.llm.client import LlmClient, is_scaleway
from unbubble_core.llm.prompts import Xml, load_prompt, render, xml_element, xml_join
from unbubble_core.llm.schemas import ArticlePerspective, PerspectiveParagraph, StorySynthesis
from unbubble_core.models import Story, Synthesis
from unbubble_pipeline.synthesis import guardrails, persist, prompting
from unbubble_pipeline.synthesis.ledger import record
from unbubble_pipeline.synthesis.perspectives import quote_language
from unbubble_pipeline.synthesis.policy import SYSTEM, prompt_set, system_prompt
from unbubble_pipeline.synthesis.prompting import pieces_for_card
from unbubble_pipeline.synthesis.triage import Issue

log = structlog.get_logger(__name__)

REVISE_PROMPT = "revise"
REVISE_PERSPECTIVE_PROMPT = "revise_perspective"

#: Sentences a revision may change beyond the ones it was asked to. Rewording
#: one flagged sentence can split or merge a neighbour; more than this is a
#: rewrite wearing a revision's name, and the original stands instead.
COLLATERAL_SENTENCES = 2


@dataclass(slots=True)
class Revised:
    """What one language's revision produced, for the caller's tally."""

    language: str
    changed_sentences: int
    cards_revised: int
    kept: bool  # False when the revision overreached and was discarded


def _objections(issues: list[Issue]) -> Xml:
    # Only grounded blocks are revised, and grounding needs a sentence; an
    # issue without one still says what is wrong.
    return xml_join(
        xml_element(
            "objection",
            xml_join(
                [xml_element("sentence", issue.sentence or ""), xml_element("reason", issue.text)]
            ),
        )
        for issue in issues
    )


def _sentences(text: str) -> list[str]:
    """Sentence-ish units, normalised, for comparing two versions of a text."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [re.sub(r"\s+", " ", p).strip().casefold() for p in parts if p.strip()]


def within_contract(before: str, after: str, flagged: list[str]) -> tuple[bool, int]:
    """Whether ``after`` changed the flagged sentences and little else.

    Returns (kept, changed). Every flagged sentence must have left the text;
    the number of sentences that disappeared may exceed the flagged count by
    at most `COLLATERAL_SENTENCES`; and unless every sentence was flagged, at
    least one original sentence must survive, so a short text cannot be
    rewritten whole under the collateral allowance.
    """
    old = _sentences(before)
    new = set(_sentences(after))
    removed = [s for s in old if s not in new]
    lowered_after = re.sub(r"\s+", " ", after).casefold()
    still_there = [f for f in flagged if re.sub(r"\s+", " ", f).strip().casefold() in lowered_after]
    if still_there:
        return False, len(removed)
    if len(removed) > len(flagged) + COLLATERAL_SENTENCES:
        return False, len(removed)
    if old and len(removed) == len(old) and len(flagged) < len(old):
        return False, len(removed)
    return True, len(removed)


def body_text(output: StorySynthesis) -> str:
    """The writer's own text, every field of it, for comparing two versions.

    Not `persist.as_markdown`: that is the card a person reads and it leaves
    the insight out, which is exactly the field most findings point into.
    """
    parts = [output.headline, output.insight, output.shared_facts, output.blind_spots]
    parts += [claim.claim for claim in output.claims]
    return "\n".join(p for p in parts if p)


def _as_output(draft: Synthesis) -> StorySynthesis:
    """The draft as the model returned it, rebuilt from the stored row.

    Perspectives are left out: the writer never produced them, they are attached
    from their own calls, and an assistant turn should contain what the
    assistant said.
    """
    sections = draft.sections or {}
    return StorySynthesis(
        language=draft.language,
        headline=draft.headline,
        insight=sections.get("insight", ""),
        shared_facts=sections.get("shared_facts", ""),
        blind_spots=sections.get("blind_spots", ""),
        claims=draft.claims or [],
    )


def _cards(draft: Synthesis) -> list[PerspectiveParagraph]:
    return [PerspectiveParagraph(**p) for p in (draft.sections or {}).get("perspectives", [])]


def _card_for(sentence: str | None, cards: list[PerspectiveParagraph]) -> int | None:
    """Index of the card a flagged sentence lives in, or None when it is body text."""
    if not sentence:
        return None
    needle = re.sub(r"\s+", " ", sentence).strip().casefold()
    for index, card in enumerate(cards):
        if needle in re.sub(r"\s+", " ", card.text).casefold():
            return index
    return None


def _revise_card(
    session: Session,
    *,
    story: Story,
    card: PerspectiveParagraph,
    issues: list[Issue],
    snapshot: dict[str, Any],
    language: Language,
    client: LlmClient,
    settings: Settings,
) -> PerspectiveParagraph | None:
    """One card, revised in the conversation that wrote it. None keeps the old card."""
    prompts = prompt_set()
    # A card reads all of its newsroom's pieces, so it is revised against all
    # of them. A commentary card reads only commentary either way: written
    # today when nothing else was there, or under the older one-card-per-kind
    # rule, when it was asked about the commentary alone.
    of_card = [
        e
        for e in snapshot["outlets"].get(card.outlet_slug, [])
        if not card.is_commentary or e.get("is_commentary")
    ]
    entries = pieces_for_card(of_card, settings.perspective_max_pieces) or of_card
    request = prompts.perspective_request(card.outlet_slug, entries, language) if entries else None
    if request is None:
        return None
    model = f"openai/{settings.model_synthesis}"
    template, _digest = load_prompt(REVISE_PERSPECTIVE_PROMPT)
    history = [
        # The card as the model answered it, not re-validated: an old card may
        # predate the schema's current bounds, and the assistant turn should
        # be what the assistant said.
        {"role": "assistant", "content": json.dumps({"text": card.text, "quote": card.quote})},
        {"role": "user", "content": render(template, objections=_objections(issues))},
    ]
    try:
        output, result = client.structured(
            model=model,
            system=SYSTEM,
            user=request.user,
            schema=ArticlePerspective,
            temperature=0.2,
            response_format="json_object" if is_scaleway(settings.llm_api_base) else "json_schema",
            history=history,
        )
    except Exception as exc:  # noqa: BLE001  # recorded in llm_call; the old card stands
        record(
            session, purpose="revise_perspective", model=model, subject_id=story.id, error=str(exc)
        )
        log.warning("revision.card_failed", story=story.slug, outlet=card.outlet_slug)
        return None
    record(session, purpose="revise_perspective", model=model, subject_id=story.id, result=result)
    kept, _changed = within_contract(card.text, output.text, [i.sentence or "" for i in issues])
    if not kept:
        log.info("revision.card_overreach", story=story.slug, outlet=card.outlet_slug)
        return None
    # Held to one piece's sentence like a fresh card's quote, and set in that
    # piece's language; a quote no piece carries is dropped, not the revision.
    quoted_in = (
        quote_language(output.quote, entries, settings.quote_max_words) if output.quote else None
    )
    return card.model_copy(
        update={
            "text": output.text,
            "quote": output.quote if quoted_in else None,
            "quote_language": quoted_in,
        }
    )


def _revise_body(
    session: Session,
    *,
    story: Story,
    output: StorySynthesis,
    issues: list[Issue],
    snapshot: dict[str, Any],
    language: Language,
    client: LlmClient,
    settings: Settings,
) -> StorySynthesis | None:
    """The body text revised in the writer's conversation, perspectives left empty.

    None on provider trouble, which is recorded where the asset counts it.
    """
    model = f"openai/{settings.model_synthesis}"
    coverage, _covered = prompting.coverage_summary(story)
    user = prompt_set().synthesis_user(
        story.kind,
        language,
        coverage=coverage,
        extracts=prompting.render_extracts(snapshot),
        earlier=prompting.render_earlier_steps(snapshot, language),
    )
    template, _digest = load_prompt(REVISE_PROMPT)
    history = [
        {"role": "assistant", "content": output.model_dump_json()},
        {"role": "user", "content": render(template, objections=_objections(issues))},
    ]
    try:
        revised, result = client.structured(
            model=model,
            system=system_prompt(story.kind),
            user=user,
            schema=StorySynthesis,
            temperature=0.2,
            history=history,
        )
    except Exception as exc:  # noqa: BLE001  # recorded in llm_call; the cards may still have changed
        record(session, purpose="revise", model=model, subject_id=story.id, error=str(exc))
        log.warning("revision.failed", story=story.slug, language=language.value)
        return None
    record(session, purpose="revise", model=model, subject_id=story.id, result=result)
    return revised.model_copy(update={"perspectives": []})


def revise_language(
    session: Session,
    *,
    story: Story,
    draft: Synthesis,
    issues: list[Issue],
    checks: guardrails.Checks,
    client: LlmClient,
    settings: Settings,
) -> Revised | None:
    """Revise one language's draft; persist the result as its next version.

    Returns None when nothing could be revised (provider trouble on every
    call), so the caller knows the draft set is unchanged.
    """
    language = draft.language
    snapshot = draft.input_snapshot
    cards = _cards(draft)
    by_card: dict[int, list[Issue]] = {}
    body_issues: list[Issue] = []
    for issue in issues:
        index = _card_for(issue.sentence, cards)
        if index is None:
            body_issues.append(issue)
        else:
            by_card.setdefault(index, []).append(issue)

    cards_revised = 0
    for index, card_issues in by_card.items():
        revised = _revise_card(
            session,
            story=story,
            card=cards[index],
            issues=card_issues,
            snapshot=snapshot,
            language=language,
            client=client,
            settings=settings,
        )
        if revised is not None:
            cards[index] = revised
            cards_revised += 1

    output = _as_output(draft)
    changed = 0
    if body_issues:
        revised_output = _revise_body(
            session,
            story=story,
            output=output,
            issues=body_issues,
            snapshot=snapshot,
            language=language,
            client=client,
            settings=settings,
        )
        if revised_output is not None:
            kept, changed = within_contract(
                body_text(output),
                body_text(revised_output),
                [i.sentence or "" for i in body_issues],
            )
            if kept:
                output = revised_output
            else:
                log.info(
                    "revision.overreach",
                    story=story.slug,
                    language=language.value,
                    changed=changed,
                    flagged=len(body_issues),
                )
                changed = 0

    if not cards_revised and not changed:
        return Revised(language.value, 0, 0, kept=False)

    output = output.model_copy(update={"perspectives": cards})
    report = checks.run(output, language)
    persist.persist(
        session,
        story=story,
        language=language,
        output=output,
        snapshot=snapshot,
        model=settings.model_synthesis,
        prompt_version=draft.prompt_version,
        report=report.as_dict(),
        ok=report.ok,
    )
    log.info(
        "revision.persisted",
        story=story.slug,
        language=language.value,
        changed=changed,
        cards=cards_revised,
        ok=report.ok,
    )
    return Revised(language.value, changed, cards_revised, kept=report.ok)


def revise_story(
    session: Session,
    *,
    story: Story,
    drafts: dict[str, Synthesis],
    blocks: dict[str, list[Issue]],
    client: LlmClient,
    settings: Settings,
) -> list[Revised]:
    """Revise every language the reviewer blocked. Returns what happened per language."""
    built = prompting.build_input(story, settings)
    if built is None:
        return []
    snapshot, sources = built
    _coverage, covered_languages = prompting.coverage_summary(story)
    checks = guardrails.Checks(
        sources=sources,
        foreign_outlet_names=prompting.foreign_outlet_names(session, set(sources)),
        covering=prompting.covering_outlets(snapshot),
        leans=prompting.outlet_leans(snapshot),
        covered_languages=covered_languages,
        quote_max_words=settings.quote_max_words,
        terms=prompting.quotable_terms(snapshot),
        term_languages=prompting.term_languages(snapshot),
        earlier=prompting.earlier_headlines(snapshot),
    )
    results: list[Revised] = []
    for code, issues in blocks.items():
        draft = drafts.get(code)
        if draft is None or not issues:
            continue
        revised = revise_language(
            session,
            story=story,
            draft=draft,
            issues=issues,
            checks=checks,
            client=client,
            settings=settings,
        )
        if revised is not None:
            results.append(revised)
    return results


__all__ = ["Revised", "body_text", "revise_language", "revise_story", "within_contract"]
