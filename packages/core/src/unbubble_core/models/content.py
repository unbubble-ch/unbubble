"""Articles (display store) and article content (analysis store).

This module is the structural expression of docs/legal.md 2.2. ``Article``
holds only display-safe fields. ``ArticleContent`` holds full text and is the
**analysis store**: it has no Pydantic schema and no API code path, ever. A
nightly retention job purges its rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from unbubble_core.enums import ArticleKind, FulltextStatus, Language
from unbubble_core.models.base import Base, TimestampMixin, enum_column, uuid_pk

if TYPE_CHECKING:
    from unbubble_core.models.clustering import ClusterMember
    from unbubble_core.models.media import Feed, Outlet


class Article(TimestampMixin, Base):
    """Display store. Everything here may legitimately be served by the API."""

    __tablename__ = "article"
    __table_args__ = (
        Index("ix_article_published_at", text("published_at DESC")),
        Index("ix_article_outlet_published", "outlet_id", "published_at"),
        Index("ix_article_syndication_group", "syndication_group_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    outlet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outlet.id", ondelete="CASCADE"))
    feed_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("feed.id", ondelete="SET NULL"))

    url: Mapped[str] = mapped_column(String(1000), unique=True)
    canonical_url: Mapped[str | None] = mapped_column(String(1000))

    title: Mapped[str] = mapped_column(Text)
    #: Capped at ``settings.teaser_max_chars`` on write. Never a full lede.
    teaser: Mapped[str | None] = mapped_column(String(400))

    language: Mapped[Language] = mapped_column(enum_column(Language, "language"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    is_opinion: Mapped[bool | None] = mapped_column(Boolean)
    #: Report, perspective or discard (docs/decisions/0023), NULL until the
    #: classifier has read the article. Written beside ``is_opinion``, never
    #: instead of it: the two answer different questions.
    kind: Mapped[ArticleKind | None] = mapped_column(enum_column(ArticleKind, "article_kind"))
    #: The classifier's one-sentence reason, for an operator auditing a kind.
    kind_reason: Mapped[str | None] = mapped_column(String(400))
    paywalled: Mapped[bool] = mapped_column(Boolean, default=False)

    #: The preview image the publisher itself nominates for third parties via
    #: og:image. A URL, not a copy: nothing is fetched, cached or re-hosted
    #: here, and whether it is ever handed to a browser is decided by
    #: ``settings.display_preview_images``. Unlike a headline, a photograph has
    #: no brevity defence, so displaying one is a question for counsel rather
    #: than a styling choice -- see unbubble_pipeline.crawl.preview.
    preview_image_url: Mapped[str | None] = mapped_column(String(1000))

    #: Who the photograph belongs to, as the publisher's own page states it --
    #: "keystone-sda.ch / Aaron Favila". NULL means the page stated none we
    #: could read, and that is the whole point of the column rather than a gap
    #: in it: a press photo is usually the agency's work, not the outlet's, so
    #: an outlet's permission cannot cover it and naming the photographer is
    #: what separates a preview from an appropriation (Art. 9 Abs. 1 URG).
    #: Read only at fetch time, because the page is not kept afterwards --
    #: see unbubble_pipeline.crawl.credit.
    preview_image_credit: Mapped[str | None] = mapped_column(String(200))

    #: Which reading produced the credit, from ``crawl.credit.PREFERENCE``.
    #: Kept so a wrong credit on a live page can be traced to the mechanism
    #: that produced it without re-fetching the article to guess.
    preview_image_credit_source: Mapped[str | None] = mapped_column(String(40))

    #: Set by near-duplicate detection; syndicated copies share a group.
    syndication_group_id: Mapped[uuid.UUID | None]
    #: True for the copy chosen to represent its syndication group.
    is_syndication_primary: Mapped[bool] = mapped_column(Boolean, default=True)

    #: How many times the fetcher has tried this article. A `teaser_only`
    #: result used to be terminal -- `fetch_fulltext` selected only `PENDING`
    #: -- so one thin or interrupted fetch marked an article teaser-only for
    #: good, and the reader saw "Bezahlartikel" on a free article for ever.
    #: Bounded so a page that really is thin is not re-fetched indefinitely.
    fulltext_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fulltext_status: Mapped[FulltextStatus] = mapped_column(
        enum_column(FulltextStatus, "fulltext_status"), default=FulltextStatus.PENDING
    )

    #: One-line gist in the other two languages, from Stage 1 extraction:
    #: ``{"de": "...", "fr": "...", "it": "..."}``.
    gists: Mapped[dict[str, str] | None]

    #: The newsroom's own headline in each language, from Stage 1 extraction.
    #: ``title`` stays exactly as published -- this is a parallel field, never
    #: a replacement, so the original is always one lookup away and nothing
    #: overwrites what a publisher actually printed.
    title_translations: Mapped[dict[str, str] | None]

    #: Stage 1 structured extraction (claims, frame, tone, quote). Display-safe
    #: by construction: it is unbubble's own analysis, not the article text.
    extraction: Mapped[dict[str, Any] | None]

    outlet: Mapped[Outlet] = relationship(back_populates="articles")
    feed: Mapped[Feed | None] = relationship(back_populates="articles")
    content: Mapped[ArticleContent | None] = relationship(
        back_populates="article", cascade="all, delete-orphan", uselist=False
    )
    cluster_memberships: Mapped[list[ClusterMember]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )


class ArticleContent(Base):
    """ANALYSIS STORE -- full text. No API schema. No API code path. Ever.

    If you are about to import this class from ``unbubble_api``, stop: that is
    the one thing the architecture forbids (docs/legal.md 2.2). A test in
    ``packages/core/tests`` asserts the API package never references it.
    """

    __tablename__ = "article_content"
    __table_args__ = (Index("ix_article_content_purge_after", "purge_after"),)

    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="CASCADE"), primary_key=True
    )
    fulltext: Mapped[str] = mapped_column(Text)
    #: ``published_at + settings.fulltext_retention_days``.
    purge_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    article: Mapped[Article] = relationship(back_populates="content")


__all__ = ["Article", "ArticleContent"]
