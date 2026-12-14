"""Clusters (disposable) and stories (stable public units).

Re-clustering may propose merges into existing stories, logged in
``story_merge``, but never deletes or silently changes a published story, its
slug or its URL (docs/ARCHITECTURE.md 6).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    ARRAY,
    Boolean,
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
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from unbubble_core.enums import StoryKind, StoryStatus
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
    #: Event or debate. Set at creation and never changed: a debate does not
    #: become an event when a report arrives, the report starts its own story.
    kind: Mapped[StoryKind] = mapped_column(
        enum_column(StoryKind, "story_kind"),
        default=StoryKind.EVENT,
        server_default=text("'event'"),
    )
    #: Monotonic revision of the working article/commentary set that a new
    #: synthesis reads. Public releases retain their own earlier revision.
    source_revision: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    #: The only story state readers may observe. Clustering and commentary keep
    #: changing the working tables below; publication atomically moves this
    #: pointer after a complete set of syntheses has been validated.
    published_release_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "story_release.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_story_published_release_id_story_release",
        ),
        nullable=True,
    )

    #: Set when an operator merges this story into an older one of the same
    #: event (``StoryStatus.MERGED``). The slug keeps resolving, to the keeper:
    #: a published URL never breaks and never quietly shows different content,
    #: which is the rule collapsing two live stories would otherwise violate
    #: (docs/decisions/0011).
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("story.id", ondelete="SET NULL"), nullable=True
    )

    #: Denormalised at promotion: distinct newsrooms, syndication groups
    #: collapsed. Displayed next to ``article_count`` ("7 Artikel, 3 Redaktionen").
    newsroom_count: Mapped[int] = mapped_column(default=0)
    article_count: Mapped[int] = mapped_column(default=0)
    language_coverage: Mapped[list[str]] = mapped_column(ARRAY(String(2)), default=list)
    topic_tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list)

    first_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    #: Object key of the self-hosted WebP editorial illustration inside the
    #: illustrations S3 container (e.g. ``"<slug>.webp"``). Stored as a key
    #: rather than an absolute URL so changing domains or CDNs needs no
    #: migration. NULL until generated.
    illustration_key: Mapped[str | None] = mapped_column(String(240))
    #: The conceptual scene prompt sent to the image model, kept for /ai audit.
    illustration_prompt: Mapped[str | None] = mapped_column(Text)
    #: Image model identifier that produced the illustration (e.g.
    #: ``"bfl/flux-3.1-image:fast"``).
    illustration_model: Mapped[str | None] = mapped_column(String(80))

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
    releases: Mapped[list[StoryRelease]] = relationship(
        back_populates="story",
        cascade="all, delete-orphan",
        foreign_keys="StoryRelease.story_id",
    )
    published_release: Mapped[StoryRelease | None] = relationship(
        foreign_keys=[published_release_id], post_update=True
    )


class StoryRelease(Base):
    """An immutable, internally consistent version of a public story.

    The mutable ``story_article`` and ``story_commentary`` tables are the
    pipeline's working area. A release copies their reader-facing rows and pins
    the exact three syntheses that describe them. The API follows only
    ``Story.published_release_id``, which changes in the same transaction that
    creates this snapshot.
    """

    __tablename__ = "story_release"
    __table_args__ = (
        UniqueConstraint("story_id", "version", name="story_release_version_unique"),
        Index("ix_story_release_story_created", "story_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    source_revision: Mapped[int] = mapped_column(Integer)
    language_coverage: Mapped[list[str]] = mapped_column(ARRAY(String(2)), default=list)
    topic_tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    story: Mapped[Story] = relationship(back_populates="releases", foreign_keys=[story_id])
    sources: Mapped[list[StoryReleaseSource]] = relationship(
        back_populates="release", cascade="all, delete-orphan"
    )
    syntheses: Mapped[list[Synthesis]] = relationship(back_populates="release")


class StoryReleaseSource(Base):
    """One reporting or commentary article frozen into a story release."""

    __tablename__ = "story_release_source"
    __table_args__ = (
        CheckConstraint(
            "(is_commentary AND topic_similarity IS NOT NULL AND event_score IS NOT NULL) "
            "OR (NOT is_commentary AND topic_similarity IS NULL AND event_score IS NULL)",
            name="release_source_kind_fields",
        ),
    )

    release_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story_release.id", ondelete="CASCADE"), primary_key=True
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="RESTRICT"), primary_key=True
    )
    is_commentary: Mapped[bool] = mapped_column(Boolean, nullable=False)
    topic_similarity: Mapped[float | None] = mapped_column(Float)
    event_score: Mapped[float | None] = mapped_column(Float)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    release: Mapped[StoryRelease] = relationship(back_populates="sources")
    article: Mapped[Article] = relationship()


class StoryArticle(Base):
    """Working story membership, copied into an immutable public release."""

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
    newsrooms through ``story_article`` (docs/sources.md 3.3), and the page shows both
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


class DirectedScore(Base):
    """Cached cross-encoder score for one query article read against one document.

    `PairScore` holds the *symmetric* verdict the same-event gate needs: one
    number per unordered pair, the lower of both directions once a pair looks
    like an edge. The commentary linker asks the same model a different
    question -- "read as the query, how close is this opinion piece to that
    report?" -- and keeps the direction on purpose, because a cross-encoder
    scores an essay against a report very differently from the report against
    the essay (docs/ARCHITECTURE.md 4.4). Measured on 170 production links on
    2026-09-15, reading the linker's answers from the symmetric cache would
    have dropped 78 of them: 52 under its topical floor and 26 at its
    same-event ceiling. So directed scores get rows of their own, keyed by who
    was the query; folding them into `pair_score` would hand the gate an
    inflated number under a key it trusts.

    Same lifetime as `pair_score`: derived data the model recomputes on demand,
    purged by `retention_purge` once older than the retention window.
    """

    __tablename__ = "directed_score"

    query_article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    doc_article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    score: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class ClusterCheck(Base):
    """A language model's answer to "is this discovery cluster one occurrence?".

    The cross-encoder scores a pair of headlines and teasers, and on that
    input it cannot tell two occurrences of one kind apart: measured on 100
    hand-labelled founding clusters, 38 % of the pairs joining two different
    events scored above the edge threshold, and body text made it worse
    (docs/evaluations/2026-09-30-discovery-merges.md). So before a cluster is
    minted, a model reads the whole group and may split it or remove members;
    it can never add one (docs/decisions/0022).

    Keyed on the member set, so the same set is asked once however often the
    hourly run re-forms it, and kept with every label as the audit record of
    why a story was founded on the articles it was. Pairs a verdict put in
    different groups are kept apart by the next run's grouping, which is what
    stops the stray from joining the same cluster again an hour later.
    """

    __tablename__ = "cluster_check"
    __table_args__ = (Index("ix_cluster_check_member_ids", "member_ids", postgresql_using="gin"),)

    #: sha256 of the sorted member ids.
    member_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_ids: Mapped[list[uuid.UUID]] = mapped_column(PG_ARRAY(UUID(as_uuid=True)))
    #: ``[{"label": str, "article_ids": [str, ...]}, ...]``, one per occurrence.
    events: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    #: Article ids the model placed in no occurrence.
    unrelated: Mapped[list[str]] = mapped_column(JSONB)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class AttachmentCheck(Base):
    """A language model's relation of one proposed article to one open story.

    Tracking proposes an article when the cross-encoder scores it close to a
    story's anchors, and the audit of 2026-09-29 found that closeness admits
    the next match of the same team and a second fire. The model's relation
    decides membership: only ``same_event`` attaches (docs/decisions/0022).
    One row per (story, article), so a candidate refused this hour is not
    asked again the next, and the reason is kept for the audit.
    """

    __tablename__ = "attachment_check"

    story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    #: same_event | new_event | commentary | different_event
    relation: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class FoundingCheck(Base):
    """A language model's relation of one perspective to a would-be story's reports.

    A story is founded by reports, and a perspective found beside them counts
    towards the newsroom gate only when the model calls it the same
    occurrence or commentary on it, never a piece on the general subject
    (docs/decisions/0023). The story does not exist yet when this is asked, so
    the verdict is keyed on the founding reports instead: the same reports
    re-forming an hour later with the same perspective beside them find the
    answer rather than paying for it again.
    """

    __tablename__ = "founding_check"

    #: sha256 of the sorted ids of the founding reports the relation is to.
    founders_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    #: same_event | new_event | commentary | different_event
    relation: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class DebateCheck(Base):
    """A language model's answer to "which of these pieces argue one question?".

    Subject similarity puts two essays on one party or one industry side by
    side whatever they argue, so a debate founded on it alone is a topic dump.
    Before a debate is founded or grows, the model partitions the group into
    concrete questions and leaves out what argues none of them
    (docs/decisions/0023). Keyed on the member set like `ClusterCheck`, and
    a separate table because its separations mean "argue different questions",
    which must not keep two pieces apart in event discovery.
    """

    __tablename__ = "debate_check"

    #: sha256 of the sorted member ids.
    member_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_ids: Mapped[list[uuid.UUID]] = mapped_column(PG_ARRAY(UUID(as_uuid=True)))
    #: ``[{"question": str, "article_ids": [str, ...]}, ...]``, one per question.
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    #: Article ids the model placed under no shared question.
    unrelated: Mapped[list[str]] = mapped_column(JSONB)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class StoryFollowUp(Base):
    """A story founded on a new step of an earlier story's subject.

    Check B calls an article ``new_event`` when it reports an occurrence that
    follows from an open story's but is news in its own right
    (docs/decisions/0022). Such an article stays out of the older story and
    may found a story of its own; this row records that the later story was
    founded on what the model, at founding time, called the earlier story's
    next step. It reads the stored verdicts, so no model is asked again
    (docs/decisions/0028).

    Additive metadata, never membership: neither story's articles, slug or
    releases change because of it (rule 7). The row names the stories as they
    were when the link arose; which of them a reader is shown, after merges and
    retractions, is decided at read time by `unbubble_core.follow_ups`, so a
    later merge never has to rewrite a link.

    One earlier story per later one, which is the primary key: a reader's
    "what came before" is one story, and the founding verdicts name the one
    they point at most often.
    """

    __tablename__ = "story_follow_up"
    __table_args__ = (
        CheckConstraint("earlier_story_id <> later_story_id", name="follow_up_not_itself"),
        Index("ix_story_follow_up_earlier", "earlier_story_id"),
    )

    later_story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    earlier_story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), nullable=False
    )
    #: How many of the later story's founding articles check B called a new
    #: step of the earlier story, and how many founders it had. Kept so a
    #: link resting on one founder of twelve can be told from one resting on
    #: all of them when its precision is measured.
    founders_on_earlier: Mapped[int] = mapped_column(Integer, nullable=False)
    founders: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class StoryThread(Base):
    """One subject that keeps producing stories, shown as one block on the front page.

    Check B makes every new step of a subject its own story (docs/decisions/
    0027, 0028), so the Parmelin resignation, the SVP's search for a successor
    and each candidate's withdrawal are separate stories. A thread is the
    subject they share, grown from evidence already stored: follow-up links,
    and founders that check B placed on a member (docs/decisions/0032).

    Additive metadata, like a follow-up link: no story's members, slug, URL or
    releases change because of it (rule 7). A thread only grows, and two that
    a new link connects become one, the older keeping its id and its name.
    """

    __tablename__ = "story_thread"

    id: Mapped[uuid.UUID] = uuid_pk()
    #: ``{"de": ..., "fr": ..., "it": ...}``, each written from that language's
    #: headlines (rule 5). Written once, when the thread first has two
    #: published members, and never rewritten. A thread without all three is
    #: not shown (rule 8).
    label: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    labelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: The older thread this one was joined into when a link connected them.
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("story_thread.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class StoryThreadMember(Base):
    """A story's subject. At most one per story, which is the primary key."""

    __tablename__ = "story_thread_member"
    __table_args__ = (Index("ix_story_thread_member_thread", "thread_id"),)

    story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story_thread.id", ondelete="CASCADE"), nullable=False
    )
    #: Which evidence put the story here: ``follow_up`` or ``placement``.
    via: Mapped[str] = mapped_column(String(20), nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class SubjectCheck(Base):
    """Whether a link between two stories makes them one running subject.

    Asked once per pair of standing stories, earlier first, and stored with
    its reason. A follow-up link or a placement only proposes; check B's
    `new_event` reads "follows from" generously, and on 2026-10-05 it joined a
    mine explosion in the Korean demilitarised zone to a North Korean missile
    test two days later (docs/decisions/0032).
    """

    __tablename__ = "subject_check"

    earlier_story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    later_story_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("story.id", ondelete="CASCADE"), primary_key=True
    )
    same_subject: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(64))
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
    "StoryFollowUp",
    "StoryMerge",
    "StoryThread",
    "StoryThreadMember",
    "SubjectCheck",
]
