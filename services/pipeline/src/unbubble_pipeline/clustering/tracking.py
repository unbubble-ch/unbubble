"""Attaching new articles to the stories that already exist.

The order of operations is the whole design (docs/decisions/0011). Before this
module existed, every run re-clustered the seven-day window from scratch and
then tried to recognise which cluster continued which story by article overlap.
A story was a by-product of that hour's partition, and for any event larger
than ``cluster_max_size`` the partition was different every hour: the bus
crash in the Unterengadin became two published stories sharing eight articles,
the Sachsen-Anhalt election thirty-five, and 368 of 2974 memberships sat in
more than one published story at once.

So the question is asked the other way round. Each article that belongs to no
story yet is first tested against the *open* stories, and only what attaches
nowhere is handed to the clustering to discover new events. Assignment is a
function -- one article, one story or none -- so an article cannot be in two
stories, and a discovery cluster holds only articles about events nobody
covers yet, which is what makes the size bound a sanity ceiling again rather
than the instrument that split real stories.

Three rules keep a story from drifting into its own aftermath. An article is
scored against the story's **anchors**, the reporting members of its first
release, so it has to be the same event as the founding coverage and not
merely as whatever arrived last. A story **closes** once its newest member is
older than ``story_open_days``, and in any case once its earliest member is
older than ``story_max_age_days``: rolling coverage that never goes quiet --
a new strike every day, each the same event as the last -- would otherwise
stay open indefinitely, and did for a replayed week. A closed story accepts
nothing, and a later article about the subject starts a new story.

Everything that decides is pure and takes what it needs as arguments. The
asset does the loading and the writing.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from unbubble_core.enums import StoryStatus
from unbubble_core.models import Article, Story
from unbubble_pipeline.clustering.rerank_edges import Pair, ordered

#: How many anchor scores the attachment decision averages. One anchor is one
#: cross-encoder verdict, and a single 0.98 in a lucky direction once merged
#: three unrelated fires; three has to agree before an article moves.
ATTACH_TOP_K = 3

#: Statuses a story can be in and still take coverage. A retracted story is
#: withdrawn and a merged one leads elsewhere; a held one is a human's pause on
#: *publishing*, and its event keeps happening in the meantime.
TRACKABLE = frozenset({StoryStatus.CANDIDATE, StoryStatus.PUBLISHED, StoryStatus.HELD})


@dataclass(frozen=True)
class OpenStory:
    """What the assignment needs to know about a story that can still grow."""

    story_id: uuid.UUID
    #: Article ids scored against, earliest founding coverage first.
    anchors: tuple[uuid.UUID, ...]
    #: Every current member, for retrieval: a hit on any member proposes the
    #: story, the anchors then decide.
    members: frozenset[uuid.UUID]
    #: Earliest publication among the anchors: when the founding coverage
    #: began. None when no anchor is dated.
    founded_at: datetime | None = None


def member_span(articles: Iterable[Article]) -> tuple[datetime, datetime] | None:
    """Earliest and newest publication among the members, or None if none is dated."""
    dates = [a.published_at for a in articles if a.published_at is not None]
    if not dates:
        return None
    return min(dates), max(dates)


def is_open(
    span: tuple[datetime, datetime] | None, *, now: datetime, open_days: int, max_age_days: int
) -> bool:
    """Whether a story whose members span ``span`` still takes articles.

    Open while the newest member is younger than ``open_days`` and the
    earliest younger than ``max_age_days``. A story with no dated member
    cannot be placed in time and is treated as closed: attaching to it would
    be a guess about when its event happened.
    """
    if span is None:
        return False
    oldest, newest = span
    return newest >= now - timedelta(days=open_days) and oldest >= now - timedelta(
        days=max_age_days
    )


def founding_ids(story: Story) -> frozenset[uuid.UUID]:
    """The members the story was minted with: the earliest batch to join it.

    A story is written in one transaction together with the cluster that
    founded it, and fragments of the same burst join in that transaction too,
    so every founding row carries the same ``added_at``. Anything tracking
    attached later carries a later one. A row whose time is not known yet
    (added in this session, not flushed) cannot be founding coverage; a story
    none of whose rows has a time is treated as founded by all of them.
    """
    joined = [link.added_at for link in story.story_articles if link.added_at is not None]
    if not joined:
        return frozenset(link.article_id for link in story.story_articles)
    first = min(joined)
    return frozenset(link.article_id for link in story.story_articles if link.added_at == first)


def anchor_ids(story: Story, *, size: int) -> tuple[uuid.UUID, ...]:
    """The founding coverage a candidate has to match.

    The first release's reporting sources, because that is the coverage the
    story was published *as*; later members may already be its aftermath.
    Before a release exists the founding cluster stands in, and only the
    founding cluster (`founding_ids`). Capped at ``size`` so a candidate costs
    a bounded number of reranker calls, and ordered founding members first,
    then by publication, so the cap never trades a founder for a later arrival.

    Both halves of that were once "the working membership, earliest published
    first", and the two together let a story walk away from its own event.
    Tracking can attach an article published days before the story was
    founded, which then sorted first and became an anchor, and the next run
    matched against *it*. Measured on production (2026-09-29): a factory fire
    at Lucens, founded on six reports at 15:21, took in the FC Zürich fans who
    stopped two trains, then the Sion match, the Super League round and the
    National League, 65 attachments in five hours before its first release,
    which then froze the hockey reports in as anchors; its public headline
    became a Super League round-up. Across the published stories founded since
    2026-09-15, 269 of 738 pre-release attachments score below the attachment
    bar against the founding members and 103 were never scored against them
    (docs/evaluations/2026-09-29-story-coherence-audit.md).
    """
    founders = founding_ids(story)
    releases = sorted(story.releases, key=lambda r: r.version)
    if releases:
        founding = [source.article for source in releases[0].sources if not source.is_commentary]
    else:
        founding = [link.article for link in story.story_articles if link.article_id in founders]
    founding.sort(
        key=lambda a: (a.id not in founders, a.published_at is None, a.published_at, str(a.id))
    )
    return tuple(a.id for a in founding[:size])


def open_stories(
    stories: Iterable[Story],
    *,
    now: datetime,
    open_days: int,
    max_age_days: int,
    anchor_size: int,
) -> list[OpenStory]:
    """The stories a new article may still join, oldest first.

    Oldest first is the tie-break the assignment falls back on when two stories
    score the same: the older story is the one whose URL readers already have.
    """
    result: list[OpenStory] = []
    for story in sorted(stories, key=lambda s: (s.created_at, str(s.id))):
        if story.status not in TRACKABLE:
            continue
        members = [link.article for link in story.story_articles]
        if not is_open(
            member_span(members), now=now, open_days=open_days, max_age_days=max_age_days
        ):
            continue
        anchors = anchor_ids(story, size=anchor_size)
        if not anchors:
            continue
        published = {link.article_id: link.article.published_at for link in story.story_articles}
        for release in story.releases:
            for source in release.sources:
                published.setdefault(source.article.id, source.article.published_at)
        dates = [d for a in anchors if (d := published.get(a)) is not None]
        result.append(
            OpenStory(
                story_id=story.id,
                anchors=anchors,
                members=frozenset(link.article_id for link in story.story_articles),
                founded_at=min(dates) if dates else None,
            )
        )
    return result


def within_lead(
    proposed: Mapping[uuid.UUID, Iterable[uuid.UUID]],
    published: Mapping[uuid.UUID, datetime | None],
    stories: Mapping[uuid.UUID, OpenStory],
    *,
    lead: timedelta,
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Drop the stories an article precedes by more than ``lead``.

    An article published a day or more before a story's founding coverage
    had that day to found a story or join one, and did neither; when a story
    about a later event opens, the same-event bar is the only thing between
    them, and at 0.20 averaged over three anchors it lets a neighbouring event
    through. Measured on production (2026-09-29) over published stories
    founded since 2026-09-15: 256 attachments preceded the founding coverage
    by more than 24 hours, 223 of them fail the bar against the founding
    members or were never scored against them, and of the 33 that pass, a
    reading finds about four the same event. Within the day it is different:
    a vote-day story founded on the results is rightly joined by the tickers
    that opened that morning.

    An article or a story without a date is left alone -- the bound is about
    time and has nothing to say without one. What is left out of the result
    goes to discovery like any other unattached article.
    """
    kept: dict[uuid.UUID, list[uuid.UUID]] = {}
    for article_id, story_ids in proposed.items():
        when = published.get(article_id)
        allowed = [
            story_id
            for story_id in story_ids
            if (story := stories.get(story_id)) is not None
            and (when is None or story.founded_at is None or when >= story.founded_at - lead)
        ]
        if allowed:
            kept[article_id] = allowed
    return kept


