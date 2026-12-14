"""The boundary between topical neighbours and actual commentary."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from unbubble_core.enums import ArticleKind
from unbubble_core.models import DirectedScore
from unbubble_pipeline.clustering import commentary

#: Above the topical floor.
COMMENTARY_SCORE = 0.1


@pytest.fixture(autouse=True)
def _no_placed_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    """These cases are about perspectives found by retrieval. The fake session
    answers every query with what a test queued, so the reports check B placed
    on a story (decision 0027) are stubbed to none here and tested on their
    own in test_one_story_per_occurrence."""
    monkeypatch.setattr(commentary, "placed_reports", lambda _session, _story_id: [])


def _article(slug: str, published_at: datetime | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=f"{slug} title",
        teaser=None,
        is_opinion=None,
        kind=ArticleKind.PERSPECTIVE,
        published_at=published_at,
        outlet=SimpleNamespace(slug=slug, newsroom_id=uuid.uuid4()),
    )


def _story(member: SimpleNamespace, commentary_links: list[Any] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        slug="story",
        source_revision=1,
        story_articles=[SimpleNamespace(article_id=member.id, article=member)],
        commentary=commentary_links or [],
    )


def _on(table: str, statements: list[Any]) -> list[str]:
    return [str(s) for s in statements if table in str(s)]


def test_linking_replaces_the_set_and_enforces_the_cap(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    member = _article("member")
    candidates = [(_article(f"candidate-{i}"), 0.8 - i / 100) for i in range(4)]
    monkeypatch.setattr(commentary, "candidates", lambda *_args, **_kwargs: (0, candidates))
    story = _story(member)
    texts = {member.id: "member", **{article.id: article.title for article, _ in candidates}}
    session = fake_session()

    linked, unvectorised = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        story,
        store=SimpleNamespace(),
        texts=texts,
        reranker=fake_reranker(COMMENTARY_SCORE),  # type: ignore[arg-type]
        settings=settings(commentary_per_story=2, commentary_check=False),
    )

    assert (linked, unvectorised) == (2, 0)
    links = _on("story_commentary", session.statements)
    assert links[0].startswith("DELETE FROM story_commentary")
    assert len(links) == 3, "one replacement delete plus two capped inserts"
    assert story.source_revision == 2


def test_no_qualifying_candidates_clears_stale_links(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    member = _article("member")
    stale = _article("stale")
    monkeypatch.setattr(commentary, "candidates", lambda *_args, **_kwargs: (0, []))
    story = _story(member, [SimpleNamespace(article_id=stale.id, article=stale)])
    session = fake_session()

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        story,
        store=SimpleNamespace(),
        texts={member.id: "member"},
        reranker=fake_reranker(COMMENTARY_SCORE),  # type: ignore[arg-type]
        settings=settings(commentary_per_story=2, commentary_check=False),
    )

    assert linked == 0
    assert len(session.statements) == 1
    assert str(session.statements[0]).startswith("DELETE FROM story_commentary")
    assert story.source_revision == 2


def test_texts_are_built_from_the_articles_when_not_supplied(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    """The asset used to retrieve the candidate pool once for the texts and the
    linker a second time for the scoring; one retrieval is enough."""
    member = _article("member")
    candidate = _article("candidate")
    monkeypatch.setattr(commentary, "candidates", lambda *_a, **_k: (0, [(candidate, 0.7)]))
    reranker = fake_reranker(COMMENTARY_SCORE)

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        fake_session(),
        _story(member),
        store=SimpleNamespace(),
        reranker=reranker,  # type: ignore[arg-type]
        settings=settings(commentary_check=False),
    )

    assert linked == 1
    assert reranker.calls == [("candidate title.", ["member title."])]


def test_cached_directed_scores_cost_no_model_call(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    """The second run over the same pool asks the model nothing."""
    member = _article("member")
    candidate = _article("candidate")
    monkeypatch.setattr(commentary, "candidates", lambda *_a, **_k: (0, [(candidate, 0.7)]))
    reranker = fake_reranker(COMMENTARY_SCORE)
    cached = DirectedScore(
        query_article_id=candidate.id,
        doc_article_id=member.id,
        model=reranker.model,
        score=COMMENTARY_SCORE,
    )

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        fake_session(scalars=[cached]),
        _story(member),
        store=SimpleNamespace(),
        texts={member.id: "member", candidate.id: "candidate"},
        reranker=reranker,  # type: ignore[arg-type]
        settings=settings(commentary_check=False),
    )

    assert linked == 1
    assert reranker.calls == []


def test_a_perspective_close_to_the_event_is_linked(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    """No same-event ceiling: a perspective is never tracked into a story
    (decision 0023), so the analysis of this very vote is commentary, not a
    clustering miss, however high it scores in both directions."""
    member = _article("member")
    analysis = _article("analysis")
    monkeypatch.setattr(commentary, "candidates", lambda *_a, **_k: (0, [(analysis, 0.7)]))
    reranker = fake_reranker(table={("analysis", "report"): 0.9, ("report", "analysis"): 0.9})
    session = fake_session()

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        _story(member),
        store=SimpleNamespace(),
        texts={member.id: "report", analysis.id: "analysis"},
        reranker=reranker,  # type: ignore[arg-type]
        settings=settings(commentary_check=False),
    )

    assert linked == 1
    assert reranker.calls == [("analysis", ["report"])], "one direction, the candidate's"


def test_the_pool_is_perspectives_only() -> None:
    """The candidate query reads the kind, not the opinion bit: an analysis or
    an interview is commentary material, an advertisement headed «Meinung»
    is not (decision 0023)."""
    import inspect

    source = inspect.getsource(commentary.candidates)
    assert "ArticleKind.PERSPECTIVE" in source
    assert "is_opinion" not in source


def _occurrences(settings, placed: dict[uuid.UUID, set[uuid.UUID]], same: set[uuid.UUID]):  # type: ignore[no-untyped-def]
    occ = commentary.Occurrences(SimpleNamespace(), SimpleNamespace(), settings)  # type: ignore[arg-type]
    occ.placements = lambda ids, story_id: placed  # type: ignore[method-assign]
    occ.same = lambda a, b: b in same  # type: ignore[method-assign]
    return occ


def test_a_perspective_sits_beside_at_most_three_stories(settings) -> None:  # type: ignore[no-untyped-def]
    story = _story(_article("member"))
    busy, free = _article("busy"), _article("free")
    occ = _occurrences(
        settings(),
        {busy.id: {uuid.uuid4(), uuid.uuid4(), uuid.uuid4()}, free.id: {uuid.uuid4()}},
        same=set(),
    )

    kept = occ.eligible(story, [(busy, 0.8), (free, 0.7)])  # type: ignore[arg-type]

    assert [a for a, _ in kept] == [free]
    assert occ.refused == {"cap": 1, "same_occurrence": 0}


def test_never_beside_two_stories_of_one_occurrence(settings) -> None:  # type: ignore[no-untyped-def]
    """One occurrence split into two stories must not spend two of a
    perspective's three places, and must not show it twice."""
    story = _story(_article("member"))
    twin, elsewhere = uuid.uuid4(), uuid.uuid4()
    essay, other = _article("essay"), _article("other")
    occ = _occurrences(settings(), {essay.id: {twin}, other.id: {elsewhere}}, same={twin})

    kept = occ.eligible(story, [(essay, 0.8), (other, 0.7)])  # type: ignore[arg-type]

    assert [a for a, _ in kept] == [other]
    assert occ.refused == {"cap": 0, "same_occurrence": 1}


