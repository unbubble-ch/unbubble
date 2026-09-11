"""The three state changes a reviewer can make, and nothing else.

Each opens its own session and returns the sentence a human should read, so a
terminal and a Telegram button report the same outcome. All three act on the
newest draft per language -- the set the reviewer was actually shown -- because
a decision about text nobody read is not a decision.
"""

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.models import Story, SynthesisReview
from unbubble_core.releases import ReleaseNotReadyError, release_story
from unbubble_pipeline.review.queue import newest_drafts


def approve_story(slug: str, reviewer: str, faithfulness: int | None = None) -> str:
    """Publish the newest draft per language and record who decided.

    `faithfulness` is optional because the decision is already binary: someone
    who does not think a synthesis is good enough does not approve it. A score
    on top asks the same question twice and slows a queue whose bottleneck is
    human attention (docs/project-status.md 9). It stays available for a deliberate grading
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
            # republish it, and docs/ARCHITECTURE.md 6 forbids a re-run changing a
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
        # story produced six of them, and the rolling average that docs/ARCHITECTURE.md 7.4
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
