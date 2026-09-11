"""Topic classification from the publisher's own section, not from our reading.

Sport is the one topic the product excludes (docs/project-status.md 10 (open item 11), decided
2026-08-28): football transfers carried by Blick and watson clear the
three-newsroom gate legitimately and are not what a perspective product is for.
Measured before the rule was written: 14.7 % of all articles sit in a sport
section by URL, and 73 of 486 published stories had at least half their members
there -- 15 % of the review queue and of the synthesis bill.

The signal is the URL path. Every launch outlet files sport under a section
the publisher names (`/sport/`, `/fussball/`, `/calcio/` ...), so this is the
newsroom's own classification and costs nothing -- no model call, no
extraction, and auditable by reading the address. Precision was checked by
searching non-matching stories for sport vocabulary: the hits were obituaries.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

__all__ = [
    "is_sport_url",
    "sport_share",
]

#: Section segments that mean sport, matched against path segments only -- a
#: query string or a hostname never decides.
SPORT_SEGMENTS: frozenset[str] = frozenset(
    {
        "sport",
        "sports",
        "fussball",
        "football",
        "calcio",
        "soccer",
        "hockey",
        "eishockey",
        "tennis",
        "ski",
        "formel-1",
        "formel1",
        "f1",
        "olympia",
        "olympics",
        "bundesliga",
        "super-league",
        "champions-league",
        "nba",
        "nfl",
    }
)

_SEGMENT = re.compile(r"[^/]+")


def is_sport_url(url: str) -> bool:
    """True when any path segment names a sport section."""
    path = urlsplit(url).path.lower()
    return any(segment in SPORT_SEGMENTS for segment in _SEGMENT.findall(path))


def sport_share(urls: Iterable[str]) -> float:
    """Fraction of the given article URLs that sit in a sport section; 0 for none."""
    total = matched = 0
    for url in urls:
        total += 1
        matched += is_sport_url(url)
    return matched / total if total else 0.0