def test_two_stories_are_one_occurrence_when_most_founders_would_attach(  # type: ignore[no-untyped-def]
    monkeypatch, settings
) -> None:
    """The statistic and threshold tracking attaches with, read in either
    direction, and asked once per pair of stories."""
    day = datetime(2026, 9, 27, 18, tzinfo=UTC)
    a1, a2, b1, b2, c1 = (_article(n, published_at=day) for n in ("a1", "a2", "b1", "b2", "c1"))
    late = _article("late", published_at=day + timedelta(hours=49))
    s_a, s_b, s_c, s_late = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    anchors = {s_a: [a1, a2], s_b: [b1, b2], s_c: [c1], s_late: [late]}
    high = settings().story_attach_threshold + 0.1
    # Every founder of one clears the attachment bar against the other's, and
    # against the story that began two days later.
    table = {commentary.ordered(x.id, y.id): high for x in (a1, a2) for y in (b1, b2, late)}
    asked: list[int] = []

    def score_pairs(_session, pairs, *_args, **_kwargs):  # type: ignore[no-untyped-def]
        asked.append(len(pairs))
        return {p: table.get(p, 0.0) for p in pairs}

    monkeypatch.setattr(commentary, "score_pairs", score_pairs)
    occ = commentary.Occurrences(SimpleNamespace(), SimpleNamespace(), settings())  # type: ignore[arg-type]
    occ._anchors_of = lambda story_id: anchors[story_id]  # type: ignore[method-assign]

    assert occ.same(s_a, s_b) and occ.same(s_b, s_a)
    assert not occ.same(s_a, s_c)
    # More than 48 hours apart is a new occurrence by rule, whatever it scores,
    # and costs no reranker request.
    assert not occ.same(s_a, s_late)
    assert asked == [4, 2], "each pair of stories scored once"