def attach_score(
    article_id: uuid.UUID,
    anchors: Iterable[uuid.UUID],
    scores: Mapping[Pair, float],
    *,
    top_k: int = ATTACH_TOP_K,
) -> float | None:
    """How strongly an article matches a story's founding coverage.

    The mean of the ``top_k`` best anchor scores, or None when no anchor was
    scored at all -- which is different from scoring zero, and the caller must
    not attach on it. Scores arrive already confirmed from both directions by
    `score_pairs`, so this is the lower of the two readings for each anchor.
    """
    found = sorted(
        (scores[key] for a in anchors if (key := ordered(article_id, a)) in scores),
        reverse=True,
    )
    if not found:
        return None
    best = found[:top_k]
    return sum(best) / len(best)


def assign(
    candidates: Mapping[uuid.UUID, Iterable[uuid.UUID]],
    stories: Mapping[uuid.UUID, OpenStory],
    scores: Mapping[Pair, float],
    *,
    threshold: float,
) -> dict[uuid.UUID, uuid.UUID]:
    """One story per article, or none.

    ``candidates`` maps each article to the stories retrieval proposed for it.
    The best-scoring story at or above ``threshold`` wins; on a tie the story
    listed first wins, and callers list them oldest first. An article no story
    reaches is left out, which is how it becomes a discovery candidate.
    """
    chosen: dict[uuid.UUID, uuid.UUID] = {}
    for article_id, proposed in candidates.items():
        best: tuple[float, int, uuid.UUID] | None = None
        for position, story_id in enumerate(dict.fromkeys(proposed)):
            story = stories.get(story_id)
            if story is None:
                continue
            score = attach_score(article_id, story.anchors, scores)
            if score is None or score < threshold:
                continue
            # Higher score first, then the earlier-listed (older) story.
            key = (score, -position, story_id)
            if best is None or key[:2] > best[:2]:
                best = key
        if best is not None:
            chosen[article_id] = best[2]
    return chosen


