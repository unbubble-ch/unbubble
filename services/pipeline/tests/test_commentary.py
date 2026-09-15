"""The boundary between topical neighbours and actual commentary."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from unbubble_core.models import DirectedScore
from unbubble_pipeline.clustering import commentary

#: Above the topical floor and below the same-event ceiling, which is the
#: whole band this feature lives in.
COMMENTARY_SCORE = 0.1


def _article(slug: str, published_at: datetime | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=f"{slug} title",
        teaser=None,
        is_opinion=True,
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
        settings=settings(commentary_per_story=2),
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
        settings=settings(commentary_per_story=2),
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
        settings=settings(),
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
        settings=settings(),
    )

    assert linked == 1
    assert reranker.calls == []


def test_a_same_event_pair_in_both_directions_is_left_to_clustering(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    """The ceiling reads the lower direction, like clustering does: an essay
    that scores high as the query but low as the document is commentary; one
    that scores high both ways is a clustering miss and not filed here."""
    member = _article("member")
    essay = _article("essay")
    twin = _article("twin")
    pool = [(essay, 0.7), (twin, 0.69)]
    monkeypatch.setattr(commentary, "candidates", lambda *_a, **_k: (0, pool))
    texts = {member.id: "report", essay.id: "essay", twin.id: "twin"}
    reranker = fake_reranker(
        table={
            ("essay", "report"): 0.8,
            ("report", "essay"): 0.1,
            ("twin", "report"): 0.9,
            ("report", "twin"): 0.9,
        }
    )
    session = fake_session()

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        _story(member),
        store=SimpleNamespace(),
        texts=texts,
        reranker=reranker,  # type: ignore[arg-type]
        settings=settings(),
    )

    assert linked == 1
    inserts = [s for s in _on("story_commentary", session.statements) if s.startswith("INSERT")]
    assert len(inserts) == 1
    # Both directions were paid for on both candidates and both are now cached.
    assert len(reranker.calls) == 4
    assert len(_on("directed_score", session.executed)) >= 1


def test_a_story_whose_window_closed_accepts_no_new_candidates(settings) -> None:  # type: ignore[no-untyped-def]
    now = datetime(2026, 9, 15, 12, tzinfo=UTC)
    window = settings().commentary_window_days
    fresh = _story(_article("fresh", published_at=now - timedelta(days=window - 1)))
    frozen = _story(_article("old", published_at=now - timedelta(days=window + 1)))
    undated = _story(_article("undated"))

    assert commentary.accepts_new_candidates(fresh, window, now)  # type: ignore[arg-type]
    assert not commentary.accepts_new_candidates(frozen, window, now)  # type: ignore[arg-type]
    assert not commentary.accepts_new_candidates(undated, window, now)  # type: ignore[arg-type]
