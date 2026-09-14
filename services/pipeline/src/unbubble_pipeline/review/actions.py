"""The state changes a reviewer can make, and nothing else.

Each opens its own session and returns the sentence a human should read, so a
terminal and a Telegram button report the same outcome. The three review
verdicts act on the newest draft per language -- the set the reviewer was
actually shown -- because a decision about text nobody read is not a decision.
The fourth, merging, acts on whole stories and is the only way two live
stories ever become one (docs/decisions/0011).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.models import Article, Story, StoryArticle, StoryMerge, SynthesisReview
from unbubble_core.releases import ReleaseNotReadyError, release_story
from unbubble_pipeline.clustering.stories import attach_articles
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


def fold_story(session: Session, loser: Story, keeper: Story, *, reviewer: str, note: str) -> int:
    """Fold ``loser`` into ``keeper``; return how many articles the keeper gained.

    The loser keeps its row, its slug and every release it ever had: the slug
    now leads readers to the keeper, and nothing that was published is
    rewritten (rule 7). Its working members move into the keeper through the
    ordinary revision path, so the keeper is re-synthesised and re-released
    with the wider coverage rather than patched. The merge is recorded with
    who took it and why, in the table that used to hold proposals nobody read.
    """
    members = [link.article for link in keeper.story_articles]
    gained = attach_articles(
        session, keeper, [link.article for link in loser.story_articles], members=members
    )
    loser.status = StoryStatus.MERGED
    loser.merged_into_id = keeper.id
    session.add(
        StoryMerge(
            from_story_id=loser.id,
            into_story_id=keeper.id,
            reason=f"merged by {reviewer}: {note}",
        )
    )
    return gained


def merge_story(from_slug: str, into_slug: str, reviewer: str, note: str) -> str:
    """Merge one live story into an older one of the same event."""
    if not note.strip():
        raise ValueError("Merging requires a reason")
    if from_slug == into_slug:
        return "a story cannot be merged into itself"
    with session_scope() as session:
        loads = (
            selectinload(Story.story_articles)
            .selectinload(StoryArticle.article)
            .selectinload(Article.outlet)
        )
        rows = {
            story.slug: story
            for story in session.scalars(
                select(Story).options(loads).where(Story.slug.in_([from_slug, into_slug]))
            )
        }
        loser, keeper = rows.get(from_slug), rows.get(into_slug)
        if loser is None or keeper is None:
            missing = from_slug if loser is None else into_slug
            return f"no story {missing!r}"
        if keeper.status in (StoryStatus.MERGED, StoryStatus.RETRACTED):
            # Merging into a story that itself leads elsewhere would make the
            # loser's URL a two-hop redirect into a withdrawn page.
            return f"/{into_slug} is {keeper.status.value}; merge into a live story"
        if loser.status in (StoryStatus.MERGED, StoryStatus.RETRACTED):
            return f"/{from_slug} is already {loser.status.value}"
        if loser.created_at < keeper.created_at:
            # The older story is the one whose URL has been shared longest, and
            # readers keep it. Refused rather than silently swapped, so the
            # operator's command means what it says.
            return f"/{from_slug} is older than /{into_slug}; merge the other way round"
        gained = fold_story(session, loser, keeper, reviewer=reviewer, note=note)
        return (
            f"/{from_slug} merged into /{into_slug}: {gained} articles moved, "
            f"the old URL now leads to the keeper"
        )
