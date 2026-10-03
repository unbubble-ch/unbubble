"""What the front-page rules need to know about a story.

The ranking algorithm used to be typed against ``StorySummary``, an HTTP
response model. That is backwards: relevance, balance and section fit are rules
about coverage, and expressing them in terms of one endpoint's output ties a
domain decision to a serialisation format. The practical cost showed up in the
callers -- `capacity.py` and the balance tests had to fabricate
response-shaped objects to ask a question about ranking.

These protocols say exactly what the rules read and nothing more: ten
attributes on a story, one on an outlet, three on a rating. Anything with that
shape can be ranked, which is what makes the rules testable with a few small
objects and what lets the pipeline reuse them later without importing an API
schema.

Every member is declared as a read-only property on purpose. A protocol
attribute is invariant, so `list[RatingRead]` would not satisfy
`Sequence[RatedLike]`; a property is covariant and does.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from unbubble_core.enums import RatingDimension

__all__ = [
    "CoverageLike",
    "LeanTallyLike",
    "OutletLike",
    "RankableStory",
    "RatingLike",
]


@runtime_checkable
class RatingLike(Protocol):
    """A quality or position score. `value` is absent for a classification."""

    @property
    def dimension(self) -> RatingDimension: ...

    @property
    def value(self) -> float | None: ...

    @property
    def scale(self) -> str: ...


@runtime_checkable
class OutletLike(Protocol):
    """Only the ratings matter to ranking: prestige is read off them."""

    @property
    def ratings(self) -> Sequence[RatingLike]: ...


@runtime_checkable
class LeanTallyLike(Protocol):
    """How many distinct newsrooms sit in one bucket of the scale."""

    @property
    def newsrooms(self) -> int: ...


@runtime_checkable
class CoverageLike(Protocol):
    """The shape of a story's coverage, which is what the page ranks on.

    `unrated` is deliberately absent: no front-page rule reads it. Unrated
    coverage neither establishes nor breaks a blind spot, because fög measured
    no Italian-language title and counting one as an opposing side would assert
    something the study never said (docs/sources.md 3.3).
    """

    @property
    def left(self) -> LeanTallyLike: ...

    @property
    def centre(self) -> LeanTallyLike: ...

    @property
    def right(self) -> LeanTallyLike: ...

    @property
    def by_language(self) -> Mapping[str, int]: ...

    @property
    def lean_spread(self) -> float | None: ...


@runtime_checkable
class RankableStory(Protocol):
    """Everything the front-page rules read off a story."""

    @property
    def id(self) -> uuid.UUID: ...

    @property
    def newsroom_count(self) -> int: ...

    @property
    def first_published_at(self) -> datetime | None: ...

    @property
    def active_at(self) -> datetime | None: ...

    @property
    def language_coverage(self) -> Sequence[str]: ...

    @property
    def unique_perspective(self) -> bool: ...

    @property
    def kind(self) -> str: ...

    @property
    def outlets(self) -> Sequence[OutletLike]: ...

    @property
    def coverage(self) -> CoverageLike: ...

    @property
    def commentary_count(self) -> int: ...
