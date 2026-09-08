"""Clusters (disposable) and stories (stable public units).

Re-clustering may propose merges into existing stories, logged in
``story_merge``, but never deletes or silently changes a published story, its
slug or its URL (CLAUDE.md 6).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    ARRAY,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from unbubble_core.enums import StoryStatus
from unbubble_core.models.base import Base, TimestampMixin, enum_column, uuid_pk

if TYPE_CHECKING:
    from unbubble_core.models.content import Article
    from unbubble_core.models.synthesis import Synthesis


class Cluster(TimestampMixin, Base):
    """Raw clustering output. Mutable, disposable, recreated by backfills."""

    __tablename__ = "cluster"
    __table_args__ = (Index("ix_cluster_window", "window_start", "window_end"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    #: Hash of the clustering parameters, so a backfill can be told apart from
    #: the run that produced the currently published stories.
    params_hash: Mapped[str] = mapped_column(String(64))

    members: Mapped[list[ClusterMember]] = relationship(
        back_populates="cluster", cascade="all, delete-orphan"
    )
    story: Mapped[Story | None] = relationship(back_populates="cluster", uselist=False)


class ClusterMember(Base):
    """Article-in-cluster, with the similarity that put it there."""

    __tablename__ = "cluster_member"

    cluster_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cluster.id", ondelete="CASCADE"), primary_key=True
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    similarity: Mapped[float] = mapped_column(Float)

    cluster: Mapped[Cluster] = relationship(back_populates="members")
    article: Mapped[Article] = relationship(back_populates="cluster_memberships")


class Story(TimestampMixin, Base):
    """A cluster promoted past the gate: the stable, publicly addressable unit."""

    __tablename__ = "story"
    __table_args__ = (
        Index("ix_story_status_published", "status", text("first_published_at DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cluster.id", ondelete="SET NULL")
    )
    #: Language-neutral and immutable once published: it is the public URL.
    slug: Mapped[str] = mapped_column(String(200), unique=True)
    status: Mapped[StoryStatus] = mapped_column(
        enum_column(StoryStatus, "story_status"), default=StoryStatus.CANDIDATE
    )
    #: Monotonic revision of the article/commentary set that a synthesis reads.
    #: A published synthesis is public only when it carries this exact value.
    source_revision: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))

    #: Denormalised at promotion: distinct newsrooms, syndication groups
    #: collapsed. Displayed next to ``article_count`` ("7 Artikel, 3 Redaktionen").
    newsroom_count: Mapped[int] = mapped_column(default=0)
    article_count: Mapped[int] = mapped_column(default=0)
    language_coverage: Mapped[list[str]] = mapped_column(ARRAY(String(2)), default=list)
    topic_tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list)

    first_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cluster: Mapped[Cluster | None] = relationship(back_populates="story")
    story_articles: Mapped[list[StoryArticle]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )
    #: Articles about the story's subject that are not reports of its event.
    #: Deliberately not part of `story_articles`, so no count derived from
    #: membership can pick them up by accident.
    commentary: Mapped[list[StoryCommentary]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )
    syntheses: Mapped[list[Synthesis]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )


class StoryArticle(Base):
    """Stable story membership.

    Clusters are disposable, published stories are not (CLAUDE.md 6). If story
    membership were read through ``cluster_member``, a re-clustering backfill
    would silently change what a published story shows. So membership is
    snapshotted here at promotion and only ever added to.
    """

    __tablename__ = "story_article"

    story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    story: Mapped[Story] = relationship(back_populates="story_articles")
    article: Mapped[Article] = relationship()


class StoryCommentary(Base):
    """An article that discusses a story's subject without reporting its event.

    A *separate table from* ``story_article``, and that separation is the whole
    point rather than a schema convenience. The story gate counts distinct
    newsrooms through ``story_article`` (CLAUDE.md 3.3), and the page shows both
    counts as its syndication-transparency feature. Nothing in here may touch
    either number: a commentary is context, not coverage, and folding the two
    together would inflate "8 Redaktionen" with newsrooms that never reported
    the event.

    Why it exists. unbubble's political spectrum runs from the WOZ at -79 to the
    Weltwoche at +59, and over the first real corpus the Weltwoche appeared in 46
    stories while the WOZ appeared in **one**. That is not the weekly cadence --
    both are weeklies -- and not ingestion, which fetched 65 WOZ articles with
    full text. It is that the WOZ mostly publishes commentary, essays and
    columns rather than same-day event reports, so event clustering has nothing
    to attach it to. The consequence was that the "Links" column on every story
    page was filled by Blick (-14) and Le Temps (-10) while the actual left edge
    of the measured scale was invisible, which quietly understates exactly the
    range the product exists to show.

    Two measured facts shape the matching rule, both in `docs/decisions/0002`:

    * **Cosine measures topic; the reranker measures event.** Cosine is useless
      for clustering because it scores genuine and junk *event* pairs almost
      identically -- 0.845 against 0.843 -- and that is precisely why it is the
      right signal here. Measured on the case that prompted this: a WOZ
      commentary on the Neutralitätsinitiative scored cosine 0.63 against the
      story about the poll result, with a reranker score of 0.12; against an
      unrelated story about a drummer's death, cosine 0.13 and reranker 0.00.
    * **The reranker's asymmetry is used the other way round here.** Clustering
      confirms an edge from both directions and keeps the *lower* score, because
      one 0.983 in the wrong direction once merged three unrelated fires. But
      min-of-directions systematically penalises stylistically atypical
      articles: a WOZ essay used as the query retrieves a news report at 0.807,
      while the news report used as the query retrieves the essay at 0.13 -- a
      long analytical piece is simply a poor "answer" to a news-shaped query. So
      the poles, which write differently from the dailies, are the ones the rule
      filters out. A commentary link may use the higher direction, because it
      claims topical relevance rather than event identity and is never counted.
    """

    __tablename__ = "story_commentary"

    story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    #: How close in subject, from the bi-encoder. Stored so a threshold change
    #: can be evaluated against what was actually linked rather than guessed at.
    topic_similarity: Mapped[float] = mapped_column(Float, nullable=False)
    #: The reranker's higher-direction score. Kept to prove the link never
    #: crossed the same-event threshold: anything that did belongs in
    #: ``story_article`` instead.
    event_score: Mapped[float] = mapped_column(Float, nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    story: Mapped[Story] = relationship(back_populates="commentary")
    article: Mapped[Article] = relationship()


class PairScore(Base):
    """Cached cross-encoder verdict on "are these two the same event?".

    Scoring a pair costs a model call; the answer never changes, because
    article text is immutable. Caching turns an hourly run's cost from "every
    candidate pair in the window" into "pairs involving articles that arrived
    since last time".

    Keyed on the ordered pair so (a, b) and (b, a) are one row. The model name
    is part of the key: changing rerankers invalidates nothing, it simply
    accumulates a second opinion, and old rows can be deleted at leisure.
    """

    __tablename__ = "pair_score"
    __table_args__ = (Index("ix_pair_score_lookup", "article_a_id", "article_b_id", "model"),)

    article_a_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    article_b_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class StoryMerge(Base):
    """Log table: "these two stories are actually one". Append-only."""

    __tablename__ = "story_merge"

    id: Mapped[uuid.UUID] = uuid_pk()
    from_story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"))
    into_story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


__all__ = [
    "Cluster",
    "ClusterMember",
    "PairScore",
    "Story",
    "StoryArticle",
    "StoryMerge",
]
