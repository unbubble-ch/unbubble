"""One text, several URLs: a newsroom's own update chain is not further coverage.

The measured shapes this encodes: NZZ and watson keep the article id in the URL
across a re-headlining, SRF does not but keeps the body; and two *different*
French articles about one event reached cosine 0.953 and 0.959, so a lower
similarity bar alone would collapse real coverage.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_pipeline.clustering.syndication import (
    body_names_headline,
    body_overlap,
    identical_text_edges,
    update_chain_edges,
    url_article_id,
)

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
NOW = datetime(2026, 9, 10, 20, 0, tzinfo=UTC)


def test_the_publishers_article_id_survives_a_new_headline() -> None:
    assert url_article_id(
        "https://www.nzz.ch/panorama/reisecar-in-graubuenden-verunfallt-ld.10023365"
    ) == url_article_id(
        "https://www.nzz.ch/panorama/reisecar-in-graubuenden-verunfallt-mehrere-tote-ld.10023365"
    )
    assert url_article_id("https://www.blick.ch/schweiz/car-gekippt-id22249217.html") == "22249217"
    assert (
        url_article_id("https://www.watson.ch/schweiz/polizeirapport/474196443-unfall")
        == "474196443"
    )
    # SRF carries none, and a date is not an id.
    assert url_article_id("https://www.srf.ch/news/schweiz/reisecar-verunfallt") is None
    assert url_article_id("https://example.ch/2026/09/10/ein-artikel") is None


def test_an_updated_ticker_overlaps_its_earlier_version() -> None:
    first = (
        "Ein Reisecar ist zwischen Susch und Zernez verunfallt. Mehrere Helikopter im Einsatz. " * 4
    )
    updated = first + "Die Polizei bestätigt mehrere Tote und Verletzte. Das Wrack wird geborgen."
    different = (
        "Das Reiseunternehmen äussert sich nach dem Unglück und spricht den Familien Beileid aus. "
        "Der Car war auf dem Rückweg in die Niederlande, wie der Sprecher am Abend mitteilte. " * 3
    )
    assert body_overlap(first, updated) > 0.5
    assert body_overlap(first, different) < 0.1
    assert body_overlap("", updated) == 0.0


def _article(
    outlet_id: uuid.UUID,
    url: str,
    *,
    hours: float = 0.0,
    language: Language = Language.DE,
    title: str = "Reisecar verunfallt",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        outlet_id=outlet_id,
        url=url,
        title=title,
        language=language,
        published_at=NOW + timedelta(hours=hours),
    )


class _Store:
    """Every article retrieves every other one at the given score."""

    def __init__(self, ids: list[uuid.UUID], score: float = 0.95) -> None:
        self.ids, self.score = ids, score

    def neighbours(self, _vector, *, limit, since, exclude_article_id, score_threshold):  # type: ignore[no-untyped-def]
        if self.score < score_threshold:
            return []
        return [
            SimpleNamespace(article_id=i, score=self.score)
            for i in self.ids
            if i != exclude_article_id
        ][:limit]


def test_same_outlet_pairs_are_chains_only_when_confirmed() -> None:
    srf, nzz = uuid.uuid4(), uuid.uuid4()
    body = (
        "Ein Reisecar ist zwischen Susch und Zernez verunfallt, mehrere Helikopter im Einsatz. " * 5
    )
    srf_a = _article(srf, "https://www.srf.ch/news/schweiz/reisecar-verunfallt")
    srf_b = _article(srf, "https://www.srf.ch/news/schweiz/reisecar-mehrere-tote", hours=2)
    srf_other = _article(srf, "https://www.srf.ch/news/schweiz/das-ist-bekannt", hours=3)
    nzz_a = _article(nzz, "https://www.nzz.ch/panorama/reisecar-ld.10023365", hours=1)
    nzz_b = _article(nzz, "https://www.nzz.ch/panorama/reisecar-tote-ld.10023365", hours=2)
    late = _article(nzz, "https://www.nzz.ch/panorama/rueckblick-ld.10023365", hours=80)
    articles = [srf_a, srf_b, srf_other, nzz_a, nzz_b, late]
    by_id = {a.id: a for a in articles}
    vectors = {a.id: [1.0] for a in articles}
    bodies = {
        srf_a.id: body,
        srf_b.id: body + " Die Polizei bestätigt mehrere Tote.",
        srf_other.id: "Was über das Unglück bekannt ist, im Überblick, Stand heute Morgen. " * 6,
    }

    edges = update_chain_edges(_Store(list(by_id)), by_id, vectors, bodies, SETTINGS, NOW)  # type: ignore[arg-type]

    pairs = {frozenset((e.a, e.b)) for e in edges}
    assert frozenset((srf_a.id, srf_b.id)) in pairs, "same body, new headline"
    assert frozenset((nzz_a.id, nzz_b.id)) in pairs, "same URL id"
    assert frozenset((srf_a.id, srf_other.id)) not in pairs, "same outlet, different piece"
    assert frozenset((srf_a.id, nzz_a.id)) not in pairs, "never across outlets"
    assert frozenset((nzz_a.id, late.id)) not in pairs, "outside the window"


def test_nothing_is_retrieved_below_the_similarity_floor() -> None:
    outlet = uuid.uuid4()
    a = _article(outlet, "https://x.ch/a-ld.1234567")
    b = _article(outlet, "https://x.ch/b-ld.1234567", hours=1)
    by_id = {a.id: a, b.id: b}
    vectors = {a.id: [1.0], b.id: [1.0]}

    assert (
        update_chain_edges(_Store(list(by_id), score=0.5), by_id, vectors, {}, SETTINGS, NOW) == []
    )  # type: ignore[arg-type]


def test_identical_bodies_are_asserted_as_edges() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    bodies = {
        a: "Warum der Ruf nach  Wahlen\nin der Ukraine kaum verfängt",
        b: "Warum der Ruf nach Wahlen in der Ukraine kaum verfängt",
        c: "Anderer Text über Wahlen",
    }
    titles = {
        a: "Warum der Ruf nach Wahlen kaum verfängt",
        b: "Wie die Ukraine und ihr Präsident zu Wahlen stehen",
        c: "Wahlen",
    }
    edges = identical_text_edges(bodies, titles)
    assert len(edges) == 1 and {edges[0].a, edges[0].b} == {a, b} and edges[0].score == 1.0


# The Blick video of a SpaceX launch and one about the neutrality vote both
# stored the same "Jetzt folgen" block as their body, became one syndication
# group, and the launch followed the vote interview into the vote story.
PROMO = (
    "Jetzt folgen – und nichts von Olympia verpassen. Mit der neuen Funktion bleibst du "
    "während der Winterspiele immer auf dem Laufenden."
)


def test_a_shared_boilerplate_body_is_not_one_text() -> None:
    launch, vote = uuid.uuid4(), uuid.uuid4()
    edges = identical_text_edges(
        {launch: PROMO, vote: PROMO},
        {launch: "Hier startet die SpaceX-Rakete", vote: "«Der Abstimmungskampf war schwierig»"},
    )
    assert edges == []


def test_a_headline_with_no_content_word_is_not_held_against_its_body() -> None:
    assert body_names_headline("Ja, und?", "Irgendein Text")
    assert body_names_headline("Xhaka spricht", "Granit XHAKA äussert sich")
    assert not body_names_headline("Hier startet die SpaceX-Rakete", PROMO)


def test_a_shared_boilerplate_body_is_not_an_update_chain() -> None:
    blick = uuid.uuid4()
    launch = _article(blick, "https://www.blick.ch/video/spacex/03ygf7l", title="SpaceX startet")
    vote = _article(
        blick, "https://www.blick.ch/video/wobmann/y580k04", hours=27, title="Abstimmungskampf"
    )
    by_id = {launch.id: launch, vote.id: vote}
    vectors = {a_id: [1.0] for a_id in by_id}
    bodies = {launch.id: PROMO, vote.id: PROMO}

    assert update_chain_edges(_Store(list(by_id)), by_id, vectors, bodies, SETTINGS, NOW) == []  # type: ignore[arg-type]
