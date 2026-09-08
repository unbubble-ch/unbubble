"""``python -m unbubble_pipeline.review`` -- approve syntheses for publication.

Launch runs in "a human approves everything" mode (CLAUDE.md 7.4). Phase 6
wraps this in a UI; the action itself belongs here, because publishing is a
state change on the data and not a property of the interface.

    review                     list stories awaiting approval
    review show <slug> [--all] the newest draft per language (--all: every version)
    review approve <slug> [--reviewer NAME] [--faithfulness 1-5]
    review reject <slug> --note "..."

Approving records a ``synthesis_review`` row, so the rolling faithfulness
average that later governs auto-publish is built from real judgements rather
than reconstructed afterwards.
"""

import hashlib
import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.models import Story, Synthesis, SynthesisReview
from unbubble_core.releases import ReleaseNotReadyError, release_story


def newest_drafts(story: Story) -> dict[str, Synthesis]:
    """The newest *unreviewed* draft per language -- the exact set `approve` publishes.

    Shared with `show` on purpose. When the two disagreed, the reviewer read
    v11 and v12 of the same text and approved whichever the other function
    happened to pick.

    A draft only counts when it is newer than what is already published in that
    language. Approving publishes the newest draft and leaves the versions it
    superseded sitting at `draft` -- append-only syntheses are never rewritten
    (CLAUDE.md 6) -- so without this comparison an approved story came straight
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
    from unbubble_pipeline.synthesis.triage import llm_verdict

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


def _drafts_by_story() -> None:
    """Print the queue. The counting rules live in `review_queue`."""
    with session_scope() as session:
        entries = review_queue(session)
        if not entries:
            print("nothing awaiting review")
            return
        print(f"{'newsrooms':>9} {'langs':>6} {'status':10} {'triage':8} slug")
        for entry in entries:
            print(
                f"{entry.newsrooms:>9} {len(entry.languages):>6} "
                f"{entry.status.value:10} {entry.verdict or '-':8} {entry.slug}"
            )
            if entry.verdict == "raise" and entry.reason:
                print(f"{'':37} -> {entry.reason}")
        ready = sum(1 for entry in entries if entry.ready)
        print(f"\n{ready} published stories awaiting review, {len(entries) - ready} candidates")
        rejected = session.scalar(
            select(func.count())
            .select_from(Synthesis)
            .where(Synthesis.status == SynthesisStatus.REJECTED)
        )
        print(f"{rejected} syntheses were rejected by the mechanical guardrails")


def _show(slug: str, show_all: bool = False) -> None:
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return
        print(f"/{story.slug}  {story.article_count} Artikel, {story.newsroom_count} Redaktionen")
        print(f"languages: {story.language_coverage}  status: {story.status.value}\n")

        # Exactly what `approve` would publish: the newest draft per language.
        # Printing the whole history meant reading v12 and v11 of the same
        # German text back to back and working out which one approving would
        # actually take.
        newest = newest_drafts(story)
        if not newest:
            print("no drafts awaiting review (pass --all to read every version)")
        superseded = sum(
            1
            for candidate in story.syntheses
            if candidate.status == SynthesisStatus.DRAFT
            and newest.get(candidate.language.value) is not candidate
        )
        if superseded and not show_all:
            print(f"({superseded} older draft versions hidden; --all to see them)\n")

        shown = (
            sorted(story.syntheses, key=lambda s: (s.language.value, -s.version))
            if show_all
            else sorted(newest.values(), key=lambda s: s.language.value)
        )
        for synthesis in shown:
            print("=" * 72)
            print(
                f"[{synthesis.language.value}] v{synthesis.version} "
                f"{synthesis.status.value}  prompt={synthesis.prompt_version}"
            )
            if synthesis.validation_report and not synthesis.validation_report.get("ok"):
                print(f"  guardrails: {synthesis.validation_report.get('errors')}")
            print(synthesis.output_md)
            print()


def approve_story(slug: str, reviewer: str, faithfulness: int | None = None) -> str:
    """Publish the newest draft per language and record who decided.

    `faithfulness` is optional because the decision is already binary: someone
    who does not think a synthesis is good enough does not approve it. A score
    on top asks the same question twice and slows a queue whose bottleneck is
    human attention (CLAUDE.md 9). It stays available for a deliberate grading
    pass, and the signal that governs auto-publish is the rolling approval rate.
    """
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            return f"no story {slug!r}"
        if story.status == StoryStatus.RETRACTED:
            # A retraction is a decision already taken; approving would quietly
            # republish it, and CLAUDE.md 6 forbids a re-run changing a
            # published story out from under its URL.
            return f"/{slug} is retracted; approving would republish it. Refusing."
        # Only the newest draft per language: approving an older version would
        # publish text a later run already improved on.
        newest = newest_drafts(story)
        if not newest:
            return f"/{slug}: no drafts to approve"
        for synthesis in newest.values():
            synthesis.status = SynthesisStatus.PUBLISHED
            session.add(
                SynthesisReview(
                    synthesis_id=synthesis.id,
                    reviewer=reviewer,
                    faithfulness=faithfulness,
                    notes="approved",
                )
            )
        try:
            release = release_story(session, story, newest, allow_held=True)
        except ReleaseNotReadyError as exc:
            session.rollback()
            return f"/{slug}: not released: {exc}"
        return (
            f"/{slug}: published {len(newest)} syntheses "
            f"({', '.join(sorted(newest))}) as release {release.version}"
        )


def reject_story(slug: str, reviewer: str, note: str) -> str:
    with session_scope() as session:
        story = session.scalar(
            select(Story).options(selectinload(Story.syntheses)).where(Story.slug == slug)
        )
        if story is None:
            return f"no story {slug!r}"
        # Symmetric with `approve_story`: the reviewer judged the newest draft
        # per language, which is what `show` displayed. Superseded drafts are
        # closed out too -- leaving them open would offer text nobody will ever
        # publish -- but they get no review row, because nobody read them.
        #
        # This matters for more than tidiness. Rejecting wrote one
        # faithfulness-1 row per draft, so a single decision about the Thusis
        # story produced six of them, and the rolling average that CLAUDE.md 7.4
        # uses to decide when auto-publish is safe was being weighted by how many
        # stale drafts a story happened to have rather than by anyone's opinion.
        judged = newest_drafts(story)
        reviewed = superseded = 0
        for synthesis in story.syntheses:
            if synthesis.status != SynthesisStatus.DRAFT:
                continue
            synthesis.status = SynthesisStatus.REJECTED
            if judged.get(synthesis.language.value) is synthesis:
                session.add(
                    SynthesisReview(
                        synthesis_id=synthesis.id,
                        reviewer=reviewer,
                        # Not a 1. A rejection says "not good enough", not "as
                        # unfaithful as it is possible to be", and writing the
                        # bottom of the scale made the average a statement
                        # nobody made.
                        faithfulness=None,
                        notes=note,
                    )
                )
                reviewed += 1
            else:
                superseded += 1
        # The story is held, not retracted: the next prompt version gets a go.
        story.status = StoryStatus.HELD
        tail = f", {superseded} superseded" if superseded else ""
        return f"/{slug}: rejected {reviewed} syntheses{tail}, story held"


def unpublish_story(slug: str, reviewer: str, note: str) -> str:
    """Retract without deleting history; automated pipelines cannot revive it."""
    if not note.strip():
        raise ValueError("Unpublishing requires a reason")
    with session_scope() as session:
        story = session.scalar(
            select(Story)
            .options(selectinload(Story.syntheses))
            .where(Story.slug == slug)
            .with_for_update()
        )
        if story is None:
            return f"no story {slug!r}"
        for synthesis in story.syntheses:
            if synthesis.status == SynthesisStatus.PUBLISHED:
                session.add(
                    SynthesisReview(
                        synthesis_id=synthesis.id,
                        reviewer=reviewer,
                        verdict="raise",
                        notes=f"Retracted: {note}",
                    )
                )
        story.status = StoryStatus.RETRACTED
        return f"/{slug}: retracted; publication history preserved"


def main() -> int:
    args: list[str] = sys.argv[1:]
    options: dict[str, Any] = {}
    positional: list[str] = []
    index = 0
    while index < len(args):
        if args[index].startswith("--"):
            options[args[index][2:]] = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        else:
            positional.append(args[index])
            index += 1

    command = positional[0] if positional else "list"
    reviewer = str(options.get("reviewer", "cli"))
    if command == "feedback":
        with session_scope() as session:
            rows = session.execute(
                select(Story.slug, Synthesis.language, Synthesis.version, SynthesisReview.notes)
                .join(Synthesis, Synthesis.story_id == Story.id)
                .join(SynthesisReview, SynthesisReview.synthesis_id == Synthesis.id)
                .where(SynthesisReview.reviewer == "alpha:feedback")
                .order_by(SynthesisReview.created_at.desc())
                .limit(50)
            )
            for slug, language, version, notes in rows:
                print(
                    json.dumps(
                        {
                            "slug": slug,
                            "language": language.value,
                            "version": version,
                            "feedback": notes,
                        },
                        ensure_ascii=False,
                    )
                )
    elif command == "list":
        _drafts_by_story()
    elif command == "show" and len(positional) > 1:
        _show(positional[1], show_all="all" in options)
    elif command == "approve" and len(positional) > 1:
        # Optional, and no default. The old default of 4 is why all 137 early
        # reviews carried exactly 4 -- a constant that looked like evidence.
        # Absent means "approved, ungraded", which is the honest record of a
        # one-click decision.
        score: int | None = None
        if "faithfulness" in options:
            score = int(options["faithfulness"])
            if not 1 <= score <= 5:
                print(f"--faithfulness must be 1-5, got {score}")
                return 2
        print(approve_story(positional[1], reviewer, score))
    elif command == "unpublish" and len(positional) > 1:
        note = str(options.get("note", "")).strip()
        if not note:
            print("unpublish requires --note with a reason")
            return 2
        print(unpublish_story(positional[1], reviewer, note))
    elif command == "reject" and len(positional) > 1:
        print(reject_story(positional[1], reviewer, str(options.get("note", "rejected via CLI"))))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
