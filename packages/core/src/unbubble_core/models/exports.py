"""Small, display-safe snapshots of pipeline internals, for the methodology page.

Both tables here answer a question the API can otherwise never answer: what
does the embedding space actually look like, and what does a cross-encoder
rerank decision actually look like against the cosine score that could not
make it (docs/ARCHITECTURE.md 4.4 -- "cosine similarity cannot make the second decision
at all"). Neither Postgres nor the API touches Qdrant directly, so a pipeline
script computes these on a real, recent sample and writes only the derived,
non-text result here: a 2D position, a language, a story id, two scores. No
vector, no article text, ever lands in either table.

Full-replace snapshots, not an append-only log: `unbubble_pipeline.export_relationships`
deletes and rewrites the whole table each run, exactly like the singleton and
cluster tables are disposable and rebuildable (docs/ARCHITECTURE.md 4). `generated_at` is
what lets the methodology page say "Stichprobe vom ..." truthfully.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from unbubble_core.enums import Language
from unbubble_core.models.base import Base, enum_column, uuid_pk


class EmbeddingMapPoint(Base):
    """One article, projected to two dimensions.

    The projection (UMAP, computed in `unbubble_pipeline.export_relationships`)
    is descriptive, not the clustering decision itself -- the real pipeline
    reranks in the full-dimensional space (docs/ARCHITECTURE.md 4.4). This table exists so
    a reader can see the shape of the space the reranker works in, not so
    unbubble can cluster from it.
    """

    __tablename__ = "embedding_map_point"
    __table_args__ = (Index("ix_embedding_map_point_generated", "generated_at"),)

    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    language: Mapped[Language] = mapped_column(enum_column(Language, "language"))
    #: Display-safe: the same title the feed already shows, never the fulltext.
    title: Mapped[str] = mapped_column(String(500))
    outlet_slug: Mapped[str] = mapped_column(String(120))
    #: Set only when the article belongs to a published, multi-newsroom story --
    #: the honest reading of "this point clustered with something".
    story_slug: Mapped[str | None] = mapped_column(String(200))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class PairRelationshipSample(Base):
    """One scored pair: what cosine says, what the reranker says, and the truth.

    "The truth" is the gate's own answer -- did these two articles end up in
    the same story -- which is what makes the figure an argument rather than a
    scatter plot: cosine and the reranker can be read against a ground truth
    neither of them is.
    """

    __tablename__ = "pair_relationship_sample"

    id: Mapped[uuid.UUID] = uuid_pk()
    article_a_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("article.id", ondelete="CASCADE"))
    article_b_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("article.id", ondelete="CASCADE"))
    cosine: Mapped[float] = mapped_column(Float)
    reranker_score: Mapped[float] = mapped_column(Float)
    same_story: Mapped[bool] = mapped_column(Boolean)
    cross_language: Mapped[bool] = mapped_column(Boolean)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class MethodologySnapshot(Base):
    """The methodology page's counts, taken by the pipeline once an hour.

    Stored rather than counted per request because one of the counts reads
    every synthesis's validation report in the window: 51,811 JSON documents
    for 30 days on 2026-10-02, about 2 s of work behind a page whose numbers
    change by the hour, not by the request (docs/evaluations/
    2026-10-02-frontpage-payload-and-methodology.md). One row per window,
    replaced each run, so `generated_at` always says when the served numbers
    were true.

    Display-safe by construction: `figures` holds a validated
    `unbubble_core.schemas.MethodologyFigures` -- counts, shares, model
    purposes and normalised guardrail shapes, never an article or a quote.
    """

    __tablename__ = "methodology_snapshot"

    window_days: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    figures: Mapped[dict[str, Any]]
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