def test_a_story_whose_window_closed_accepts_no_new_candidates(settings) -> None:  # type: ignore[no-untyped-def]
    now = datetime(2026, 9, 15, 12, tzinfo=UTC)
    window = settings().commentary_window_days
    fresh = _story(_article("fresh", published_at=now - timedelta(days=window - 1)))
    frozen = _story(_article("old", published_at=now - timedelta(days=window + 1)))
    undated = _story(_article("undated"))

    assert commentary.accepts_new_candidates(fresh, window, now)  # type: ignore[arg-type]
    assert not commentary.accepts_new_candidates(frozen, window, now)  # type: ignore[arg-type]
    assert not commentary.accepts_new_candidates(undated, window, now)  # type: ignore[arg-type]


def _checked(monkeypatch, fake_session, fake_reranker, settings, relations):  # type: ignore[no-untyped-def]
    """Link three candidates with the model check answering ``relations``."""
    member = _article("member")
    pool = [(_article(name), 0.8 - i / 100) for i, name in enumerate(relations)]
    monkeypatch.setattr(commentary, "candidates", lambda *_a, **_k: (0, pool))
    answer = (
        None
        if relations == {"down": None}
        else {article.id: relations[article.outlet.slug] for article, _ in pool}
    )
    asked: list[Any] = []

    def check(_session, _client, _settings, *, story_id, anchors, candidates, purpose):  # type: ignore[no-untyped-def]
        asked.append((anchors, candidates))
        return answer

    monkeypatch.setattr(commentary, "check_attachments", check)
    session = fake_session()
    story = _story(member)
    story.story_articles[0].added_at = None
    texts = {member.id: "member", **{a.id: a.title for a, _ in pool}}
    result = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        story,
        store=SimpleNamespace(),
        texts=texts,
        reranker=fake_reranker(COMMENTARY_SCORE),  # type: ignore[arg-type]
        settings=settings(commentary_per_story=2),
        client=object(),  # type: ignore[arg-type]
    )
    return result, session, pool, asked


def test_only_a_commentary_verdict_links(
    monkeypatch, fake_session, fake_reranker, settings
) -> None:  # type: ignore[no-untyped-def]
    """Similarity proposes; the model decides. A piece on the general topic
    (`different_event`) or another occurrence is never linked, and a refused
    candidate leaves its slot to the next one (decision 0025)."""
    (linked, _), session, _pool, asked = _checked(
        monkeypatch,
        fake_session,
        fake_reranker,
        settings,
        {
            "topic": "different_event",
            "on-it": "commentary",
            "later": "new_event",
            "also": "commentary",
        },
    )
    assert linked == 2
    assert len(asked) == 1 and len(asked[0][1]) == 4, "every candidate above the floors, one call"
    inserts = [str(s) for s in session.statements if "INSERT INTO story_commentary" in str(s)]
    assert len(inserts) == 2


def test_a_failed_check_keeps_the_story_as_it_is(
    monkeypatch, fake_session, fake_reranker, settings
) -> None:  # type: ignore[no-untyped-def]
    import pytest

    with pytest.raises(commentary.CommentaryCheckFailedError):
        _checked(monkeypatch, fake_session, fake_reranker, settings, {"down": None})


def test_relinking_unchanged_commentary_preserves_added_at(
    monkeypatch, fake_session, fake_reranker, settings
) -> None:  # type: ignore[no-untyped-def]
    """Hourly re-linking must not reset `added_at` to NOW(), or `selection.outgrown`
    treats unchanged commentary as a brand-new newsroom every cooldown cycle."""
    member = _article("member")
    existing = _article("tages-anzeiger")
    original_added = datetime(2026, 11, 26, 18, 50, tzinfo=UTC)
    story = _story(
        member,
        commentary_links=[
            SimpleNamespace(article_id=existing.id, article=existing, added_at=original_added)
        ],
    )
    monkeypatch.setattr(commentary, "candidates", lambda *_a, **_k: (0, [(existing, 0.85)]))
    session = fake_session()
    texts = {member.id: "member", existing.id: existing.title}

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        story,
        store=SimpleNamespace(),
        texts=texts,
        reranker=fake_reranker(COMMENTARY_SCORE),  # type: ignore[arg-type]
        settings=settings(commentary_per_story=2, commentary_check=False),
    )

    assert linked == 1
    inserts = [s for s in session.statements if "INSERT INTO story_commentary" in str(s)]
    assert len(inserts) == 1
    params = inserts[0].compile().params
    assert params["added_at"] == original_added
