"""What the reader-statistics collector asks Umami, and what it stores.

The calls themselves were checked against a real Umami 3.3.1 seeded with
known events (docs/analytics.md). These pin the mapping from its answers to
the stored figures, so a refactor cannot silently swap clicks for readers.
"""

from typing import Any

from unbubble_pipeline.reader_stats import collect


class FakeUmami:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def stats(self, start_ms: int, end_ms: int, *, path_regex: str | None = None) -> dict[str, int]:
        self.calls.append(("stats", path_regex))
        visitors = {None: 60, "^/de(/|$)": 30, "^/fr(/|$)": 20, "^/it(/|$)": 10}[path_regex]
        return {"pageviews": visitors * 2, "visitors": visitors, "visits": visitors}

    def values(
        self,
        start_ms: int,
        end_ms: int,
        event: str,
        prop: str,
        *,
        where: tuple[str, str] | None = None,
    ) -> dict[str, int]:
        self.calls.append(("values", prop, where))
        if where:
            return {"site_lang": {"fr": 3}, "placement": {"lead": 3}}.get(
                prop, {"true": 3, "false": 0}
            )
        return {
            "outlet": {"le-temps": 3, "nzz": 12},
            "zone": {"centre": 15},
            "cross_language": {"true": 3, "false": 12},
            "paywalled": {"true": 12, "false": 3},
        }[prop]

    def goal(
        self, start_ms: int, end_ms: int, event: str, *, where: tuple[str, str] | None = None
    ) -> int:
        self.calls.append(("goal", where))
        return 2 if where else 11

    def funnel(
        self, start_ms: int, end_ms: int, events: list[str], window_minutes: int
    ) -> list[int]:
        self.calls.append(("funnel", tuple(events)))
        return [60, 40, 20, 11]


def test_site_figures_keep_clicks_and_readers_apart() -> None:
    site, _ = collect(FakeUmami(), 0, 1, [])
    assert site["visitors"] == 60
    assert site["visitors_by_language"] == {"de": 30, "fr": 20, "it": 10}
    assert site["funnel"] == {"front": 60, "opened": 40, "engaged": 20, "clicked": 11}
    assert site["readers_out"] == 11
    assert site["clicks"] == 15
    assert site["clicks_cross_language"] == 3
    assert site["clicks_paywalled"] == 12


def test_an_outlet_nobody_clicked_costs_no_calls() -> None:
    umami = FakeUmami()
    _, outlets = collect(umami, 0, 1, ["le-temps", "blick"])
    assert outlets["blick"] == {
        "clicks": 0,
        "readers": 0,
        "clicks_by_site_lang": {},
        "clicks_by_placement": {},
        "clicks_cross_language": 0,
        "clicks_paywalled": 0,
    }
    assert not [call for call in umami.calls if call[-1] == ("outlet", "blick")]
    assert outlets["le-temps"]["readers"] == 2
    assert outlets["le-temps"]["clicks_by_site_lang"] == {"fr": 3}
