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
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field, field_validator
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


#: The ways the reviewer says "I checked this and it is fine" inside an entry
#: it nevertheless filed as a problem. Matched against the entry's closing
#: clause only, so a real finding that merely *mentions* a correct part
#: ("... ist korrekt, aber die Zahl fehlt") is kept.
_NO_PROBLEM = re.compile(
    r"(kein problem|kein blockierendes problem|kein widerspruch|ist korrekt|ist zulässig|"
    r"zulässig|korrekt|belegt|stimmt überein|entspricht dem extrakt)\s*[.!]?\s*$",
    re.IGNORECASE,
)

#: Phrases that cancel the entry wherever they stand, because they only ever
#: mean "this is not a finding": the reviewer telling itself the sentence
#: matches the list and filing it anyway. Re-reviewed 40 stories on
#: 2026-09-15 with the prompt that forbids the shape: 8 of 123 blocks still
#: carried one of these, none of them a problem, several continuing with the
#: connotation the sentence «suggeriert». Deliberately narrower than
#: `_NO_PROBLEM`: «ist korrekt» or «zulässig» mid-text can introduce a real
#: objection («das ist zulässig. Allerdings fehlt die Perspektive zu RTS») and
#: is left to the closing-clause rule.
_SELF_CANCELLING = re.compile(
    r"kein eintrag|kein (blockierendes )?problem|"
    r"widerspricht (der|den) (abdeckungs)?(liste|quellen|extrakten?) nicht|"
    r"darf nicht beanstandet werden|nicht zu beanstanden",
    re.IGNORECASE,
)


def concludes_no_problem(text: str) -> bool:
    """Whether an issue's text says, at its end or in so many words, that there is none."""
    stripped = text.strip()
    return bool(_NO_PROBLEM.search(stripped) or _SELF_CANCELLING.search(stripped))


class Issue(BaseModel):
    severity: Literal["block", "note"]
    text: str = Field(min_length=1, max_length=400)
    #: The offending words, copied from the version under review. A block
    #: that cannot point at a sentence is an impression, not a finding, and
    #: `grounded` drops it; the model that raised 98% of stories produced
    #: most of its blocks without one.
    sentence: str | None = None


#: Entries the reviewer may file per language. The prompt asks for the most
#: important first and at most six; the verdict that hit the token bound on
#: 2026-09-15 had filed dozens. Enforced here rather than as JSON-schema
#: `maxItems`, which a constrained decoder fills to the brim the way it filled
#: `maxLength` on the cards.
MAX_ISSUES_PER_LANGUAGE = 6


class LanguageVerdict(BaseModel):
    issues: list[Issue] = Field(default_factory=list)

    @field_validator("issues")
    @classmethod
    def _most_important_first(cls, value: list[Issue]) -> list[Issue]:
        return value[:MAX_ISSUES_PER_LANGUAGE]


class ReviewVerdict(BaseModel):
    """What the reviewer returns. One entry per language it was shown."""

    de: LanguageVerdict | None = None
    fr: LanguageVerdict | None = None
    it: LanguageVerdict | None = None
    summary: str = Field(min_length=1, max_length=400)

    def blocking(self) -> dict[str, list[str]]:
        """Blocking issues by language; empty when the story may publish.

        An entry whose own text concludes there is nothing wrong is not an
        issue, whatever severity the model attached to it. Measured over one
        week of production reviews, 503 of 13076 `block` entries ended in
        «kein Problem», «ist korrekt» or «zulässig» -- the reviewer narrating
        a check it had passed -- and each one raised a story. The prompt
        forbids the shape; this is the rule that holds when the prompt does not.
        """
        out: dict[str, list[str]] = {}
        for code in LANGUAGES:
            verdict = getattr(self, code)
            if verdict is None:
                continue
            texts = [
                i.text
                for i in verdict.issues
                if i.severity == "block" and not concludes_no_problem(i.text)
            ]
            if texts:
                out[code] = texts
        return out

    @property
    def approve(self) -> bool:
        return not self.blocking()

    def grounded(self, drafts: Mapping[str, str]) -> ReviewVerdict:
        """The same verdict with every ungrounded block demoted to a note.

        ``drafts`` maps a language to the text the reviewer was shown. A block
        stays a block only if its ``sentence`` is at least twelve characters
        long and occurs in that language's text, whitespace and case aside.
        Everything else is kept as a note: visible on the card, no longer a
        reason to raise.
        """
        updated: dict[str, LanguageVerdict | None] = {}
        for code in LANGUAGES:
            verdict = getattr(self, code)
            if verdict is None:
                updated[code] = None
                continue
            haystack = _normalise(drafts.get(code, ""))
            issues = []
            for issue in verdict.issues:
                if issue.severity == "block" and not _grounded_in(issue.sentence, haystack):
                    issue = issue.model_copy(update={"severity": "note"})
                issues.append(issue)
            updated[code] = LanguageVerdict(issues=issues)
        return self.model_copy(update=updated)


