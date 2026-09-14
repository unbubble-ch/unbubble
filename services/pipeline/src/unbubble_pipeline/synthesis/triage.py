"""LLM triage: read every fresh synthesis against its sources, publish the ones
with nothing to raise, hand the rest to a human with the reason attached.

Owner's decision of 2026-08-28. "A human approves everything" (docs/ARCHITECTURE.md 7.4)
was the right launch policy for thirty stories a day and impossible at three
hundred: the queue held 208 stories the morning after a bulk approval. The
mechanical guardrails (`llm/validation.py`) stay the hard floor -- a
hallucinated outlet or a moved quote never gets this far. What this adds is
judgement over the things a regex cannot see: a claim the extracts do not
support, a newsroom characterised against its own text, unbubble judging in
its own voice, a blind spot the coverage list contradicts.

The verdict is recorded per draft in `synthesis_review` with reviewer
``llm:<model>`` and `verdict` 'approve' or 'raise'; `notes` carries the issues
as JSON so the Telegram card can print them. With `review_auto_publish` on, an
approved story is published exactly as `review.approve_story` would publish it.
Off, the triage still runs and the card still shows its notes, but nothing
publishes without a tap.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.llm.client import LlmClient, LlmError, is_scaleway
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.models import Story, Synthesis, SynthesisReview
from unbubble_pipeline.synthesis.ledger import record
from unbubble_pipeline.synthesis.prompting import coverage_breakdown

log = structlog.get_logger(__name__)

PROMPT = "review"
SYSTEM = (
    "Du bist eine sorgfältige, knappe Qualitätskontrolle. Du antwortest ausschliesslich "
    "mit JSON nach dem vorgegebenen Schema."
)
REVIEWER_PREFIX = "llm:"
LANGUAGES = ("de", "fr", "it")


class Issue(BaseModel):
    severity: Literal["block", "note"]
    text: str = Field(min_length=1, max_length=400)


class LanguageVerdict(BaseModel):
    issues: list[Issue] = Field(default_factory=list)


class ReviewVerdict(BaseModel):
    """What the reviewer returns. One entry per language it was shown."""

    de: LanguageVerdict | None = None
    fr: LanguageVerdict | None = None
    it: LanguageVerdict | None = None
    summary: str = Field(min_length=1, max_length=400)

    def blocking(self) -> dict[str, list[str]]:
        """Blocking issues by language; empty when the story may publish."""
        out: dict[str, list[str]] = {}
        for code in LANGUAGES:
            verdict = getattr(self, code)
            if verdict is None:
                continue
            texts = [i.text for i in verdict.issues if i.severity == "block"]
            if texts:
                out[code] = texts
        return out

    @property
    def approve(self) -> bool:
        return not self.blocking()


@dataclass(frozen=True)
class TriageOutcome:
    slug: str
    verdict: str  # 'approve' | 'raise'
    published: bool
    summary: str


def reviewer_name(model: str) -> str:
    return f"{REVIEWER_PREFIX}{model}"


def already_triaged(drafts: dict[str, Synthesis]) -> bool:
    """True when every draft in the set already carries an LLM verdict.

    Keyed on the exact draft rows, so a re-synthesised story is triaged again
    while a story whose drafts have not changed is not re-read every hour.
    """
    return all(
        any(r.reviewer.startswith(REVIEWER_PREFIX) for r in draft.reviews)
        for draft in drafts.values()
    )


def _entry_lines(entry: dict[str, Any]) -> list[str]:
    """One article's heading and Stage 1 fields, as the reviewer reads them.

    An absent field is left out rather than printed empty: the reviewer is
    checking the synthesis against the evidence, and a blank line asserts that
    the extraction found nothing when it may simply never have been asked.
    """
    kind = "Kommentar" if entry.get("is_commentary") else "Bericht"
    lines = [
        (
            f"### {entry.get('outlet_name')} ({entry.get('language')}, "
            f"{entry.get('lean_bucket')}, {kind})"
        ),
        f"Titel: {entry.get('title')}",
    ]
    extraction = entry.get("extraction") or {}
    for key in ("frame", "tone", "key_claims", "notable_quote", "omissions", "diction"):
        value = extraction.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list):
            lines.append(f"{key}:")
            lines.extend(f"  - {item}" for item in value)
        else:
            lines.append(f"{key}: {value}")
    lines.append("")
    return lines


def _extracts_block(snapshot: dict[str, Any]) -> str:
    lines: list[str] = []
    for entries in snapshot.get("outlets", {}).values():
        for entry in entries:
            lines.extend(_entry_lines(entry))
    return "\n".join(lines).strip()


def _syntheses_block(drafts: dict[str, Synthesis]) -> str:
    parts: list[str] = []
    for code in LANGUAGES:
        draft = drafts.get(code)
        if draft is None:
            continue
        parts.append(f"## [{code.upper()}] v{draft.version}\n\n{draft.output_md.strip()}")
    return "\n\n".join(parts)


def build_input(story: Story, drafts: dict[str, Synthesis]) -> tuple[str, str]:
    """The rendered user prompt and the prompt version hash."""
    template, prompt_version = load_prompt(PROMPT)
    any_draft = next(iter(drafts.values()))
    coverage, _regions = coverage_breakdown(story)
    user = render(
        template,
        headline=any_draft.headline,
        coverage=coverage,
        extracts=_extracts_block(any_draft.input_snapshot),
        syntheses=_syntheses_block(drafts),
    )
    return user, prompt_version


def _is_triageable(story: Story, drafts: dict[str, Synthesis]) -> bool:
    """Whether these drafts are the current, reviewable set for this story.

    A held or retracted story is never revived by a review, and a draft set that
    is partly published or describes an older source revision is not what the
    reviewer would be looking at.
    """
    if story.status in (StoryStatus.HELD, StoryStatus.RETRACTED):
        return False
    if not drafts or any(d.status != SynthesisStatus.DRAFT for d in drafts.values()):
        return False
    return all(d.source_revision == story.source_revision for d in drafts.values())


def _publish_alpha(session: Session, story: Story, drafts: dict[str, Synthesis]) -> None:
    """Publish and record why, independently of the fallible advisory verdict.

    Only technically validated DRAFT rows reach here, and a hold has already
    been excluded, so nothing here can revive one.
    """
    for draft in drafts.values():
        draft.status = SynthesisStatus.PUBLISHED
        session.add(
            SynthesisReview(
                synthesis_id=draft.id,
                reviewer="policy:private_alpha",
                verdict="approve",
                notes=json.dumps({"policy": "private_alpha", "review": "advisory"}),
            )
        )
    story.status = StoryStatus.PUBLISHED


def _review_unavailable(
    session: Session,
    story: Story,
    drafts: dict[str, Synthesis],
    model_name: str,
    *,
    alpha: bool,
) -> TriageOutcome | None:
    """What happens when the reviewer could not be asked.

    Never publishes on its own and never raises: outside private alpha the
    answer is silence, because "I could not check this" is not a reason a
    human could act on, and the queue would otherwise fill with stories
    carrying none.
    """
    if not alpha:
        return None
    _record_alpha_review_failure(session, drafts, model_name)
    return TriageOutcome(story.slug, "approve", True, "Published; advisory review failed")


def triage_story(
    session: Session,
    story: Story,
    drafts: dict[str, Synthesis],
    client: LlmClient,
    settings: Settings,
    *,
    advisory_enabled: bool = True,
) -> TriageOutcome | None:
    """Review one story's newest drafts; publish on approve if allowed.

    Private alpha publishes valid drafts independently of advisory review.
    In reviewed mode, returns None when the model call failed; the story
    stays un-triaged and the next run tries again. A failed review must never
    publish and must never raise: silence to the human is the correct reading
    of "I could not check this", because the queue would otherwise fill with
    stories carrying no reason.
    """
    if not _is_triageable(story, drafts):
        return None
    # A single-voice story is one newsroom's judgement wearing our badge, and
    # this review compares a synthesis with its sources, which cannot tell a
    # perspective from a daily digest: one such digest was published as a
    # unique perspective on 2026-09-07. So a person releases these under every
    # policy (docs/decisions/0011); the verdict is still recorded for the card.
    unattended = not (len(story.story_articles) == 1 and not settings.singleton_auto_publish)
    if not unattended:
        log.info("triage.singleton_awaits_human", story=story.slug)
    alpha = settings.release_policy == "private_alpha" and unattended
    if alpha:
        _publish_alpha(session, story, drafts)
    model_name = settings.model_review or settings.model_synthesis
    if alpha and not advisory_enabled:
        _record_alpha_review_failure(session, drafts, model_name)
        return TriageOutcome(
            story.slug, "approve", True, "Published; advisory review budget exhausted"
        )
    model = f"openai/{model_name}"
    user, prompt_version = build_input(story, drafts)
    try:
        verdict, result = client.structured(
            model=model,
            system=SYSTEM,
            user=user,
            schema=ReviewVerdict,
            temperature=0.0,
            response_format="json_object" if is_scaleway(settings.llm_api_base) else "json_schema",
        )
    except LlmError as exc:
        record(session, purpose="review", model=model, subject_id=story.id, error=str(exc))
        return _review_unavailable(session, story, drafts, model_name, alpha=alpha)
    except Exception as exc:  # noqa: BLE001  # recorded in llm_call and counted by the asset, which raises when nothing worked
        record(session, purpose="review", model=model, subject_id=story.id, error=str(exc))
        log.warning("triage.provider_error", story=story.slug, error=str(exc)[:200])
        return _review_unavailable(session, story, drafts, model_name, alpha=alpha)
    record(session, purpose="review", model=model, subject_id=story.id, result=result)

    blocking = verdict.blocking()
    decision = "approve" if verdict.approve else "raise"
    publish = alpha or (verdict.approve and settings.review_auto_publish and unattended)
    for code, draft in drafts.items():
        per_language = getattr(verdict, code)
        notes = {
            "release_policy": settings.release_policy,
            "summary": verdict.summary,
            "issues": [i.model_dump() for i in per_language.issues] if per_language else [],
            "blocking_languages": sorted(blocking),
            "prompt_version": prompt_version,
        }
        session.add(
            SynthesisReview(
                synthesis_id=draft.id,
                reviewer=reviewer_name(model_name),
                verdict=decision,
                notes=json.dumps(notes, ensure_ascii=False),
            )
        )
        if publish:
            draft.status = SynthesisStatus.PUBLISHED
    if publish:
        story.status = StoryStatus.PUBLISHED
    return TriageOutcome(
        slug=story.slug, verdict=decision, published=publish, summary=verdict.summary
    )


def _record_alpha_review_failure(
    session: Session, drafts: dict[str, Synthesis], model: str
) -> None:
    for draft in drafts.values():
        session.add(
            SynthesisReview(
                synthesis_id=draft.id,
                reviewer=reviewer_name(model),
                verdict="raise",
                notes=json.dumps(
                    {"release_policy": "private_alpha", "review_failed": True, "advisory": True}
                ),
            )
        )


def llm_verdict(drafts: dict[str, Synthesis]) -> tuple[str, dict[str, Any]] | None:
    """The LLM's decision on this exact draft set: ('approve'|'raise', notes) or None.

    'raise' wins over 'approve' across languages; the notes returned are those
    of a raised language when there is one, so the card leads with the reason.
    """
    found: tuple[str, dict[str, Any]] | None = None
    for draft in drafts.values():
        for review in draft.reviews:
            if not review.reviewer.startswith(REVIEWER_PREFIX) or review.verdict is None:
                continue
            notes = json.loads(review.notes) if review.notes else {}
            if review.verdict == "raise":
                return "raise", notes
            found = found or (review.verdict, notes)
    return found
