"""Outlet, newsroom and rating schemas -- the transparency layer."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import ConfigDict, Field

from unbubble_core.enums import (
    Cadence,
    Language,
    OwnershipType,
    PaywallModel,
    RatingDimension,
)
from unbubble_core.schemas.common import Citation, DisplaySchema, I18nString

#: Which side of the fög scale an outlet sits on. Bucketed server-side, so
#: the thresholds live in one place and a badge can never disagree with the
#: coverage bar beside it.
LeanSide = Literal["left", "centre", "right"]


class OwnerRead(DisplaySchema):
    id: uuid.UUID
    name: str
    slug: str
    #: The exact Swiss legal term, for reading: "Aktiengesellschaft",
    #: "Genossenschaft". Precise, and not something you can filter a list by.
    legal_form: str | None = None
    #: The same fact bucketed, which is what the filters act on.
    ownership_type: OwnershipType | None = None
    for_profit: bool | None = None
    publicly_traded: bool | None = None
    #: Named only where control sits with a small, nameable set. Empty for a
    #: broadly held company, because "the shareholders" tells a reader nothing.
    controlled_by: str | None = None


class NewsroomRead(DisplaySchema):
    id: uuid.UUID
    name: str
    slug: str
    owner: OwnerRead


class PublisherDetail(DisplaySchema):
    """A publishing house, with everything it owns.

    Separate from `OwnerRead`, which rides along on every outlet and must stay
    small. This is the profile page: who controls the house, in what legal form,
    and which newsrooms and mastheads answer to it -- the ownership-concentration
    picture CLAUDE.md 1.2 calls a media-literacy feature in its own right, since
    the same article appearing under seven titles is one newsroom's work.
    """

    id: uuid.UUID
    name: str
    slug: str
    legal_form: str | None = None
    ownership_type: OwnershipType | None = None
    for_profit: bool | None = None
    publicly_traded: bool | None = None
    controlled_by: str | None = None
    #: Where the ownership claims came from. Rendered as a link, because an
    #: assertion about who owns a newspaper travels with its source for the same
    #: reason every rating does (CLAUDE.md 1.3).
    #: Who holds what. Rendered as a bar, not a sentence: a share split is a
    #: quantity, and "75% X, 25% Y" is read at a glance as a chart and skimmed
    #: past as prose.
    shareholders: list[dict[str, Any]] = []
    #: The people who control or run the house, public record only.
    key_people: list[dict[str, Any]] = []
    #: Co-holdings with other publishers we track.
    ties: list[dict[str, Any]] = []
    source_url: str | None = None
    notes_md: str | None = None
    #: Its newsrooms, each with the mastheads it publishes.
    newsrooms: list[PublisherNewsroom] = []


class PublisherNewsroom(DisplaySchema):
    id: uuid.UUID
    name: str
    slug: str
    outlets: list[OutletRead] = []


class RatingRead(DisplaySchema):
    """Never a bare number: value, scale and citation travel together."""

    model_config = ConfigDict(from_attributes=True, frozen=True, populate_by_name=True)

    dimension: RatingDimension
    value: float
    scale: str = Field(description="e.g. 'foeg_-100_100'")
    citation: Citation = Field(validation_alias="source_citation")


class OutletRead(DisplaySchema):
    id: uuid.UUID
    name: str
    slug: str
    url: str
    language: Language
    region: str | None = None
    paywall_model: PaywallModel
    cadence: Cadence
    newsroom: NewsroomRead
    #: Empty for outlets fög did not measure -- notably all Italian titles.
    #: The UI says "no fög rating" honestly rather than inventing one.
    ratings: list[RatingRead] = []
    #: The bucket ``ratings`` puts this outlet in, or None when fög never
    #: measured this title. Derived, but served rather than computed in the
    #: browser: the thresholds are configuration, and a frontend copy of them
    #: would drift.
    lean: LeanSide | None = None
    #: The publisher's own icon, hotlinked (CLAUDE.md 8.2). Absent for an
    #: outlet with none on record -- the UI falls back to a monogram rather
    #: than a generic newspaper glyph, which would misrepresent the source.
    favicon_url: str | None = None


class OutletDetail(OutletRead):
    description_md: I18nString | None = None
    article_count_30d: int = 0


PublisherDetail.model_rebuild()
PublisherNewsroom.model_rebuild()
