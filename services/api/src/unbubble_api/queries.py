"""What the read API loads, expressed once.

These were private helpers of the stories router, which four other modules then
imported through the underscore. That made the router the de facto shared query
layer while looking like one endpoint's implementation detail, and it meant a
change to how a published story is selected was a change inside a file named
after two routes.

Everything here is about *which rows*, never about what they look like once
served -- that is `mappers`. The split matters most for the release rule below:
readers observe one immutable snapshot, and every query that forgets to join it
would quietly serve working state instead.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.enums import Language, StoryStatus, SynthesisStatus
from unbubble_core.models import (
    Article,
    Newsroom,
    Outlet,
    Story,
    StoryRelease,
    StoryReleaseSource,
    StoryThread,
    StoryThreadMember,
    Synthesis,
)

# The release rule itself lives in core, beside the code that publishes, so the
# pipeline's count of served stories and this API's served stories are one
# query. Re-exported because every router reads it from here.
from unbubble_core.releases import published_stories
from unbubble_core.sources import is_confirmed_commentary

__all__ = [
    "latest_published_synthesis",
    "merged_into",
    "published_headlines",
    "published_stories",
    "release",
    "release_loads",
    "released_sources",
    "subjects_of",
]


#: How many merges a slug is followed through. Two is the realistic maximum
#: (a duplicate merged into a story that was itself later merged); the bound
#: exists so a cycle cannot hang a request.
MERGE_HOPS = 5


def merged_into(db: Session, slug: str) -> uuid.UUID | None:
    """The story a merged slug now leads to, or None if the slug is not a merged story."""
    target: uuid.UUID | None = db.scalar(
        select(Story.merged_into_id).where(Story.slug == slug, Story.status == StoryStatus.MERGED)
    )
    for _ in range(MERGE_HOPS):
        if target is None:
            return None
        following: uuid.UUID | None = db.scalar(
            select(Story.merged_into_id).where(
                Story.id == target, Story.status == StoryStatus.MERGED
            )
        )
        if following is None:
            return target
        target = following
    return target


def release_loads() -> tuple[Any, ...]:
    """Eager-load the public source snapshot and the outlet facts it renders."""
    source = selectinload(Story.published_release).selectinload(StoryRelease.sources)
    return (
        source.selectinload(StoryReleaseSource.article)
        .selectinload(Article.outlet)
        .selectinload(Outlet.newsroom)
        .selectinload(Newsroom.owner),
        source.selectinload(StoryReleaseSource.article)
        .selectinload(Article.outlet)
        .selectinload(Outlet.ratings),
    )


def release(story: Story) -> StoryRelease:
    """The snapshot a published story is being read from.

    Raises rather than returning None: `published_stories()` cannot select a
    story without one, so an absent release is a broken row, and rendering it
    as an empty page would hide that.
    """
    published = story.published_release
    if published is None:
        raise RuntimeError(f"published story {story.slug} has no release")
    return published


def released_sources(
    story: Story,
) -> tuple[list[StoryReleaseSource], list[StoryReleaseSource]]:
    """Reporting and commentary rows from one immutable public release.

    Returned as two lists because they are two different claims. Reporting is
    coverage and feeds the gate's counts; commentary is context and must move
    neither of them (docs/ARCHITECTURE.md 6).

    The commentary list is exactly what the story page lists under «Zum
    Thema», and every reader of it (the page, the card's count, the coverage
    picture, the front-page boost) takes it from here. The release snapshot
    already admits only confirmed commentary; the rule is applied again on
    read because an article's kind can be read again after the snapshot was
    frozen, and a piece reclassified as discard must not stay on the page or
    in the count until the next release.
    """
    reporting: list[StoryReleaseSource] = []
    commentary: list[StoryReleaseSource] = []
    for source in release(story).sources:
        if not source.is_commentary:
            reporting.append(source)
        elif is_confirmed_commentary(source.article):
            commentary.append(source)
    return reporting, commentary


def latest_published_synthesis(
    db: Session, story_id: uuid.UUID, language: Language
) -> Synthesis | None:
    """The synthesis pinned to the story's public release."""
    return db.scalar(
        select(Synthesis)
        .join(Story, Story.id == Synthesis.story_id)
        .where(
            Synthesis.story_id == story_id,
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.release_id == Story.published_release_id,
        )
        .order_by(Synthesis.version.desc())
        .limit(1)
    )


def published_headlines(
    db: Session, story_ids: list[uuid.UUID], language: Language
) -> dict[uuid.UUID, tuple[str, str | None]]:
    """Neutral headline and raw abstract per story, in the reader's language.

    One query for a whole page rather than one per story. The abstract comes
    back untrimmed: how long a feed abstract runs is a display decision, and
    `mappers` makes it in one place.
    """
    if not story_ids:
        return {}
    rows = db.execute(
        select(Synthesis.story_id, Synthesis.headline, Synthesis.sections, Synthesis.version)
        .join(Story, Story.id == Synthesis.story_id)
        .where(
            Synthesis.story_id.in_(story_ids),
            Synthesis.language == language,
            Synthesis.status == SynthesisStatus.PUBLISHED,
            Synthesis.release_id == Story.published_release_id,
        )
        .order_by(Synthesis.story_id, Synthesis.version.desc())
    ).all()
    best: dict[uuid.UUID, tuple[str, str | None]] = {}
    for story_id, headline, sections, _version in rows:
        best.setdefault(story_id, (headline, (sections or {}).get("shared_facts")))
    return best


def subjects_of(
    db: Session, story_ids: list[uuid.UUID], language: Language
) -> tuple[dict[uuid.UUID, uuid.UUID], dict[uuid.UUID, str]]:
    """Each story's named subject, and each subject's name in ``language``.

    Only a subject named in all three languages counts (rule 8): a block
    whose heading exists in German alone would be shown to German readers
    and missing for the others, which is the half-finished page rule 8 rules
    out. A subject joined into an older one is read as that one, because its
    members moved with it.
    """
    if not story_ids:
        return {}, {}
    rows = db.execute(
        select(StoryThreadMember.story_id, StoryThread.id, StoryThread.label)
        .join(StoryThread, StoryThread.id == StoryThreadMember.thread_id)
        .where(
            StoryThreadMember.story_id.in_(story_ids),
            StoryThread.merged_into_id.is_(None),
            StoryThread.label.is_not(None),
        )
    ).all()
    subject_of: dict[uuid.UUID, uuid.UUID] = {}
    labels: dict[uuid.UUID, str] = {}
    for story_id, thread_id, label in rows:
        names: dict[str, str] = label or {}
        if not all(names.get(lang.value) for lang in Language):
            continue
        subject_of[story_id] = thread_id
        labels[thread_id] = names[language.value]
    return subject_of, labels
