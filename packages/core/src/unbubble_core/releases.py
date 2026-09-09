"""Atomic publication of immutable story snapshots."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_core.enums import ALL_LANGUAGES, StoryStatus, SynthesisStatus
from unbubble_core.models import Story, StoryRelease, StoryReleaseSource, Synthesis
from unbubble_core.sources import is_confirmed_commentary


class ReleaseNotReadyError(ValueError):
    """The proposed release is incomplete or no longer matches its story."""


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

    required = {language.value for language in ALL_LANGUAGES}
    if set(syntheses) != required:
        missing = sorted(required - set(syntheses))
        extra = sorted(set(syntheses) - required)
        raise ReleaseNotReadyError(
            f"synthesis languages incomplete: missing={missing}, extra={extra}"
        )
    snapshot_outlets: set[str] | None = None
    for code, synthesis in syntheses.items():
        if synthesis.story_id != locked.id:
            raise ReleaseNotReadyError(f"{code} synthesis belongs to another story")
        if synthesis.language.value != code:
            raise ReleaseNotReadyError(
                f"{code} synthesis carries language {synthesis.language.value}"
            )
        if synthesis.status != SynthesisStatus.PUBLISHED:
            raise ReleaseNotReadyError(f"{code} synthesis is not published")
        if synthesis.source_revision != locked.source_revision:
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
        if snapshot_outlets is not None and described != snapshot_outlets:
            raise ReleaseNotReadyError("language syntheses describe different source sets")
        snapshot_outlets = described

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

    for synthesis in syntheses.values():
        synthesis.release_id = release.id
    locked.published_release_id = release.id
    locked.published_release = release
    locked.status = StoryStatus.PUBLISHED
    return release


__all__ = ["ReleaseNotReadyError", "release_story"]
