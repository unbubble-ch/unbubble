"""The shape of `seeds/*.yaml`, stated once and checked before anything is written.

`seeds/` is the authority on outlets, feeds, owners and ratings, and adding a
source is the likeliest contribution this project will receive from outside. It
was also the least safe: the loader read raw dictionaries, so a misspelled key
was silently dropped and reached the database as a default. `paywall_model` set
to `paywal_model` seeded a free outlet; a rating without a citation raised a
KeyError forty lines into a sync function with no mention of which row.

Every model here forbids unknown keys, so a typo names itself. The validators
encode the two rules that a schema alone cannot: a rating is a measurement or a
classification and never both, and a feed is polled only once someone has
confirmed it resolves and that robots.txt permits it.
"""

from __future__ import annotations

import datetime
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from unbubble_core.enums import (
    Cadence,
    FeedKind,
    Language,
    OwnershipType,
    PaywallModel,
    RatingDimension,
)

__all__ = [
    "CitationSeed",
    "FeedSeed",
    "KeyPersonSeed",
    "NewsroomSeed",
    "OutletSeed",
    "OwnerSeed",
    "RatingSeed",
    "ShareholderSeed",
    "TieSeed",
]


class SeedModel(BaseModel):
    """Base for every seed row.

    ``extra="forbid"`` is the point of this module. A seed file is edited by
    hand, usually by someone adding one outlet, and the failure mode of a
    permissive parser is that the file looks accepted while a field never
    arrives.
    """

    model_config = ConfigDict(extra="forbid")


class CitationSeed(SeedModel):
    """Where a rating came from. Never optional: an unsourced badge is the one
    claim unbubble must not make, so a rating cannot be expressed without one."""

    study: str
    #: The exact row the study measured. The studies rate overlapping but
    #: different things -- the Jahrbuch separates nzz.ch from the print NZZ,
    #: MQR rates the brand -- so which row this came from is part of the claim.
    measured_title: str
    year: int = Field(ge=1900, le=2100)
    url: str | None = None
    note: str | None = None


class RatingSeed(SeedModel):
    """One measured or classified value on one scale."""

    dimension: RatingDimension
    scale: str
    valid_from: datetime.date
    valid_to: datetime.date | None = None
    #: A study's measurement.
    value: float | None = None
    #: unbubble's own classification, used where no study measured the title.
    #: Stated as a side with no number, because a number would be invented
    #: precision that reads as a measurement in every query that touches it.
    side: str | None = None
    citation: CitationSeed

    @model_validator(mode="after")
    def _exactly_one_of_value_or_side(self) -> Self:
        if (self.value is None) == (self.side is None):
            raise ValueError(
                "a rating carries either `value` (a study measured it) or `side` "
                "(unbubble classified it), never both and never neither"
            )
        return self


class ProbeSeed(SeedModel):
    """What happened the last time someone checked this feed by hand.

    Kept in the file rather than in a commit message: of eleven guessed feed
    URLs, four 404'd and two returned 200 with no entries, so "it was reachable
    on this date and carried this many entries" is the evidence behind marking
    a feed verified.
    """

    #: Qualified because this model has a field named `date`, which would
    #: otherwise shadow the type inside the class body.
    date: datetime.date | None = None
    status: int | None = None
    entries: int | None = None


class FeedSeed(SeedModel):
    """One pollable source of article URLs."""

    url: str
    kind: FeedKind = FeedKind.RSS
    #: Confirmed to resolve *and* to be permitted by robots.txt. Unverified
    #: feeds seed inactive, so an unattended run never depends on a guess.
    verified: bool = False
    active: bool = True
    crawl_delay_seconds: float = Field(default=2.0, ge=0.0)
    #: Sitemap traversal options: child_pattern, max_children, lookback_days.
    config: dict[str, Any] | None = None
    probe: ProbeSeed | None = None

    @property
    def should_poll(self) -> bool:
        """Both flags, because they answer different questions: `verified` is
        whether we may, `active` is whether we want to."""
        return self.verified and self.active


class OutletSeed(SeedModel):
    """A masthead readers know, which belongs to exactly one newsroom."""

    slug: str
    name: str
    url: str
    language: Language
    paywall_model: PaywallModel
    cadence: Cadence
    #: Slug of the newsroom in `newsrooms.yaml`.
    newsroom: str
    active: bool = True
    region: str | None = None
    description_md: dict[str, str] | None = None
    favicon_url: str | None = None
    wikidata_qid: str | None = None
    #: False on a masthead that shares its sibling's Wikidata item: the item's
    #: founding year and seat describe the brand, so they are not this
    #: masthead's. The logo and the Wikipedia summary still apply.
    wikidata_founding_facts: bool = True
    #: This masthead's own founding year and seat, where researched. Left empty
    #: otherwise: no year beats the sibling's year.
    founded_year: int | None = None
    headquarters: str | None = None
    feeds: list[FeedSeed] = Field(default_factory=list)
    #: Empty for outlets no study measured -- notably every Italian-language
    #: title, which fög never scored. An empty list is the honest answer.
    ratings: list[RatingSeed] = Field(default_factory=list)


class NewsroomSeed(SeedModel):
    """The editorial unit. The story gate counts these, not mastheads."""

    slug: str
    name: str
    #: Slug of the owner in `owners.yaml`.
    owner: str
    city: str | None = None
    editor_in_chief: str | None = None
    source_url: str | None = None
    notes_md: str | None = None


class ShareholderSeed(SeedModel):
    """A holder, with its share where the register or the company publishes one.

    `percent` is optional because Swiss companies need not publish a share
    register, so "not disclosed" is the commonest honest answer and the chart
    renders it hatched rather than leaving the holder out.
    """

    name: str
    percent: float | None = Field(default=None, ge=0.0, le=100.0)
    note: str | None = None


class KeyPersonSeed(SeedModel):
    """A named person on the public record, in their role at this publisher."""

    name: str
    role: str
    #: Hand-verified, never matched by name: two people share a name more often
    #: than a wrong portrait is noticed.
    wikidata_qid: str | None = None
    note: str | None = None


class TieSeed(SeedModel):
    """A co-holding with another publisher we track.

    Concentration is not only what a house owns outright, and a joint venture
    with the competition is the part a masthead never shows you.
    """

    publisher: str
    via: str


class OwnerSeed(SeedModel):
    """A publishing house or holding."""

    slug: str
    name: str
    ownership_type: OwnershipType
    legal_form: str | None = None
    for_profit: bool | None = None
    publicly_traded: bool | None = None
    #: Named only where control sits with a small, nameable set. For a broadly
    #: held company "the shareholders" tells a reader nothing.
    controlled_by: str | None = None
    shareholders: list[ShareholderSeed] | None = None
    key_people: list[KeyPersonSeed] | None = None
    #: An empty list is a checked emptiness, not an unresearched one.
    ties: list[TieSeed] | None = None
    source_url: str | None = None
    notes_md: str | None = None
    wikidata_qid: str | None = None
    zefix_uid: str | None = None
