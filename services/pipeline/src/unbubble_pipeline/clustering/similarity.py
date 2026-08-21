"""Combining the embedding score with the lexical signal."""

import hashlib
import json
from dataclasses import asdict, dataclass

from unbubble_core.config import Settings


@dataclass(frozen=True, slots=True)
class ClusterParams:
    """Everything that changes clustering output.

    Hashed onto ``cluster.params_hash`` so a backfill run is distinguishable
    from the run that produced the currently published stories.
    """

    window_days: int
    similarity_threshold: float
    syndication_threshold: float
    entity_boost: float
    min_newsrooms: int
    embedding_model: str
    neighbours_per_article: int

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
