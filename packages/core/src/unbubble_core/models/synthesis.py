"""Syntheses, their reviews, and the operational tables around the LLM calls.

Syntheses are versioned and append-only: a prompt improvement ships as a
backfill that creates version n+1, and version n keeps its reviews so the two
can be compared on numbers rather than vibes (CLAUDE.md 7.4).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from unbubble_core.enums import Language, SynthesisStatus
from unbubble_core.models.base import Base, TimestampMixin, enum_column, uuid_pk

if TYPE_CHECKING:
    from unbubble_core.models.clustering import Story, StoryRelease


class Synthesis(Base):
    """One comparative perspective text, in one language, at one version."""

    __tablename__ = "synthesis"
    __table_args__ = (
        UniqueConstraint("story_id", "language", "version", name="synthesis_version_unique"),
        UniqueConstraint("release_id", "language", name="synthesis_release_language_unique"),
        Index("ix_synthesis_lookup", "story_id", "language", "status"),
        Index(
            "ix_synthesis_current_source",
            "story_id",
            "source_revision",
            "language",
            "status",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"))
    language: Mapped[Language] = mapped_column(enum_column(Language, "language"))
    version: Mapped[int] = mapped_column(Integer, default=1)

    model: Mapped[str] = mapped_column(String(120))
    #: Hash of the prompt file in ``prompts/``.
    prompt_version: Mapped[str] = mapped_column(String(64))
    #: The working source set this artefact was generated from. Publication
    #: pins it and those sources into one immutable release.
    source_revision: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    #: Set exactly once when this synthesis becomes part of a public snapshot.
    #: Drafts and rejected attempts have no release.
    release_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("story_release.id", ondelete="SET NULL"), nullable=True
    )

    #: The exact Stage 1 extracts fed to the model -- extracts, not full text,
    #: so retention holds while syntheses stay reproducible.
    input_snapshot: Mapped[dict[str, Any]]

    #: A neutral headline in this synthesis's language.
    # No default: an empty headline is not a synthesis.
    headline: Mapped[str] = mapped_column(String(200))
    #: The validated structured output: shared_facts, perspectives, blind_spots.
    #: Served as data so the frontend renders components rather than parsing
    #: model-written markup, which keeps model output off the HTML path
    #: entirely. ``output_md`` is kept for review and archival.
    sections: Mapped[dict[str, Any] | None]
    output_md: Mapped[str] = mapped_column(Text)
    #: ``[{"claim": ..., "outlet_ids": [...], "quote": ...}]`` -- powers the
    #: source chips on the story page.
    claims: Mapped[list[dict[str, Any]]]

    status: Mapped[SynthesisStatus] = mapped_column(
        enum_column(SynthesisStatus, "synthesis_status"), default=SynthesisStatus.DRAFT
    )
    #: Mechanical guardrail results (CLAUDE.md 7.3), not an LLM judgement.
    validation_report: Mapped[dict[str, Any] | None]

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    story: Mapped[Story] = relationship(back_populates="syntheses")
    release: Mapped[StoryRelease | None] = relationship(back_populates="syntheses")
    reviews: Mapped[list[SynthesisReview]] = relationship(
        back_populates="synthesis", cascade="all, delete-orphan"
    )


class SynthesisReview(Base):
    """One human decision about one synthesis.

    The decision is binary and that is deliberate: a reviewer who does not
    consider a synthesis good enough does not approve it, so asking for a 1-to-5
    score on top of the approve/reject they already gave is asking the same
    question twice. `faithfulness` is therefore optional -- present only when
    someone deliberately graded a synthesis in a deeper review pass -- and the
    signal that governs auto-publish (CLAUDE.md 7.4) is the rolling *approval
    rate*, which is what a binary judgement actually produces.
    """

    __tablename__ = "synthesis_review"
    __table_args__ = (
        CheckConstraint("faithfulness BETWEEN 1 AND 5", name="faithfulness_range"),
        # Created by migration 4c1f0a2e7d55 but never declared here -- the model
        # and the database disagreed about this table's shape, and only the
        # database was right. The triage's `verdict == 'raise'` filter and
        # `already_triaged()` both depend on it (found 2026-08-31, autogenerate
        # tried to drop it as a side effect of an unrelated migration).
        Index("ix_synthesis_review_verdict", "verdict"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    synthesis_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("synthesis.id", ondelete="CASCADE"))
    reviewer: Mapped[str] = mapped_column(String(120))
    #: Optional. A one-click approve or reject records no score; the CHECK
    #: constraint passes on NULL, so only nullability changed.
    faithfulness: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    #: 'approve' or 'raise', written by the LLM triage (reviewer 'llm:<model>').
    #: NULL on human rows, whose decision is the status change itself. A raised
    #: story is the only kind a human is asked to look at; the reason is in
    #: `notes` as JSON and rendered at the top of the Telegram card.
    verdict: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    synthesis: Mapped[Synthesis] = relationship(back_populates="reviews")


class LlmCall(Base):
    """Cost and latency ledger. Every model call lands here (CLAUDE.md 7.4)."""

    __tablename__ = "llm_call"
    __table_args__ = (Index("ix_llm_call_created", text("created_at DESC")),)

    id: Mapped[uuid.UUID] = uuid_pk()
    #: ``'extract'`` | ``'synthesize'`` | ``'classify'`` | ``'embed'``.
    purpose: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    provider: Mapped[str | None] = mapped_column(String(60))
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    #: Of the prompt tokens, how many the provider served from its cache.
    cached_prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    ok: Mapped[bool] = mapped_column()  # no default: a row must say whether the call worked
    error: Mapped[str | None] = mapped_column(Text)
    #: Free-form link back to what triggered the call (article id, story id...).
    subject_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class DeadLetter(TimestampMixin, Base):
    """Where a twice-failed structured LLM output goes to be looked at."""

    __tablename__ = "dead_letter"

    id: Mapped[uuid.UUID] = uuid_pk()
    stage: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID | None]
    payload: Mapped[dict[str, Any]]
    error: Mapped[str] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


__all__ = ["DeadLetter", "LlmCall", "Synthesis", "SynthesisReview"]
