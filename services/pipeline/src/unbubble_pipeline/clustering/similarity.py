"""Combining the embedding score with the lexical signal."""

import hashlib
import json
from dataclasses import asdict, dataclass

from unbubble_core.config import Settings


@dataclass(frozen=True, slots=True)
class ClusterParams:
    """Everything that changes clustering output.

    Hashed onto ``cluster.params_hash`` so a backfill run is distinguishable
    from the run that produced the currently published stories. That only works
    if the list is complete, and for a long time it was not: the reranker's
    threshold was missing, and the reranker is what decides whether two
    candidates are the same event at all. Cosine cannot make that call --
    measured over real clusters it scores genuine pairs 0.845 and junk pairs
    0.843, while the reranker scores the same sets 0.835 and 0.032. Moving
    `rerank_threshold` from 0.35 to 0.15 changed 13 stories into 54, and the
    hash would have called both runs identical.

    The rule for adding to this: if changing the setting can change which
    articles end up in which cluster, it belongs here. Model *names* count,
    because a different reranker is a different judgement; rate limits and
    batch sizes do not, because they change how long a run takes and not what
    it produces.
    """

    window_days: int
    similarity_threshold: float
    syndication_threshold: float
    entity_boost: float
    min_newsrooms: int
    embedding_model: str
    neighbours_per_article: int
    #: The three stages of grouping: a generous union-find, an average-linkage
    #: split inside each blob, and a bound that re-cuts anything still oversized.
    #: Each cut changes which articles end up together.
    blob_threshold: float
    distance_cut: float
    max_size: int
    #: Which pairs are the same event, and by whose judgement.
    rerank_threshold: float
    reranker_model: str
    #: A one-sided cluster promotes at a lower floor, so this decides which
    #: clusters become stories.
    one_sided_min_newsrooms: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "ClusterParams":
        return cls(
            window_days=settings.cluster_window_days,
            similarity_threshold=settings.cluster_similarity_threshold,
            syndication_threshold=settings.syndication_similarity_threshold,
            entity_boost=settings.cluster_entity_boost,
            min_newsrooms=settings.story_gate_min_newsrooms,
            embedding_model=settings.model_embedding,
            neighbours_per_article=settings.cluster_neighbours,
            blob_threshold=settings.cluster_blob_threshold,
            distance_cut=settings.cluster_distance_cut,
            max_size=settings.cluster_max_size,
            rerank_threshold=settings.rerank_threshold,
            reranker_model=settings.model_reranker,
            one_sided_min_newsrooms=settings.story_gate_one_sided_min_newsrooms,
        )

    def hash(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]


def combined_score(
    embedding_similarity: float,
    entity_overlap: float,
    *,
    entity_boost: float,
) -> float:
    """Embedding similarity, nudged by shared named entities.

    The boost is additive and capped, so entities can rescue a pair the
    embedding was lukewarm about but can never manufacture a match on their
    own -- two articles that merely both mention Trump share entities without
    sharing an event.
    """
    return min(1.0, embedding_similarity + entity_boost * entity_overlap)
