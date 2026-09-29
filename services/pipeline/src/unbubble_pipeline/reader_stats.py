"""Turn Umami's answers into the figures the statistics page publishes.

Separate from the asset so it can be tested against a fake Umami without
Dagster or a database. What each figure means, and which Umami call answers
it, is in docs/analytics.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from unbubble_core.enums import Language

#: The funnel's steps, in order, and the key each is stored under.
FUNNEL = (
    ("front", "front-section-seen"),
    ("opened", "story-open"),
    ("engaged", "story-engaged"),
    ("clicked", "outbound"),
)
#: The longest gap between two steps that still counts as one path through the
#: site. An hour lets a reader finish a long story before clicking out. It is a
#: convention, not a measurement.
FUNNEL_WINDOW_MINUTES = 60

LANGUAGES = tuple(language.value for language in Language)


class UmamiReader(Protocol):
    def stats(
        self, start_ms: int, end_ms: int, *, path_regex: str | None = None
    ) -> dict[str, int]: ...
    def values(
        self,
        start_ms: int,
        end_ms: int,
        event: str,
        prop: str,
        *,
        where: tuple[str, str] | None = None,
    ) -> dict[str, int]: ...
    def goal(
        self, start_ms: int, end_ms: int, event: str, *, where: tuple[str, str] | None = None
    ) -> int: ...
    def funnel(
        self, start_ms: int, end_ms: int, events: list[str], window_minutes: int
    ) -> list[int]: ...


def site_metrics(umami: UmamiReader, start_ms: int, end_ms: int) -> dict[str, Any]:
    """The whole site's figures for one period."""
    totals = umami.stats(start_ms, end_ms)
    by_language = {
        lang: umami.stats(start_ms, end_ms, path_regex=f"^/{lang}(/|$)")["visitors"]
        for lang in LANGUAGES
    }
    steps = umami.funnel(start_ms, end_ms, [event for _, event in FUNNEL], FUNNEL_WINDOW_MINUTES)
    clicks_by_outlet = umami.values(start_ms, end_ms, "outbound", "outlet")
    return {
        **totals,
        "visitors_by_language": by_language,
        "funnel": {key: count for (key, _), count in zip(FUNNEL, steps, strict=True)},
        "readers_out": umami.goal(start_ms, end_ms, "outbound"),
        "clicks": sum(clicks_by_outlet.values()),
        "clicks_by_outlet": clicks_by_outlet,
        "clicks_by_zone": umami.values(start_ms, end_ms, "outbound", "zone"),
        "clicks_cross_language": _true(
            umami.values(start_ms, end_ms, "outbound", "cross_language")
        ),
        "clicks_paywalled": _true(umami.values(start_ms, end_ms, "outbound", "paywalled")),
    }


def outlet_metrics(
    umami: UmamiReader, start_ms: int, end_ms: int, slug: str, clicks: int
) -> dict[str, Any]:
    """One newsroom's figures: the readers unbubble sent it, and from where.

    An outlet nobody clicked costs no calls: its figures are zeros, which is
    what they are, and forty outlets times five calls is most of the run.
    """
    if not clicks:
        return {
            "clicks": 0,
            "readers": 0,
            "clicks_by_site_lang": {},
            "clicks_by_placement": {},
            "clicks_cross_language": 0,
            "clicks_paywalled": 0,
        }
    where = ("outlet", slug)
    return {
        "clicks": clicks,
        "readers": umami.goal(start_ms, end_ms, "outbound", where=where),
        "clicks_by_site_lang": umami.values(start_ms, end_ms, "outbound", "site_lang", where=where),
        "clicks_by_placement": umami.values(start_ms, end_ms, "outbound", "placement", where=where),
        "clicks_cross_language": _true(
            umami.values(start_ms, end_ms, "outbound", "cross_language", where=where)
        ),
        "clicks_paywalled": _true(
            umami.values(start_ms, end_ms, "outbound", "paywalled", where=where)
        ),
    }


def collect(
    umami: UmamiReader, start_ms: int, end_ms: int, slugs: Iterable[str]
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The site's figures and every outlet's, for one period."""
    site = site_metrics(umami, start_ms, end_ms)
    clicks = site["clicks_by_outlet"]
    return site, {
        slug: outlet_metrics(umami, start_ms, end_ms, slug, clicks.get(slug, 0)) for slug in slugs
    }


def _true(counts: dict[str, int]) -> int:
    """Umami reports a boolean property's values as the strings it stored."""
    return counts.get("true", 0)