def _normalise(text: str) -> str:
    return " ".join(text.split()).casefold()


def _grounded_in(sentence: str | None, haystack: str) -> bool:
    if not sentence:
        return False
    needle = _normalise(sentence)
    return len(needle) >= 12 and needle in haystack


@dataclass(frozen=True)
class TriageOutcome:
    slug: str
    verdict: str  # 'approve' | 'raise'
    published: bool
    summary: str
    #: The grounded blocking issues per language, sentences included: what a
    #: revision has to change. Empty on approve and when no review ran.
    blocks: dict[str, list[Issue]] = field(default_factory=dict)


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
    # The measured side is what the reviewer checks statements about measured
    # positions against; an unrated title says so rather than printing None.
    lean = entry.get("lean_bucket") or "nicht eingestuft"
    lines = [
        f"### {entry.get('outlet_name')} ({entry.get('language')}, {lean}, {kind})",
        f"Titel: {entry.get('title')}",
    ]
    extraction = entry.get("extraction") or {}
    # What the writer had to work with. A missing perspective for a source
    # that only ever had a preview is the pipeline declining to guess, not an
    # omission, and the reviewer cannot tell the two apart without this line.
    scope = (extraction.get("input") or {}).get("scope")
    if scope:
        lines.append(f"Textgrundlage: {_SCOPE_LABELS.get(str(scope), str(scope))}")
    for key in ("frame", "tone", "key_claims", "notable_quote", "omissions", "diction"):
        value = extraction.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list):
            lines.append(f"{key}:")
            lines.extend(f"  - {item}" for item in value)
        else:
            lines.append(f"{key}: {value}")
    # The perspective cards are written from these findings, not from the
    # key claims. Reviewed without them, 2350 of 13076 blocking entries in one
    # week called a card "not in the extract" for describing exactly what the
    # findings describe -- narrator voice, emphasis, attribution.
    framing = extraction.get("framing")
    if framing:
        lines.append(
            "Framing-Befunde (Inferenzen aus dem Text; Grundlage der Perspektive dieser "
            f"Redaktion): {json.dumps(framing, ensure_ascii=False, sort_keys=True)}"
        )
    lines.append("")
    return lines


_SCOPE_LABELS = {
    "retrieved_text": "Volltext",
    "teaser_or_title": "nur Vorschau (Titel und Teaser)",
    "public_preview": "nur öffentliche Vorschau",
    "truncated_text": "gekürzter Text",
    "full_text": "Volltext",
}


def _extracts_block(snapshot: dict[str, Any]) -> str:
    lines: list[str] = []
    for entries in snapshot.get("outlets", {}).values():
        for entry in entries:
            lines.extend(_entry_lines(entry))
    return "\n".join(lines).strip()


def reviewed_text(draft: Synthesis) -> str:
    """Everything of a draft the reviewer reads, and a block must quote from.

    `output_md` is the document a person reads on the card, and it never held
    the insight: the page renders «Was auffällt» from the structured field. So
    the reviewer was handed shared facts, cards and blind spots and never the
    flagship paragraph, and a block quoting an insight sentence was demoted for
    quoting text the reviewer "had not seen". Found 2026-09-15 while building
    the revision loop, whose contract check compared the wrong text for the
    same reason. One rendering here, for both the prompt and the grounding.
    """
    insight = (getattr(draft, "sections", None) or {}).get("insight") or ""
    text = draft.output_md.strip()
    if insight.strip():
        text = f"{text}\n\n## Was auffällt\n\n{insight.strip()}"
    return text


def _syntheses_block(drafts: dict[str, Synthesis]) -> str:
    parts: list[str] = []
    for code in LANGUAGES:
        draft = drafts.get(code)
        if draft is None:
            continue
        parts.append(f"## [{code.upper()}] v{draft.version}\n\n{reviewed_text(draft)}")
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
    contains a rejected version or describes an older source revision is not
    what the reviewer would be looking at.
    """
    if story.status in (StoryStatus.HELD, StoryStatus.RETRACTED):
        return False
    # A revision round reviews the revised languages beside the standing
    # drafts of the others, which the previous round may already have
    # published under the alpha policy; a rejected draft is never reviewed.
    if not drafts or any(d.status == SynthesisStatus.REJECTED for d in drafts.values()):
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
    revision_round: int = 0,
) -> TriageOutcome | None:
    """Review one story's newest drafts; publish on approve if allowed.

    ``revision_round`` is how many revisions these drafts have been through,
    recorded with the verdict so the loop's effect can be measured.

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

    verdict = verdict.grounded({code: reviewed_text(draft) for code, draft in drafts.items()})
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
            "revision_round": revision_round,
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
        slug=story.slug,
        verdict=decision,
        published=publish,
        summary=verdict.summary,
        blocks={
            code: [
                i
                for i in getattr(verdict, code).issues
                if i.severity == "block" and not concludes_no_problem(i.text)
            ]
            for code in blocking
            if getattr(verdict, code) is not None
        },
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
