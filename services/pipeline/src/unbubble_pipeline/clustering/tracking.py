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
from collections.abc import Iterable, Mapping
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


def anchor_ids(story: Story, *, size: int) -> tuple[uuid.UUID, ...]:
    """The founding coverage a candidate has to match.

    The first release's reporting sources, because that is the coverage the
    story was published *as*; later members may already be its aftermath.
    Before a release exists the working membership stands in, which for a
    story minted this hour is exactly the cluster that founded it. Earliest
    first in both cases, capped at ``size`` so a candidate costs a bounded
    number of reranker calls.
    """
    releases = sorted(story.releases, key=lambda r: r.version)
    if releases:
        founding = [source.article for source in releases[0].sources if not source.is_commentary]
    else:
        founding = [link.article for link in story.story_articles]
    founding.sort(key=lambda a: (a.published_at is None, a.published_at, str(a.id)))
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
        result.append(
            OpenStory(
                story_id=story.id,
                anchors=anchors,
                members=frozenset(link.article_id for link in story.story_articles),
            )
        )
    return result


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
    "is_open",
    "member_span",
    "open_stories",
    "pairs_to_score",
    "propose",
]
