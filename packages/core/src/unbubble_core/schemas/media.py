"""Outlet, newsroom and rating schemas -- the transparency layer."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import ConfigDict, Field

from unbubble_core.enums import Cadence, Language, PaywallModel, RatingDimension
from unbubble_core.schemas.common import Citation, DisplaySchema, I18nString

#: Which side of the fög scale an outlet sits on. Bucketed server-side, so
#: the thresholds live in one place and a badge can never disagree with the
#: coverage bar beside it.
LeanSide = Literal["left", "centre", "right"]


class OwnerRead(DisplaySchema):
    id: uuid.UUID
    name: str
    slug: str
    legal_form: str | None = None


class NewsroomRead(DisplaySchema):
    id: uuid.UUID
    name: str
    slug: str
    owner: OwnerRead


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
    #: Whether the publisher's own headers permit framing their articles
    #: (seeds/outlets.yaml documents how this was checked, per outlet).
    embeddable: bool = False


class OutletDetail(OutletRead):
    description_md: I18nString | None = None
    article_count_30d: int = 0
