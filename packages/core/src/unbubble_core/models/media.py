"""The media landscape: owners, newsrooms, mastheads, ratings and feeds.

The newsroom/masthead separation is load-bearing (CLAUDE.md 3.3 and 6): the
story gate counts *newsrooms*, while the UI shows *outlets*. The three SRG
portals share an owner but are distinct newsrooms.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from unbubble_core.enums import (
    Cadence,
    FeedKind,
    Language,
    OwnershipType,
    PaywallModel,
    RatingDimension,
)
from unbubble_core.models.base import Base, TimestampMixin, enum_column, uuid_pk

if TYPE_CHECKING:
    from unbubble_core.models.content import Article


class Owner(TimestampMixin, Base):
    """Publishing house or holding. Ownership research lives in ``notes_md``."""

    __tablename__ = "owner"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    #: The exact Swiss legal term, for display: "Aktiengesellschaft
    #: (Familienbesitz)", "Genossenschaft". Precise, and unfilterable.
    legal_form: Mapped[str | None] = mapped_column(String(120))
    #: The same fact bucketed, so a reader can filter on it.
    ownership_type: Mapped[OwnershipType | None] = mapped_column(
        enum_column(OwnershipType, "ownership_type")
    )
    #: Whether the owner distributes profit. A Genossenschaft, a Stiftung and a
    #: fee-funded broadcaster are all "not private" in ordinary speech but differ
    #: in who they answer to, so this is tracked separately from the type rather
    #: than inferred from it.
    for_profit: Mapped[bool | None] = mapped_column(Boolean)
    #: Traded on a public exchange. Only TX Group among the launch set.
    publicly_traded: Mapped[bool | None] = mapped_column(Boolean)
    #: The people or bodies who actually control it, where that is a small and
    #: nameable set -- a family, a proprietor. Empty for broadly held companies,
    #: because "the shareholders" tells a reader nothing.
    controlled_by: Mapped[str | None] = mapped_column(String(200))
    #: Who holds what, as ``[{"name": ..., "percent": 25, "note": ...}]``.
    #:
    #: Structured rather than folded into `controlled_by` because a share split
    #: is a quantity and belongs on a chart: "75% Familie Ringier und CEO Marc
    #: Walder, 25% Die Mobiliar" is a sentence nobody reads, and the same fact
    #: as a bar is understood at a glance. `percent` is omitted where no figure
    #: is published -- a holder with no number is still a holder, and inventing
    #: one to complete the chart would be the worst kind of tidy.
    shareholders: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    #: ``[{"name": ..., "role": ..., "note": ...}]`` -- the people who actually
    #: control or run the house, and only those whose role is a matter of public
    #: record (commercial register, or the company's own publication).
    key_people: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    #: Co-holdings with other publishers we track:
    #: ``[{"publisher": "<owner slug>", "via": "ZT Medien, Radio 32"}]``.
    #: Swiss media concentration is not only about what a house owns outright
    #: but about who it owns things *with*, and that is a graph rather than a
    #: list (CLAUDE.md 1.2).
    ties: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    #: Where the ownership claims on this row come from. Ownership is an
    #: assertion about real companies and real people, and it travels with its
    #: source for the same reason every rating does (CLAUDE.md 1.3).
    source_url: Mapped[str | None] = mapped_column(String(400))
    notes_md: Mapped[str | None] = mapped_column(Text)
    wikidata_qid: Mapped[str | None] = mapped_column(String(24))
    logo: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    newsrooms: Mapped[list[Newsroom]] = relationship(back_populates="owner")


class Newsroom(TimestampMixin, Base):
    """The actual editorial unit -- the granularity the story gate counts."""

    __tablename__ = "newsroom"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("owner.id", ondelete="RESTRICT"))
    #: Where the desk physically sits. Not the publisher's registered seat: the
    #: two differ often enough to matter -- Ringier is registered in Zofingen and
    #: the Blick newsroom is in Zürich -- and it is the desk's location that
    #: says something about whose Switzerland a story is reported from.
    city: Mapped[str | None] = mapped_column(String(120))
    #: Editor-in-chief, from the outlet's own Impressum. A newsroom is a group of
    #: people making choices, and naming who leads it is the same transparency
    #: move as naming who owns the house.
    editor_in_chief: Mapped[str | None] = mapped_column(String(200))
    #: The Impressum the two fields above were read from. Art. 322 StGB obliges
    #: every Swiss publisher to keep one current, which makes it both the right
    #: source and a checkable one.
    source_url: Mapped[str | None] = mapped_column(String(400))
    notes_md: Mapped[str | None] = mapped_column(Text)

    owner: Mapped[Owner] = relationship(back_populates="newsrooms")
    outlets: Mapped[list[Outlet]] = relationship(back_populates="newsroom")


class Outlet(TimestampMixin, Base):
    """The masthead readers actually know."""

    __tablename__ = "outlet"

    id: Mapped[uuid.UUID] = uuid_pk()
    newsroom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("newsroom.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(200), unique=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    url: Mapped[str] = mapped_column(String(500))
    language: Mapped[Language] = mapped_column(enum_column(Language, "language"))
    region: Mapped[str | None] = mapped_column(String(60))
    paywall_model: Mapped[PaywallModel] = mapped_column(
        enum_column(PaywallModel, "paywall_model"), default=PaywallModel.FREE
    )
    cadence: Mapped[Cadence] = mapped_column(enum_column(Cadence, "cadence"), default=Cadence.DAILY)
    #: Shown on the outlet profile: what unbubble does and does not claim.
    description_md: Mapped[dict[str, str] | None]
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    #: The publisher's own icon, hotlinked like the article preview images
    #: (CLAUDE.md 8.2): the reader's browser fetches it from the publisher, we
    #: never copy or resize it. Discovered by hand from each site's own
    #: `<link rel="icon">` (or its domain-root `/favicon.ico` fallback) and
    #: recorded in seeds/outlets.yaml -- eleven static rows do not need a
    #: crawler of their own.
    favicon_url: Mapped[str | None] = mapped_column(String(500))
    wikidata_qid: Mapped[str | None] = mapped_column(String(24))
    #: Year the title was founded, and the city its newsroom sits in.
    #:
    #: Imported from Wikidata rather than diffed against it, and the distinction
    #: is the rule: **Wikidata fills what we hold nothing for, and is only ever
    #: compared against what we do.** A founding year is not in the commercial
    #: register and no publisher prints it in an Impressum, so there is no
    #: authoritative value for a crowd-sourced one to overwrite -- unlike a legal
    #: form or an owner, where Zefix wins and Wikidata is merely the alarm.
    founded_year: Mapped[int | None] = mapped_column(Integer)
    headquarters: Mapped[str | None] = mapped_column(String(120))
    #: The title's own logo, hotlinked from Commons under its own licence, with
    #: the credit that licence requires.
    logo: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    #: The opening paragraph of the outlet's Wikipedia article, per language,
    #: with the article URL. CC BY-SA like the photographs, so it renders with
    #: its credit or not at all.
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    #: Everything MQR published about this brand in one place: rank, the three
    #: sub-scores, and the year-on-year change.
    #:
    #: A jsonb block rather than five more `outlet_rating` rows, because it is
    #: one study reporting one brand from several angles -- splitting it into
    #: separate ratings would repeat the same citation five times and invite a
    #: reader to compare a reporting score against a perception score as though
    #: they were independent findings.
    quality_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    newsroom: Mapped[Newsroom] = relationship(back_populates="outlets")
    ratings: Mapped[list[OutletRating]] = relationship(
        back_populates="outlet", cascade="all, delete-orphan"
    )
    feeds: Mapped[list[Feed]] = relationship(back_populates="outlet", cascade="all, delete-orphan")
    articles: Mapped[list[Article]] = relationship(back_populates="outlet")


class OutletRating(TimestampMixin, Base):
    """Never a bare number: a rating always carries its provenance.

    ``source_citation`` records the *exact measured title* -- nzz.ch's fög score
    must never be transferred to NZZ am Sonntag (CLAUDE.md 3.1).
    """

    __tablename__ = "outlet_rating"
    __table_args__ = (
        UniqueConstraint(
            "outlet_id", "dimension", "scale", "valid_from", name="outlet_rating_unique_period"
        ),
        Index("ix_outlet_rating_lookup", "outlet_id", "dimension", "valid_to"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    outlet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outlet.id", ondelete="CASCADE"))
    dimension: Mapped[RatingDimension] = mapped_column(
        enum_column(RatingDimension, "rating_dimension")
    )
    #: Null for a rating that is a *classification* rather than a measurement.
    #:
    #: fög places an outlet on a -100..+100 axis; unbubble's own judgement places
    #: it on a side and nothing finer. Writing a number there to make the column
    #: non-null would invent precision no source has, and the invented figure
    #: would then be indistinguishable from a measured one in every query that
    #: reads this table -- which is exactly the failure this model was shaped to
    #: prevent. So the number is absent, and `side` carries the claim instead.
    value: Mapped[float | None] = mapped_column(Float)
    #: Set only when `value` is null: the classification, stated directly.
    side: Mapped[str | None] = mapped_column(String(10))
    #: e.g. ``'foeg_-100_100'``, ``'mqr_2024'`` or ``'unbubble_editorial'``.
    scale: Mapped[str] = mapped_column(String(60))
    #: Study name, exact measured title, year and URL.
    source_citation: Mapped[dict[str, str]]
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)

    outlet: Mapped[Outlet] = relationship(back_populates="ratings")


class Feed(TimestampMixin, Base):
    """An RSS feed or sitemap. Sitemaps are the fallback for the weeklies."""

    __tablename__ = "feed"
    __table_args__ = (CheckConstraint("crawl_delay_seconds >= 0", name="crawl_delay_non_negative"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    outlet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outlet.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(String(500), unique=True)
    kind: Mapped[FeedKind] = mapped_column(enum_column(FeedKind, "feed_kind"), default=FeedKind.RSS)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    crawl_delay_seconds: Mapped[float] = mapped_column(Float, default=2.0)

    # Conditional-request bookkeeping: be a polite crawler.
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    etag: Mapped[str | None] = mapped_column(String(300))
    last_modified: Mapped[str | None] = mapped_column(String(120))
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(Text)

    #: Per-feed ingestion options, kept out of code so a source can be tuned
    #: without a deploy. Recognised keys for ``kind='sitemap'``:
    #: ``child_pattern`` (regex narrowing a sitemap index), ``max_children``,
    #: ``lookback_days``.
    config: Mapped[dict[str, Any] | None]

    outlet: Mapped[Outlet] = relationship(back_populates="feeds")
    articles: Mapped[list[Article]] = relationship(back_populates="feed")


__all__ = ["Feed", "Newsroom", "Outlet", "OutletRating", "Owner"]
