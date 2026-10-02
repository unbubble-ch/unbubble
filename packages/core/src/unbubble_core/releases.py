"""Atomic publication of immutable story snapshots."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from unbubble_core.enums import ALL_LANGUAGES, StoryStatus, SynthesisStatus
from unbubble_core.models import (
    Story,
    StoryArticle,
    StoryCommentary,
    StoryRelease,
    StoryReleaseSource,
    Synthesis,
)
from unbubble_core.sources import is_confirmed_commentary


class ReleaseNotReadyError(ValueError):
    """The proposed release is incomplete or no longer matches its story."""


def _validate_language(
    code: str,
    synthesis: Synthesis,
    story: Story,
    released_outlets: set[str],
) -> set[str]:
    """Everything one language's synthesis must satisfy, and what it describes.

    Each of these refusals keeps a reader from being shown a synthesis that does
    not match the article cards beside it: the wrong story, a stale revision, an
    unreviewed draft, or an outlet the release does not contain. Returns the
    outlet slugs the synthesis was generated from, which the caller compares
    across the three languages.
    """
    if synthesis.story_id != story.id:
        raise ReleaseNotReadyError(f"{code} synthesis belongs to another story")
    if synthesis.language.value != code:
        raise ReleaseNotReadyError(f"{code} synthesis carries language {synthesis.language.value}")
    if synthesis.status != SynthesisStatus.PUBLISHED:
        raise ReleaseNotReadyError(f"{code} synthesis is not published")
    if synthesis.source_revision != story.source_revision:
        raise ReleaseNotReadyError(f"{code} synthesis describes an older source revision")
    sections = synthesis.sections or {}
    # Stage 2 may deliberately clear a weak ``insight`` after validation;
    # the story page then leads with shared facts and the source-scoped
    # perspectives. The release boundary must enforce that same contract,
    # rather than turning an accepted omission into a batch-ending error.
    if not sections.get("shared_facts"):
        raise ReleaseNotReadyError(f"{code} synthesis has no shared facts")
    if not sections.get("perspectives"):
        raise ReleaseNotReadyError(f"{code} synthesis has no perspectives")
    if synthesis.release_id is not None:
        raise ReleaseNotReadyError(f"{code} synthesis already belongs to a release")
    described = set((synthesis.input_snapshot or {}).get("outlets", {}))
    if not described <= released_outlets:
        raise ReleaseNotReadyError(
            f"{code} synthesis names sources outside the release: "
            f"{sorted(described - released_outlets)}"
        )
    return described


def _validate_syntheses(
    story: Story,
    syntheses: Mapping[str, Synthesis],
    released_outlets: set[str],
) -> None:
    """Refuse anything that is not a complete, current, unreleased set.

    All three languages must describe the same sources, because a release is one
    public version of one story: a reader switching language may not be handed a
    synthesis built from a different set of articles.
    """
    required = {language.value for language in ALL_LANGUAGES}
    if set(syntheses) != required:
        missing = sorted(required - set(syntheses))
        extra = sorted(set(syntheses) - required)
        raise ReleaseNotReadyError(
            f"synthesis languages incomplete: missing={missing}, extra={extra}"
        )
    snapshot_outlets: set[str] | None = None
    for code, synthesis in syntheses.items():
        described = _validate_language(code, synthesis, story, released_outlets)
        if snapshot_outlets is not None and described != snapshot_outlets:
            raise ReleaseNotReadyError("language syntheses describe different source sets")
        snapshot_outlets = described


def _snapshot_sources(
    session: Session,
    release: StoryRelease,
    reporting: list[StoryArticle],
    commentary_links: list[StoryCommentary],
) -> None:
    """Freeze the reader-facing source list onto the release.

    An article that reports the event is coverage even if a commentary link also
    points at it, so reporting membership wins and the duplicate is dropped: the
    page's "X Artikel, Y Redaktionen" counts must not see the same article twice.
    """
    reporting_ids: set[uuid.UUID] = set()
    for membership in reporting:
        reporting_ids.add(membership.article_id)
        session.add(
            StoryReleaseSource(
                release_id=release.id,
                article_id=membership.article_id,
                is_commentary=False,
                added_at=membership.added_at,
            )
        )
    for commentary in commentary_links:
        if commentary.article_id in reporting_ids or not is_confirmed_commentary(
            commentary.article
        ):
            continue
        session.add(
            StoryReleaseSource(
                release_id=release.id,
                article_id=commentary.article_id,
                is_commentary=True,
                topic_similarity=commentary.topic_similarity,
                event_score=commentary.event_score,
                added_at=commentary.added_at,
            )
        )


def release_story(
    session: Session,
    story: Story,
    syntheses: Mapping[str, Synthesis],
    *,
    allow_held: bool = False,
) -> StoryRelease:
    """Publish one complete story revision with a single pointer update.

    Locking the story serialises this commit against ingestion's
    ``source_revision`` update. Source rows and synthesis links are inserted in
    the same transaction as the public pointer, so the API can observe either
    the previous release or this one, never an intermediate mixture.
    """
    locked = session.scalar(select(Story).where(Story.id == story.id).with_for_update())
    if locked is None:
        raise ReleaseNotReadyError("story vanished before release")
    if locked.status == StoryStatus.RETRACTED or (
        locked.status == StoryStatus.HELD and not allow_held
    ):
        raise ReleaseNotReadyError(f"story is {locked.status.value}")

    reporting = list(locked.story_articles)
    commentary_links = [link for link in locked.commentary if is_confirmed_commentary(link.article)]
    released_outlets = {link.article.outlet.slug for link in reporting}
    released_outlets.update(link.article.outlet.slug for link in commentary_links)

    _validate_syntheses(locked, syntheses, released_outlets)

    next_version = (
        session.scalar(
            select(func.coalesce(func.max(StoryRelease.version), 0)).where(
                StoryRelease.story_id == locked.id
            )
        )
        or 0
    ) + 1
    release = StoryRelease(
        id=uuid.uuid4(),
        story_id=locked.id,
        version=next_version,
        source_revision=locked.source_revision,
        language_coverage=list(locked.language_coverage),
        topic_tags=list(locked.topic_tags),
    )
    session.add(release)
    session.flush()

    _snapshot_sources(session, release, reporting, commentary_links)

    for synthesis in syntheses.values():
        synthesis.release_id = release.id
    locked.published_release_id = release.id
    locked.published_release = release
    locked.status = StoryStatus.PUBLISHED
    return release


def published_stories() -> Select[tuple[Story]]:
    """Stories whose last complete, immutable release readers may observe.

    The join is the guarantee, not the status filter: publication moves one
    pointer, and a query that selected on status alone would serve a story
    whose release was still being built (docs/ARCHITECTURE.md 6).

    Here, beside the code that moves the pointer, because the API serves these
    stories and the pipeline counts them for the methodology page; two
    definitions of "published" would let the page's count of served stories
    disagree with the stories actually served.
    """
    return (
        select(Story)
        .join(
            StoryRelease,
            (StoryRelease.id == Story.published_release_id) & (StoryRelease.story_id == Story.id),
        )
        .where(Story.status == StoryStatus.PUBLISHED)
    )


__all__ = ["ReleaseNotReadyError", "published_stories", "release_story"]
