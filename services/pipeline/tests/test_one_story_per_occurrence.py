"""One occurrence, one story: the shapes of the Parmelin resignation of 2026-10-02.

That morning one occurrence became five stories, and the biggest of them, 31
articles from ten newsrooms, was written eight times and never published
(docs/evaluations/2026-10-02-story-fragmentation.md). Two mechanisms did it,
and each test here pins one link of them:

* Reports that check B had called commentary on the open story went back to
  discovery, where perspectives lifted them over the gate as a second story.
* The ingest lane attached new members while the synthesis lane was writing
  and reviewing, so the drafts described an older source set every hour.

And one that made re-writes of released stories cost more than the settings
say: the cooldown never applied once the sources had grown.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, Language, StoryStatus, SynthesisStatus
from unbubble_pipeline.clustering import confirm, group
from unbubble_pipeline.clustering.gate import by_kind
from unbubble_pipeline.clustering.grouping import Edge
from unbubble_pipeline.clustering.rerank_edges import ordered
from unbubble_pipeline.clustering.tracking import hold_for_first_review
from unbubble_pipeline.jobs import (
    SYNTHESIS_AFTER_INGEST,
    SYNTHESIS_EVERY,
    SYNTHESIS_OVERDUE,
    synthesis_skip_reason,
)
from unbubble_pipeline.review.queue import awaiting_first_review
from unbubble_pipeline.synthesis.selection import offer
from unbubble_pipeline.synthesis.triage import REVIEWER_PREFIX

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
NOW = datetime(2026, 10, 2, 9, 47, tzinfo=UTC)


def _article(title: str, kind: ArticleKind) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(), title=title, kind=kind, url="https://news.example/schweiz/a"
    )


# --- the duplicate: a report called commentary must not found -------------------------


def test_a_report_called_commentary_is_reported_apart_from_the_members(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    core = uuid.uuid4()
    ticker = _article("Per Ende 2026 – Bundesrat Guy Parmelin tritt zurück", ArticleKind.REPORT)
    legacy = _article("Guy Parmelin tritt zurück: Das Erbe des Langsamstarters", ArticleKind.REPORT)
    successors = _article("Wer folgt auf Parmelin? Diese Namen fallen", ArticleKind.REPORT)
    verdicts = {ticker.id: "same_event", legacy.id: "commentary", successors.id: "new_event"}
    monkeypatch.setattr(confirm, "check_attachments", lambda *_a, **_k: verdicts)

    out = confirm.filter_attachments(
        Mock(),
        Mock(),
        SETTINGS,
        {a.id: core for a in (ticker, legacy, successors)},
        anchors_of={core: []},
        articles={a.id: a for a in (ticker, legacy, successors)},
    )

    assert out.kept == {ticker.id: core}
    assert out.commentary == {legacy.id: core}
    # A new occurrence is free to found its own story, as before.
    assert successors.id not in out.kept and successors.id not in out.commentary


def test_without_the_commentary_reports_the_perspectives_found_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 09:47 run: three reports check B had just called commentary on the
    open story, five perspectives on the resignation, all one blob.
    Discovery used to cluster them together and found
    `guy-parmelin-tritt-aus-dem-bundesrat-zurueck` on the reports."""
    core = uuid.uuid4()
    reports = [
        _article("Guy Parmelin tritt zurück: Das Erbe des Langsamstarters", ArticleKind.REPORT),
        _article("Guy Parmelin démissionne, voici la rente à vie", ArticleKind.REPORT),
        _article("Vom Alibi-Kandidaten zum Staatsmann", ArticleKind.REPORT),
    ]
    perspectives = [
        _article(title, ArticleKind.PERSPECTIVE)
        for title in (
            "KOMMENTAR - Mit ihm verliert die Schweiz einen Pragmatiker",
            "BILDSTRECKE - Ein Leben zwischen Nationalrat und Weinberg",
            "11 überraschende Fakten über Guy Parmelin",
            "Le terrien vaudois propulsé au sommet de l'Etat",
            "Démission du Conseil fédéral: comment se dire adieu?",
        )
    ]
    everything = [*reports, *perspectives]
    monkeypatch.setattr(
        confirm, "check_attachments", lambda *_a, **_k: {r.id: "commentary" for r in reports}
    )
    outcome = confirm.filter_attachments(
        Mock(),
        Mock(),
        SETTINGS,
        {r.id: core for r in reports},
        anchors_of={core: []},
        articles={a.id: a for a in reports},
    )
    held = outcome.held | set(outcome.commentary)

    ids = [a.id for a in everything]
    scores = {ordered(a, b): 0.8 for i, a in enumerate(ids) for b in ids[i + 1 :]}
    edges = [Edge(a, b, s) for (a, b), s in scores.items()]

    def clusters(pool: list[uuid.UUID]) -> list[list[uuid.UUID]]:
        kept = set(pool)
        return group(
            pool,
            [e for e in edges if e.a in kept and e.b in kept],
            {pair: s for pair, s in scores.items() if set(pair) <= kept},
            distance_cut=SETTINGS.cluster_distance_cut,
            max_cluster_size=SETTINGS.cluster_max_size,
        ).clusters

    by_id = {a.id: a for a in everything}
    before = clusters(ids)
    assert any(by_kind(by_id[m] for m in c).reports for c in before)

    after = clusters([a for a in ids if a not in held])
    assert after, "the perspectives still cluster, and wait for the commentary linker"
    assert not any(by_kind(by_id[m] for m in c).reports for c in after)


