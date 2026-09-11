"""The boundary between topical neighbours and actual commentary."""

import uuid
from types import SimpleNamespace

from unbubble_pipeline.clustering import commentary

#: Above the topical floor and below the same-event ceiling, which is the
#: whole band this feature lives in.
COMMENTARY_SCORE = 0.1


def _article(slug: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=f"{slug} title",
        is_opinion=True,
        outlet=SimpleNamespace(slug=slug, newsroom_id=uuid.uuid4()),
    )


def test_linking_replaces_the_set_and_enforces_the_cap(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    member = _article("member")
    candidates = [(_article(f"candidate-{i}"), 0.8 - i / 100) for i in range(4)]
    monkeypatch.setattr(commentary, "candidates", lambda *_args, **_kwargs: (0, candidates))

    story = SimpleNamespace(
        id=uuid.uuid4(),
        slug="story",
        source_revision=1,
        story_articles=[SimpleNamespace(article_id=member.id, article=member)],
        commentary=[],
    )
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
    assert str(session.statements[0]).startswith("DELETE FROM story_commentary")
    assert len(session.statements) == 3, "one replacement delete plus two capped inserts"
    assert story.source_revision == 2


def test_no_qualifying_candidates_clears_stale_links(  # type: ignore[no-untyped-def]
    monkeypatch, fake_session, fake_reranker, settings
) -> None:
    member = _article("member")
    stale = _article("stale")
    monkeypatch.setattr(commentary, "candidates", lambda *_args, **_kwargs: (0, []))
    story = SimpleNamespace(
        id=uuid.uuid4(),
        slug="story",
        source_revision=1,
        story_articles=[SimpleNamespace(article_id=member.id, article=member)],
        commentary=[SimpleNamespace(article_id=stale.id, article=stale)],
    )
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
