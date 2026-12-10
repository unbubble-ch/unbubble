"""Every published story's ranking facts, kept between requests.

The front page ranks the whole published corpus, not a recent slice of it: a
blind spot or a debate may reach the page at any age, and the blind-spot floors
search every published story (`routers.home.assemble`). So the page has to know
each story's coverage, and deriving that means loading the story's release with
every article in it.

Doing that per request made the page's cost a function of how long the site had
existed. Measured on 2026-12-10 over 3,290 published stories and 22,031
articles: 13.8 s and 704 MB for one front page, against 206 ms at 96 stories
two months earlier (docs/evaluations/2026-12-10-frontpage-corpus.md). The
process never gave the memory back, reached its container limit, and the site
stopped answering.

What a story's summary is derived from almost never changes: a release is
immutable, and a published story is stable (rule 7). So the summaries are built
once and kept, and a request pays only for the stories whose inputs moved since
the last one -- which it finds out by asking the database for a stamp per
story, a query that reads no article body and builds no object.

Only what ranking reads is kept. The headline belongs to the reader's language
and is fetched for the few dozen stories a page shows (`Corpus.headed`).
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from itertools import batched

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from unbubble_api.mappers import fallback_title, heading, story_facts
from unbubble_api.queries import (
    published_headlines,
    published_stories,
    release_loads,
    released_sources,
)
from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.models import (
    Article,
    Newsroom,
    Outlet,
    OutletRating,
    Owner,
    Story,
    StoryReleaseSource,
)
from unbubble_core.schemas import OutletRead, StorySummary

__all__ = ["Corpus", "PublishedCorpus", "published_corpus"]

log = structlog.get_logger(__name__)

#: Stories loaded per query when summaries have to be built. A release drags in
#: every article of the story with its analysis, about 35 KB a story on the
#: corpus measured above, so the first request after a start would otherwise
#: hold the whole corpus in memory at once -- the peak that filled the
#: container. In batches the rows of one are garbage before the next arrives.
BATCH = 200

#: What a summary was built from: the release it reads, when the story row last
#: changed, when any article of that release last changed, and how many
#: articles the release holds.
Stamp = tuple[uuid.UUID | None, datetime, datetime | None, int]

#: The reference tables every summary reads through its outlets. They change on
#: a seed sync, a handful of times a year, so one stamp covers all of them and a
#: change rebuilds everything rather than tracking which story names which
#: outlet.
_REFERENCE = (Outlet, OutletRating, Newsroom, Owner)


@dataclass(frozen=True, slots=True)
class _Entry:
    stamp: Stamp
    #: Without a headline: `title` is empty until `Corpus.headed` fills it.
    summary: StorySummary
    #: A member's own headline per language, for a story with no synthesis in
    #: that language. Empty when the story has no reporting member, which is a
    #: broken row and is reported when the title is asked for, as before.
    fallbacks: Mapping[Language, str]


@dataclass(frozen=True, slots=True)
class Corpus:
    """The published corpus as one request sees it."""

    _entries: Mapping[uuid.UUID, _Entry]

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def summaries(self) -> list[StorySummary]:
        """Every published story, for ranking. The titles are not filled in."""
        return [entry.summary for entry in self._entries.values()]

    def headed(
        self, db: Session, story_ids: Iterable[uuid.UUID], language: Language
    ) -> dict[uuid.UUID, StorySummary]:
        """The given stories as a reader of ``language`` sees them, headline included."""
        wanted = list(dict.fromkeys(story_ids))
        headlines = published_headlines(db, wanted, language)
        return {
            story_id: self._head(self._entries[story_id], headlines.get(story_id), language)
            for story_id in wanted
        }

    @staticmethod
    def _head(
        entry: _Entry, published: tuple[str, str | None] | None, language: Language
    ) -> StorySummary:
        def fallback() -> str:
            if language not in entry.fallbacks:
                raise RuntimeError(f"published story {entry.summary.slug} has no member articles")
            return entry.fallbacks[language]

        title, abstract = heading(published, fallback)
        return entry.summary.model_copy(update={"title": title, "summary": abstract})


class PublishedCorpus:
    """The summaries of every published story, rebuilt only where an input moved."""

    def __init__(self) -> None:
        # One refresh at a time. A second request arriving during the first
        # build after a start waits for it instead of loading the corpus a
        # second time beside it, which is the memory peak this module removes.
        self._lock = threading.Lock()
        self._basis: tuple[Settings, dict[str, int], tuple[object, ...]] | None = None
        self._entries: dict[uuid.UUID, _Entry] = {}
        self._outlets: dict[str, OutletRead] = {}

    def read(self, db: Session, settings: Settings, tracked: Mapping[str, int]) -> Corpus:
        """The corpus as the database holds it now."""
        with self._lock:
            basis = (settings, dict(tracked), _reference_stamp(db))
            if self._basis is None or not _same_basis(self._basis, basis):
                # Lean buckets, quality scores and the regional denominators
                # are baked into every summary, so nothing built on the old
                # ones may be served beside the new.
                self._entries = {}
                self._outlets = {}
                self._basis = basis

            stamps = _stamps(db)
            stale = [
                story_id
                for story_id, stamp in stamps.items()
                if (entry := self._entries.get(story_id)) is None or entry.stamp != stamp
            ]
            kept = {
                story_id: self._entries[story_id] for story_id in stamps if story_id not in stale
            }
            for batch in batched(stale, BATCH):
                stories = db.scalars(
                    published_stories().where(Story.id.in_(batch)).options(*release_loads())
                )
                for story in stories:
                    # A story withdrawn since the stamps were read is simply
                    # not returned; one released again is stored under the
                    # stamp read before, so the next request builds it again.
                    kept[story.id] = self._build(story, stamps[story.id], settings, tracked)
            if stale:
                log.info("frontpage.corpus_refreshed", built=len(stale), kept=len(kept))
            # In stamp order whatever was rebuilt, so the order ranking sees
            # does not depend on which stories happened to change.
            self._entries = {story_id: kept[story_id] for story_id in stamps if story_id in kept}
            return Corpus(self._entries)

    def _build(
        self, story: Story, stamp: Stamp, settings: Settings, tracked: Mapping[str, int]
    ) -> _Entry:
        summary = story_facts(story, settings, tracked, title="", summary=None)
        # Every story names the same thirty-odd outlets, and an `OutletRead`
        # carries the outlet's whole description, owner and citations. One
        # object per outlet rather than one per story and outlet is the
        # difference between a few megabytes held and a few hundred.
        outlets = [self._outlets.setdefault(outlet.slug, outlet) for outlet in summary.outlets]
        reporting, _commentary = released_sources(story)
        return _Entry(
            stamp=stamp,
            summary=summary.model_copy(update={"outlets": outlets}),
            fallbacks=(
                {language: fallback_title(story, language) for language in Language}
                if reporting
                else {}
            ),
        )


def _same_basis(
    held: tuple[Settings, dict[str, int], tuple[object, ...]],
    asked: tuple[Settings, dict[str, int], tuple[object, ...]],
) -> bool:
    # Identity first: the running process has one settings object, and comparing
    # several hundred fields per request to learn that it equals itself is waste.
    return (held[0] is asked[0] or held[0] == asked[0]) and held[1:] == asked[1:]


def _reference_stamp(db: Session) -> tuple[object, ...]:
    """Row count and latest change of each reference table.

    The count is there for a deleted rating: a seed that drops one deletes the
    row (CLAUDE.md, conventions), which moves no `updated_at`.
    """
    stamp: list[object] = []
    for model in _REFERENCE:
        count, latest = db.execute(
            select(func.count(), func.max(model.updated_at)).select_from(model)
        ).one()
        stamp += [count, latest]
    return tuple(stamp)


def _stamps(db: Session) -> dict[uuid.UUID, Stamp]:
    """One stamp per published story, in one query that reads no article body.

    Outer joins, so a published story whose release holds no article still gets
    a stamp and is loaded: it is a broken row, and dropping it here would hide
    it where loading it reports it.
    """
    rows = db.execute(
        published_stories()
        .with_only_columns(
            Story.id,
            Story.published_release_id,
            Story.updated_at,
            func.max(Article.updated_at),
            func.count(StoryReleaseSource.article_id),
        )
        .outerjoin(StoryReleaseSource, StoryReleaseSource.release_id == Story.published_release_id)
        .outerjoin(Article, Article.id == StoryReleaseSource.article_id)
        .group_by(Story.id)
        # Any stable order: selection breaks its ties on the story id, and a
        # fixed order here keeps two requests from differing for no reason.
        .order_by(Story.id)
    ).all()
    return {
        story_id: (release_id, story_changed, articles_changed, articles)
        for story_id, release_id, story_changed, articles_changed, articles in rows
    }


_PUBLISHED = PublishedCorpus()


def published_corpus(db: Session, settings: Settings, tracked: Mapping[str, int]) -> Corpus:
    """The process's one corpus, brought up to date."""
    return _PUBLISHED.read(db, settings, tracked)