# --- where such a report goes: beside the story, labelled «Einordnung»----------------


def _linked_article(slug: str, kind: ArticleKind) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=f"{slug} title",
        teaser=None,
        kind=kind,
        published_at=NOW,
        outlet=SimpleNamespace(slug=slug, newsroom_id=uuid.uuid4()),
    )


def _link(
    monkeypatch: pytest.MonkeyPatch,
    fake_session: Any,
    fake_reranker: Any,
    *,
    perspectives: list[SimpleNamespace],
    reports: list[SimpleNamespace],
    verdicts: dict[uuid.UUID, str] | None,
    per_story: int = 3,
    score: float = 0.0,
) -> tuple[int, Any, Any]:
    """Link one story whose retrieval found ``perspectives`` and for which check B
    stored ``commentary`` on ``reports``; ``verdicts`` None runs without the check."""
    from unbubble_pipeline.clustering import commentary

    member = _linked_article("member", ArticleKind.REPORT)
    story = SimpleNamespace(
        id=uuid.uuid4(),
        slug="guy-parmelin-tritt-als-bundesrat-zurueck",
        source_revision=1,
        story_articles=[SimpleNamespace(article_id=member.id, article=member, added_at=None)],
        commentary=[],
    )
    monkeypatch.setattr(
        commentary, "candidates", lambda *_a, **_k: (0, [(p, 0.8) for p in perspectives])
    )
    monkeypatch.setattr(commentary, "placed_reports", lambda _session, _story_id: reports)
    monkeypatch.setattr(
        commentary, "check_attachments", lambda *_a, **_k: verdicts if verdicts else {}
    )
    vectors = {member.id: [1.0, 0.0], **{r.id: [0.8, 0.6] for r in reports}}
    store = SimpleNamespace(vector_of=vectors.get)
    session = fake_session()
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, commentary_per_story=per_story, commentary_check=verdicts is not None
    )
    linked, _ = commentary.link_commentary(
        session,
        story,  # type: ignore[arg-type]
        store=store,  # type: ignore[arg-type]
        reranker=fake_reranker(score),
        settings=settings,
        client=object() if verdicts is not None else None,  # type: ignore[arg-type]
    )
    inserts = [x for x in session.statements if "INSERT INTO story_commentary" in str(x)]
    return linked, inserts, story


def test_a_report_check_b_placed_is_linked_though_retrieval_missed_it(
    monkeypatch: pytest.MonkeyPatch, fake_session: Any, fake_reranker: Any
) -> None:
    """On a 31-member story each member's neighbours are mostly other members,
    so the report is added from its verdict, and kept below the reranker floor
    that only proposes candidates to the check."""
    legacy = _linked_article("tages-anzeiger", ArticleKind.REPORT)
    linked, inserts, story = _link(
        monkeypatch,
        fake_session,
        fake_reranker,
        perspectives=[],
        reports=[legacy],
        verdicts={legacy.id: "commentary"},
    )
    assert linked == 1 and len(inserts) == 1
    params = inserts[0].compile().params
    assert params["article_id"] == legacy.id
    assert params["topic_similarity"] == pytest.approx(0.8), "the cosine to the member"
    assert story.source_revision == 2, "a new link is a new source set"


