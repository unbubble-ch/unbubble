"""SQLAlchemy models. Importing this package registers every table on ``Base``."""

from perspekt_core.models.base import Base, I18nText, TimestampMixin
from perspekt_core.models.clustering import (
    Cluster,
    ClusterMember,
    PairScore,
    Story,
    StoryArticle,
    StoryMerge,
)
from perspekt_core.models.content import Article, ArticleContent
from perspekt_core.models.media import Feed, Newsroom, Outlet, OutletRating, Owner
from perspekt_core.models.synthesis import DeadLetter, LlmCall, Synthesis, SynthesisReview

__all__ = [
    "Article",
    "ArticleContent",
    "Base",
    "Cluster",
    "ClusterMember",
    "DeadLetter",
    "Feed",
    "I18nText",
    "LlmCall",
    "Newsroom",
    "Outlet",
    "OutletRating",
    "Owner",
    "PairScore",
    "Story",
    "StoryArticle",
    "StoryMerge",
    "Synthesis",
    "SynthesisReview",
    "TimestampMixin",
]
