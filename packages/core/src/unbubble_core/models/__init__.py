"""SQLAlchemy models. Importing this package registers every table on ``Base``."""

from unbubble_core.models.base import Base, I18nText, TimestampMixin
from unbubble_core.models.clustering import (
    AttachmentCheck,
    Cluster,
    ClusterCheck,
    ClusterMember,
    DirectedScore,
    PairScore,
    Story,
    StoryArticle,
    StoryCommentary,
    StoryMerge,
    StoryRelease,
    StoryReleaseSource,
)
from unbubble_core.models.content import Article, ArticleContent
from unbubble_core.models.exports import EmbeddingMapPoint, PairRelationshipSample
from unbubble_core.models.media import Feed, Newsroom, Outlet, OutletRating, Owner
from unbubble_core.models.reader_stats import ReaderStats
from unbubble_core.models.synthesis import DeadLetter, LlmCall, Synthesis, SynthesisReview

__all__ = [
    "Article",
    "ArticleContent",
    "AttachmentCheck",
    "Base",
    "Cluster",
    "ClusterCheck",
    "ClusterMember",
    "DeadLetter",
    "DirectedScore",
    "EmbeddingMapPoint",
    "Feed",
    "I18nText",
    "LlmCall",
    "Newsroom",
    "Outlet",
    "OutletRating",
    "Owner",
    "PairRelationshipSample",
    "PairScore",
    "ReaderStats",
    "Story",
    "StoryArticle",
    "StoryCommentary",
    "StoryMerge",
    "StoryRelease",
    "StoryReleaseSource",
    "Synthesis",
    "SynthesisReview",
    "TimestampMixin",
]