def test_a_placed_report_takes_a_slot_like_any_link(
    monkeypatch: pytest.MonkeyPatch, fake_session: Any, fake_reranker: Any
) -> None:
    legacy = _linked_article("tages-anzeiger", ArticleKind.REPORT)
    column = _linked_article("weltwoche", ArticleKind.PERSPECTIVE)
    linked, _, _ = _link(
        monkeypatch,
        fake_session,
        fake_reranker,
        perspectives=[column],
        reports=[legacy],
        verdicts={legacy.id: "commentary", column.id: "commentary"},
        per_story=1,
        score=0.9,
    )
    assert linked == 1


def test_a_placed_report_counts_towards_the_stories_per_article(
    monkeypatch: pytest.MonkeyPatch, fake_session: Any, fake_reranker: Any
) -> None:
    from unbubble_pipeline.clustering import commentary

    legacy = _linked_article("tages-anzeiger", ArticleKind.REPORT)
    occurrences = commentary.Occurrences(SimpleNamespace(), SimpleNamespace(), SETTINGS)  # type: ignore[arg-type]
    full = {uuid.uuid4() for _ in range(SETTINGS.commentary_stories_per_article)}
    occurrences.placements = lambda ids, story_id: {legacy.id: full}  # type: ignore[method-assign]
    occurrences.same = lambda a, b: False  # type: ignore[method-assign]
    story = SimpleNamespace(id=uuid.uuid4())
    assert occurrences.eligible(story, [(legacy, 0.8)]) == []  # type: ignore[arg-type]


def test_only_check_b_commentary_on_this_story_places_a_report(fake_session: Any) -> None:
    from unbubble_pipeline.clustering import commentary

    session = fake_session()
    commentary.placed_reports(session, uuid.uuid4())
    sql = str(session.statements[0])
    assert "attachment_check.relation" in sql and "attachment_check.story_id" in sql
    assert "article.kind" in sql
    assert "NOT IN (SELECT story_article.article_id" in sql, "a member is commentary nowhere"


def test_a_linked_report_is_shown_and_a_discard_never_is() -> None:
    from unbubble_core.sources import is_confirmed_commentary

    shown = {k: is_confirmed_commentary(SimpleNamespace(kind=k)) for k in ArticleKind}  # type: ignore[arg-type]
    assert shown == {
        ArticleKind.REPORT: True,
        ArticleKind.PERSPECTIVE: True,
        ArticleKind.DISCARD: False,
    }
    assert not is_confirmed_commentary(SimpleNamespace(kind=None))  # type: ignore[arg-type]


# --- the release that never came: hold growth during the first review -----------------


def _row(lang: Language, version: int, revision: int, *, reviewed: bool = False) -> Any:
    reviews = [SimpleNamespace(reviewer=f"{REVIEWER_PREFIX}deepseek-flash")] if reviewed else []
    return SimpleNamespace(
        language=lang,
        version=version,
        status=SynthesisStatus.DRAFT,
        source_revision=revision,
        reviews=reviews,
    )


def _candidate(revision: int, rows: list[Any], **kw: Any) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        status=kw.get("status", StoryStatus.CANDIDATE),
        published_release_id=kw.get("release"),
        source_revision=revision,
        syntheses=rows,
    )


def test_a_candidate_with_a_complete_unreviewed_draft_set_awaits_its_first_review() -> None:
    drafts = [_row(lang, 7, 7) for lang in Language]
    assert awaiting_first_review(_candidate(7, drafts))  # type: ignore[arg-type]


def test_drafts_for_older_sources_a_verdict_or_a_release_end_the_wait() -> None:
    every = list(Language)
    # Sources moved on since the drafts: nothing current to review.
    assert not awaiting_first_review(_candidate(8, [_row(x, 7, 7) for x in every]))  # type: ignore[arg-type]
    # Reviewed: published, or raised and waiting for a person.
    reviewed = [_row(x, 7, 7, reviewed=True) for x in every]
    assert not awaiting_first_review(_candidate(7, reviewed))  # type: ignore[arg-type]
    # Two languages only.
    assert not awaiting_first_review(_candidate(7, [_row(x, 7, 7) for x in every[:2]]))  # type: ignore[arg-type]
    # Already on the page: growth builds beside the release.
    rows = [_row(x, 7, 7) for x in every]
    assert not awaiting_first_review(_candidate(7, rows, release=uuid.uuid4()))  # type: ignore[arg-type]
    held = _candidate(7, rows, status=StoryStatus.HELD)
    assert not awaiting_first_review(held)  # type: ignore[arg-type]


