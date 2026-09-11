"""Builders for the display shapes, for use in tests.

Shipped with the package rather than copied into each test suite. The suites
that need a served outlet live in three distributions -- core, the API, and
anything a contributor adds -- and each grew its own half-complete literal. When
``lean_left_max`` stopped having a default, that cost thirty-five failures in
one file and would have cost more in the others had they built outlets too.

The rule these encode: **a builder fills every required field, and nothing
else.** Optional fields stay at their schema defaults unless a caller asks,
so a test that cares about `ratings` says so and a test that does not is not
quietly given some. Override anything through ``**overrides``.

Import path is ``unbubble_core.testing``; it is not imported by any runtime
code path and carries no dependency the package does not already have.
"""

from __future__ import annotations

import uuid
from typing import Any

from unbubble_core.config import Settings

__all__ = ["newsroom_payload", "outlet_payload", "owner_payload", "rating_payload"]


def owner_payload(**overrides: Any) -> dict[str, Any]:
    """The publisher as it rides along on every outlet."""
    return {"id": uuid.uuid4(), "name": "Publisher", "slug": "publisher"} | overrides


def newsroom_payload(**overrides: Any) -> dict[str, Any]:
    """The editorial unit. The gate counts these, not mastheads."""
    payload = {
        "id": uuid.uuid4(),
        "name": "Newsroom",
        "slug": "newsroom",
        "owner": owner_payload(),
    }
    return payload | overrides


def rating_payload(dimension: str, value: float, scale: str, **overrides: Any) -> dict[str, Any]:
    """A rating always travels with its citation, in tests as in production.

    There is no builder shortcut for an uncited score, because there is no such
    thing in this product: an unsourced badge is the one claim unbubble must
    never make (docs/product.md 1.3).
    """
    payload = {
        "dimension": dimension,
        "value": value,
        "scale": scale,
        "source_citation": {
            "study": "test study",
            "measured_title": "test title",
            "year": 2024,
        },
    }
    return payload | overrides


def outlet_payload(settings: Settings | None = None, **overrides: Any) -> dict[str, Any]:
    """An outlet as the API serves it, thresholds included.

    The thresholds come from ``settings`` rather than from literals, which is
    the same reason the API serves them instead of letting the browser assume:
    one source for where the scale is cut.
    """
    settings = settings or Settings(_env_file=None)
    payload: dict[str, Any] = {
        "id": uuid.uuid4(),
        "name": "Outlet",
        "slug": "outlet",
        "url": "https://example.ch",
        "language": "de",
        "paywall_model": "free",
        "cadence": "daily",
        "newsroom": newsroom_payload(),
        "lean_left_max": settings.lean_left_max,
        "lean_right_min": settings.lean_right_min,
    }
    return payload | overrides