def hold_for_first_review(
    chosen: Mapping[uuid.UUID, uuid.UUID], waiting: Collection[uuid.UUID]
) -> tuple[dict[uuid.UUID, uuid.UUID], set[uuid.UUID]]:
    """Split attachments into those made now and those deferred to the next run.

    ``waiting`` names the stories with no release yet whose complete draft set
    for their current sources is waiting for its review. An article attached
    to one of them now would move its ``source_revision`` under those drafts,
    the review would find them describing an older source set, and the story
    would be written again from the start next hour. A story that grows in
    every ingest run never reaches its first release that way: on 2026-10-02
    the Parmelin resignation, 31 articles from ten newsrooms, was written
    eight times in eight hours, reviewed never, and published never, while
    four smaller stories of the same occurrence went public
    (docs/evaluations/2026-10-02-story-fragmentation.md).

    A deferred article is held, not released to discovery: it belongs to the
    story, and clustering it could found a second story of the same
    occurrence. The next run attaches it, by when the review has published
    the story or raised it.
    """
    kept: dict[uuid.UUID, uuid.UUID] = {}
    deferred: set[uuid.UUID] = set()
    for article_id, story_id in chosen.items():
        if story_id in waiting:
            deferred.add(article_id)
        else:
            kept[article_id] = story_id
    return kept, deferred


def cluster_attaches(
    members: Iterable[uuid.UUID],
    anchors: Iterable[uuid.UUID],
    scores: Mapping[Pair, float],
    *,
    threshold: float,
) -> bool:
    """Whether a whole discovery cluster is the same event as a story minted this run.

    A burst of thirty articles between two runs still splits under the size
    bound, and the fragments are disjoint, so no overlap test can reunite them.
    Their cross scores can: they sat in one blob, so the pairs were scored. A
    majority of the cluster has to clear the bar individually -- half the
    members agreeing is a fragment of the same event, two of fifteen is a
    neighbouring one.

    ``anchors`` is the minted story's founding cluster, not its membership as
    it grows during the run: a fragment that joined must not become the
    thing the next fragment is measured against, for the same reason a
    tracked article must not (`anchor_ids`).
    """
    ids = list(members)
    if not ids:
        return False
    anchor_list = list(anchors)
    attaching = 0
    for article_id in ids:
        score = attach_score(article_id, anchor_list, scores)
        if score is not None and score >= threshold:
            attaching += 1
    return attaching * 2 >= len(ids)


def pairs_to_score(
    candidates: Mapping[uuid.UUID, Iterable[uuid.UUID]],
    stories: Mapping[uuid.UUID, OpenStory],
) -> set[Pair]:
    """Every (article, anchor) pair the assignment will look at."""
    pairs: set[Pair] = set()
    for article_id, proposed in candidates.items():
        for story_id in proposed:
            story = stories.get(story_id)
            if story is None:
                continue
            pairs.update(ordered(article_id, anchor) for anchor in story.anchors)
    return pairs


def propose(
    hits: Mapping[uuid.UUID, Iterable[uuid.UUID]],
    stories: Iterable[OpenStory],
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Turn retrieval hits on story members into the stories they belong to.

    ``hits`` maps a candidate article to the member articles it retrieved.
    Stories come back in the order given, deduplicated, so the caller's
    oldest-first order survives into the tie-break.
    """
    story_of: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for story in stories:
        for member in story.members:
            story_of[member].append(story.story_id)
    proposed: dict[uuid.UUID, list[uuid.UUID]] = {}
    for article_id, members in hits.items():
        seen: dict[uuid.UUID, None] = {}
        for member in members:
            for story_id in story_of.get(member, ()):
                seen.setdefault(story_id, None)
        if seen:
            proposed[article_id] = list(seen)
    return proposed


__all__ = [
    "ATTACH_TOP_K",
    "TRACKABLE",
    "OpenStory",
    "anchor_ids",
    "assign",
    "attach_score",
    "cluster_attaches",
    "founding_ids",
    "hold_for_first_review",
    "is_open",
    "member_span",
    "open_stories",
    "pairs_to_score",
    "propose",
    "within_lead",
]