def test_attachments_to_a_story_under_its_first_review_wait_one_run() -> None:
    core, other = uuid.uuid4(), uuid.uuid4()
    late, elsewhere = uuid.uuid4(), uuid.uuid4()

    kept, deferred = hold_for_first_review({late: core, elsewhere: other}, {core})

    assert kept == {elsewhere: other}
    assert deferred == {late}


# --- the lanes: synthesis in the gap after ingest --------------------------------------


def _reason(**kw: Any) -> str | None:
    base: dict[str, Any] = {
        "lane_busy": False,
        "ingest_busy": False,
        "last_synthesis": NOW - timedelta(hours=1),
        "last_ingest_end": NOW - timedelta(minutes=2),
        "now": NOW,
    }
    return synthesis_skip_reason(**{**base, **kw})


def test_synthesis_starts_in_the_gap_an_ingest_run_leaves() -> None:
    assert _reason() is None


def test_synthesis_waits_while_ingest_attaches() -> None:
    """The :12 tick of 2026-10-02 fell inside every :07 ingest run."""
    assert _reason(ingest_busy=True) == "waiting for the ingest run to finish"


def test_synthesis_does_not_start_just_before_the_next_ingest_run() -> None:
    late = NOW - SYNTHESIS_AFTER_INGEST - timedelta(minutes=1)
    assert _reason(last_ingest_end=late) == "waiting for the gap after the next ingest run"


def test_synthesis_runs_at_most_once_an_hour_and_never_twice_at_once() -> None:
    assert _reason(last_synthesis=NOW - SYNTHESIS_EVERY + timedelta(minutes=1)) == "not due yet"
    assert _reason(lane_busy=True) == "a synthesis run is in flight"


def test_a_stuck_ingest_lane_does_not_stop_synthesis() -> None:
    overdue = NOW - SYNTHESIS_OVERDUE
    assert _reason(ingest_busy=True, last_synthesis=overdue) is None
    assert _reason(ingest_busy=True, last_synthesis=None) is None


# --- re-writes of a released story follow the cost rules --------------------------------

#: Off-peak, so only the cooldown and `outgrown` can say no.
AFTERNOON = datetime(2026, 10, 2, 14, 0, tzinfo=UTC)
COOLDOWN = timedelta(hours=SETTINGS.resynthesis_cooldown_hours)


@pytest.fixture
def grown(monkeypatch: pytest.MonkeyPatch) -> None:
    """`outgrown` has its own tests; here a story grew a newsroom at ``grew_at``."""
    from unbubble_pipeline.synthesis import selection

    def outgrown(story: Any, since: datetime) -> str | None:
        return "1 new newsroom(s)" if story.grew_at and story.grew_at > since else None

    monkeypatch.setattr(selection, "outgrown", outgrown)


FIRST_DAY = timedelta(hours=SETTINGS.resynthesis_cooldown_first_day_hours)
DAY = timedelta(hours=SETTINGS.resynthesis_first_day_hours)


def _offer(
    *,
    delivered: bool,
    attempted: datetime | None,
    released: datetime | None,
    grew: datetime | None,
    first: datetime | None = None,
    settings: Settings = SETTINGS,
) -> str:
    """``released`` is the live release; ``first`` the first one, by default the same."""
    story = SimpleNamespace(grew_at=grew, published_release_id=uuid.uuid4() if released else None)
    return offer(
        story,  # type: ignore[arg-type]
        delivered=delivered,
        last_attempt=attempted,
        released_at=released,
        first_released_at=first or released,
        now=AFTERNOON,
        settings=settings,
    )


def test_the_cooldown_settings_are_two_hours_then_six_after_a_day() -> None:
    assert SETTINGS.resynthesis_cooldown_first_day_hours == 2
    assert SETTINGS.resynthesis_first_day_hours == 24
    assert SETTINGS.resynthesis_cooldown_hours == 6


def test_a_first_synthesis_never_waits(grown: None) -> None:
    """The Parmelin story had no release: each round went straight out."""
    recent = AFTERNOON - timedelta(minutes=5)
    assert _offer(delivered=False, attempted=recent, released=None, grew=recent) == "now"
    assert _offer(delivered=False, attempted=None, released=None, grew=None) == "now"


