"""What is waiting for a decision, counted one way.

The counting rule is the whole point of this module. A language awaits review
only when its newest unreviewed draft is newer than what is already published
in that language -- approving leaves superseded versions at `draft`, because
syntheses are append-only (docs/ARCHITECTURE.md 6), so "has a draft" re-queued every story
that had ever been approved: 54 stories reported where 12 were real, and the
draft offered was then older than the published one.

`newest_drafts` and `review_queue` therefore have to agree, and the Telegram
card's fingerprint is taken over exactly the set `approve_story` will publish.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.enums import ALL_LANGUAGES, StoryStatus, SynthesisStatus
from unbubble_core.models import Story, Synthesis
from unbubble_pipeline.synthesis.triage import already_triaged, llm_verdict


def newest_drafts(story: Story) -> dict[str, Synthesis]:
    """The newest *unreviewed* draft per language -- the exact set `approve` publishes.

    Shared with `show` on purpose. When the two disagreed, the reviewer read
    v11 and v12 of the same text and approved whichever the other function
    happened to pick.

    A draft only counts when it is newer than what is already published in that
    language. Approving publishes the newest draft and leaves the versions it
    superseded sitting at `draft` -- append-only syntheses are never rewritten
    (docs/ARCHITECTURE.md 6) -- so without this comparison an approved story came straight
    back into the queue carrying its own history, and the reviewer was asked to
    re-read work they had already signed off. Worse, the draft offered was then
    an *older* version than the published one, so approving it published stale
    text beside the good text and recorded a review of a decision nobody made.

    Comparing versions rather than filtering out any story with published
    syntheses keeps the case that matters: a prompt-improvement backfill writes
    v12 over a published v11, and that genuinely does need reviewing again.
    """
    published: dict[str, int] = {}
    drafts: dict[str, Synthesis] = {}
    for synthesis in story.syntheses:
        if synthesis.source_revision != story.source_revision:
            continue
        key = synthesis.language.value
        if synthesis.status == SynthesisStatus.PUBLISHED:
            published[key] = max(published.get(key, 0), synthesis.version)
        elif synthesis.status == SynthesisStatus.DRAFT and (
            key not in drafts or synthesis.version > drafts[key].version
        ):
            drafts[key] = synthesis
    return {key: draft for key, draft in drafts.items() if draft.version > published.get(key, 0)}


def standing_versions(story: Story) -> dict[str, Synthesis]:
    """The newest published version per language at the story's current sources.

    Beside `newest_drafts`, this completes a review set: a revision that
    rewrote one language leaves the other two standing as published versions,
    and the reviewer must see all three. A set assembled this way is what the
    release takes as well.
    """
    standing: dict[str, Synthesis] = {}
    for synthesis in story.syntheses:
        if synthesis.source_revision != story.source_revision:
            continue
        if synthesis.status != SynthesisStatus.PUBLISHED:
            continue
        key = synthesis.language.value
        if key not in standing or synthesis.version > standing[key].version:
            standing[key] = synthesis
    return standing


def awaiting_first_review(story: Story) -> bool:
    """Whether a story's first release is one review away.

    A candidate with no release, whose newest drafts cover every language at
    its current sources and carry no verdict yet: exactly what
    `triage_syntheses` reviews next, and under the alpha policy publishes.
    Tracking defers new members of such a story by one run
    (`tracking.hold_for_first_review`), because a member added now would make
    the drafts describe an older source set before the review reads them.
    Read through `newest_drafts` and `already_triaged`, so the hold and the
    review queue cannot disagree about which drafts are waiting.
    """
    if story.status != StoryStatus.CANDIDATE or story.published_release_id is not None:
        return False
    drafts = newest_drafts(story)
    if set(drafts) != {language.value for language in ALL_LANGUAGES}:
        return False
    return not already_triaged(drafts)


def draft_fingerprint(drafts: Mapping[str, Synthesis]) -> str:
    """A short digest of exactly which drafts were shown.

    A Telegram card is a photograph; its buttons act on whatever the database
    holds when they are tapped. That gap is not theoretical -- a story was queued
    with an empty Perspektiven section, the bug behind it was fixed, the story
    was re-synthesised, and the old card was still sitting in the chat with a
    "Reject" button that would now have rejected the *repaired* text and, with
    two prior attempts already recorded, locked the story out of re-synthesis
    for good.

    So the fingerprint travels in the callback data and is re-checked on the
    tap. Versions rather than ids, and every language rather than the maximum:
    one language moving on while another stands still has to register, and it
    would not if this were `max(version)`.

    Six hex characters, because the callback payload has 64 bytes to hold an
    action, a UUID and this.
    """
    material = ";".join(f"{code}={drafts[code].version}" for code in sorted(drafts))
    return hashlib.blake2s(material.encode(), digest_size=3).hexdigest()


@dataclass(frozen=True)
class QueueEntry:
    """One unit of review work: a story and the languages awaiting approval."""

    slug: str
    status: StoryStatus
    newsrooms: int
    languages: tuple[str, ...]
    #: The LLM triage's decision on exactly these drafts: 'approve', 'raise' or
    #: None when it has not run yet. With auto-publish on, only 'raise' reaches
    #: a human; `reason` is its one-line summary for the top of the card.
    verdict: str | None = None
    reason: str | None = None
    issues: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        """Already published, i.e. this review would *re*-publish a newer draft.

        A candidate has passed the gate too -- the gate creates every promoted
        story as CANDIDATE and approval is what publishes it -- so `ready` is
        not "qualified", only "already live". Callers that want everything a
        reviewer may publish must not filter on it.
        """
        return self.status == StoryStatus.PUBLISHED


def review_queue(
    session: Session, *, ready_only: bool = False, raised_only: bool = False
) -> list[QueueEntry]:
    """Stories awaiting approval, most-covered first, retracted ones excluded.

    Shared by the CLI and the Telegram bot so both count work the same way:
    one unit per story and language, which is what `approve_story` publishes.
    """
    # Highest draft and highest published version per story and language, so the
    # queue can apply the same rule as `newest_drafts`: a language is awaiting
    # review only when an unreviewed draft is newer than what is already
    # published. Counting any story with a draft re-queued every story that had
    # ever been approved, because approving leaves the superseded versions at
    # `draft` by design.
    rows = session.execute(
        select(
            Story.slug,
            Story.status,
            Story.newsroom_count,
            Synthesis.language,
            func.max(Synthesis.version).filter(Synthesis.status == SynthesisStatus.DRAFT),
            func.max(Synthesis.version).filter(Synthesis.status == SynthesisStatus.PUBLISHED),
        )
        .join(Synthesis, Synthesis.story_id == Story.id)
        .where(
            Story.status != StoryStatus.RETRACTED,
            Synthesis.source_revision == Story.source_revision,
        )
        .group_by(Story.slug, Story.status, Story.newsroom_count, Synthesis.language)
    ).all()

    grouped: dict[str, dict[str, Any]] = {}
    for slug, status, newsrooms, language, newest_draft, newest_published in rows:
        if newest_draft is None or newest_draft <= (newest_published or 0):
            continue
        entry = grouped.setdefault(
            slug, {"status": status, "newsrooms": newsrooms, "languages": []}
        )
        entry["languages"].append(language.value)

    # The triage verdict on exactly the drafts a human would be shown. Loaded
    # per story rather than joined above, because "newest draft per language"
    # is a Python rule (`newest_drafts`) and the verdict must be read off those
    # rows and no others.
    verdicts: dict[str, tuple[str, dict[str, Any]] | None] = {}
    if grouped:
        stories = session.scalars(
            select(Story)
            .options(selectinload(Story.syntheses).selectinload(Synthesis.reviews))
            .where(Story.slug.in_(grouped))
        )
        for story in stories:
            verdicts[story.slug] = llm_verdict(newest_drafts(story))
    entries = []
    for slug, data in grouped.items():
        found = verdicts.get(slug)
        verdict, notes = found if found else (None, {})
        entries.append(
            QueueEntry(
                slug=slug,
                status=data["status"],
                newsrooms=int(data["newsrooms"]),
                languages=tuple(sorted(data["languages"])),
                verdict=verdict,
                reason=notes.get("summary"),
                issues=tuple(
                    i["text"] for i in notes.get("issues", []) if i.get("severity") == "block"
                ),
            )
        )
    entries.sort(key=lambda e: (not e.ready, -e.newsrooms, e.slug))
    if ready_only:
        entries = [e for e in entries if e.ready]
    if raised_only:
        entries = [e for e in entries if e.verdict == "raise"]
    return entries
