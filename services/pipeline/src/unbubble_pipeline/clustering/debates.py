"""Debate stories: opinion pieces from several newsrooms on one subject, no event.

The same-event gate cannot form these by design. Three commentaries on the
Neutralitätsinitiative from the WOZ, the NZZ and Le Temps are about one
subject and about no single event, so the cross-encoder scores every pair low
and each piece is left alone. The measured poles publish mostly this kind of
piece, so the product's purpose was served worst exactly where the spectrum
is widest (docs/decisions/0012).

A debate is found by subject similarity alone, the signal the commentary
linker already trusts for "same subject": the bi-encoder places two essays on
one subject at cosine 0.63 and an essay against an unrelated story at 0.13.
Everything here is pure; the asset loads and writes.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from unbubble_core.config import Settings
from unbubble_core.models import Article
from unbubble_core.ratings import bucket_of
from unbubble_core.sources import distinct_newsrooms
from unbubble_pipeline.clustering.grouping import Edge
from unbubble_pipeline.clustering.rerank_edges import Pair, ordered
from unbubble_pipeline.clustering.singletons import looks_like_digest

DebateReason = Literal["promoted", "not_opinion", "below_floor", "digest"]


@dataclass(frozen=True)
class DebateVerdict:
    promote: bool
    reason: DebateReason
    newsrooms: frozenset[uuid.UUID]


def _unit(vectors: Mapping[uuid.UUID, Sequence[float]], ids: list[uuid.UUID]) -> np.ndarray:
    matrix = np.array([vectors[i] for i in ids], dtype=np.float32)
    return matrix / (np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-12)


def topic_edges(
    ids: Iterable[uuid.UUID],
    vectors: Mapping[uuid.UUID, Sequence[float]],
    *,
    floor: float,
    neighbours: int,
) -> tuple[list[Edge], dict[Pair, float]]:
    """Subject-similarity edges among opinion pieces, and every score behind them.

    Each piece links to its ``neighbours`` nearest at or above ``floor``. The
    scores go to the splitter as well as the edges, so a chain of loosely
    related essays is cut the way an event blob is: by average linkage over
    the same numbers that formed the links.
    """
    usable = [i for i in ids if i in vectors]
    if len(usable) < 2:
        return [], {}
    matrix = _unit(vectors, usable)
    sims = matrix @ matrix.T
    edges: list[Edge] = []
    scores: dict[Pair, float] = {}
    for row, article_id in enumerate(usable):
        order = np.argsort(-sims[row])[: neighbours + 1]
        for col in order:
            other = usable[int(col)]
            score = float(sims[row, col])
            if other == article_id or score < floor:
                continue
            key = ordered(article_id, other)
            if key in scores:
                continue
            scores[key] = score
            edges.append(Edge(a=key[0], b=key[1], score=score))
    return edges, scores


def anchor_scores(
    candidates: Iterable[uuid.UUID],
    anchors: Iterable[uuid.UUID],
    vectors: Mapping[uuid.UUID, Sequence[float]],
) -> dict[Pair, float]:
    """Cosine between every candidate and every anchor, keyed like a pair score.

    Shaped for `tracking.assign`, so a piece joining a running debate goes
    through the same one-story-or-none rule as an article joining an event
    story, with subject similarity in place of the cross-encoder.
    """
    cands = [c for c in candidates if c in vectors]
    ancs = [a for a in anchors if a in vectors]
    if not cands or not ancs:
        return {}
    sims = _unit(vectors, cands) @ _unit(vectors, ancs).T
    return {
        ordered(c, a): float(sims[i, j]) for i, c in enumerate(cands) for j, a in enumerate(ancs)
    }


def decide(articles: list[Article], *, settings: Settings) -> DebateVerdict:
    """Whether a group of opinion pieces is a debate story.

    Every member must carry the opinion label: a report that drifted in by
    subject would make the section's heading false. A digest headline is not a
    voice on anything. Unlike the event gate there is no standing-column rule,
    because «Kommentar:» is exactly the head an opinion piece recurs under.
    """
    newsrooms = frozenset(distinct_newsrooms(articles))
    if not all(a.is_opinion is True for a in articles):
        return DebateVerdict(False, "not_opinion", newsrooms)
    if any(looks_like_digest(a.title) for a in articles):
        return DebateVerdict(False, "digest", newsrooms)
    if len(newsrooms) >= settings.debate_min_newsrooms:
        return DebateVerdict(True, "promoted", newsrooms)
    two_sided = settings.debate_two_sides_suffice and across_sides(articles, settings)
    if len(newsrooms) == 2 and two_sided:
        return DebateVerdict(True, "promoted", newsrooms)
    return DebateVerdict(False, "below_floor", newsrooms)


def across_sides(articles: list[Article], settings: Settings) -> bool:
    """Whether the pieces come from at least two different measured sides.

    Two newsrooms are not three, but two newsrooms on different sides of the
    measured scale are the comparison this section exists to show. Measured on
    the production pool on 2026-09-16 (295 unhomed opinion pieces, floor 0.62):
    the three-newsroom rule formed nothing new, while twelve two-newsroom groups
    waited, eleven of them across two sides or two languages -- Le Temps against
    the Tages-Anzeiger on assisted dying, the WOZ against Blick on health
    premiums, the NZZ against the Tages-Anzeiger on teachers' pay. An unrated
    title is no side: two unrated newsrooms, or one rated and one not, are not
    a measured contrast and still need a third voice.
    """
    sides = {bucket_of(a.outlet, settings) for a in articles if a.outlet is not None}
    return len(sides - {None}) >= 2


__all__ = [
    "DebateReason",
    "DebateVerdict",
    "across_sides",
    "anchor_scores",
    "decide",
    "topic_edges",
]