def test_on_its_first_day_a_growing_story_waits_the_short_cooldown(grown: None) -> None:
    released = AFTERNOON - timedelta(hours=5)
    grew = AFTERNOON - timedelta(minutes=10)
    inside = AFTERNOON - FIRST_DAY + timedelta(minutes=1)
    outside = AFTERNOON - FIRST_DAY - timedelta(minutes=1)
    assert _offer(delivered=False, attempted=inside, released=released, grew=grew) == "skip"
    assert _offer(delivered=False, attempted=outside, released=released, grew=grew) == "now"


def test_after_its_first_day_a_growing_story_waits_the_long_cooldown(grown: None) -> None:
    """112 of 143 re-writes of released stories came inside the six hours."""
    first = AFTERNOON - DAY - timedelta(hours=6)
    released = AFTERNOON - timedelta(hours=10)
    grew = AFTERNOON - timedelta(minutes=10)
    inside = AFTERNOON - COOLDOWN + timedelta(minutes=1)
    outside = AFTERNOON - COOLDOWN - timedelta(minutes=1)
    kw: dict[str, Any] = {"delivered": False, "released": released, "first": first, "grew": grew}
    assert _offer(attempted=inside, **kw) == "skip"
    assert _offer(attempted=outside, **kw) == "now"


def test_the_first_day_is_counted_from_the_first_release_not_the_latest(grown: None) -> None:
    """A re-release an hour ago does not restart the first day."""
    grew = AFTERNOON - timedelta(minutes=10)
    three_hours = AFTERNOON - timedelta(hours=3)
    old = {"first": AFTERNOON - DAY - timedelta(hours=1)}
    new = {"first": AFTERNOON - timedelta(hours=1)}
    common: dict[str, Any] = {
        "delivered": False,
        "attempted": three_hours,
        "released": AFTERNOON - timedelta(hours=1),
        "grew": grew,
    }
    assert _offer(**common, **old) == "skip"
    assert _offer(**common, **new) == "now"


def test_both_phases_read_their_settings(grown: None) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        resynthesis_cooldown_first_day_hours=1,
        resynthesis_first_day_hours=12,
        resynthesis_cooldown_hours=3,
    )
    grew = AFTERNOON - timedelta(minutes=10)
    ninety = AFTERNOON - timedelta(minutes=90)
    young = AFTERNOON - timedelta(hours=11)
    older = AFTERNOON - timedelta(hours=13)
    kw: dict[str, Any] = {"delivered": False, "attempted": ninety, "grew": grew}
    assert _offer(released=young, settings=settings, **kw) == "now"
    assert _offer(released=older, settings=settings, **kw) == "skip"


def test_growth_is_read_against_the_release_readers_have(grown: None) -> None:
    """A re-write the guardrails rejected after the newsroom arrived is
    tried again: the reader's release still lacks that newsroom."""
    released = AFTERNOON - timedelta(hours=12)
    grew = AFTERNOON - timedelta(hours=9)
    rejected_attempt = AFTERNOON - timedelta(hours=8)
    assert (
        _offer(delivered=False, attempted=rejected_attempt, released=released, grew=grew) == "now"
    )
    # Nothing a reader could see changed since the release.
    assert (
        _offer(delivered=False, attempted=rejected_attempt, released=released, grew=None) == "skip"
    )


@pytest.mark.parametrize("age", [timedelta(hours=5), timedelta(hours=40)])
def test_a_rewrite_on_the_page_waits_for_the_off_peak_tariff_in_both_phases(
    grown: None, monkeypatch: pytest.MonkeyPatch, age: timedelta
) -> None:
    # The model fields are read through their env aliases, not by name.
    monkeypatch.setenv("UNBUBBLE_MODEL_SYNTHESIS", "deepseek-flash")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    peak = datetime(2026, 9, 14, 8, 0, tzinfo=UTC)  # a Monday, 08:00 UTC
    story = SimpleNamespace(grew_at=peak - timedelta(hours=1), published_release_id=uuid.uuid4())
    decision = offer(
        story,  # type: ignore[arg-type]
        delivered=False,
        last_attempt=peak - COOLDOWN - timedelta(hours=1),
        released_at=peak - age,
        first_released_at=peak - age,
        now=peak,
        settings=settings,
    )
    assert decision == "defer"
