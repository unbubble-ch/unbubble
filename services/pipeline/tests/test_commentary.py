"""The boundary between topical neighbours and actual commentary."""

import uuid
from types import SimpleNamespace

from unbubble_core.rerank import RerankResult
from unbubble_pipeline.clustering import commentary


class FakeSession:
    def __init__(self) -> None:
        self.statements: list[object] = []

    def execute(self, statement: object) -> None:
        self.statements.append(statement)


class FakeReranker:
    def score(self, _query: str, candidates: list[str]) -> list[RerankResult]:
        # Above the topical floor and below the same-event ceiling.
        return [RerankResult(index=i, score=0.1) for i in range(len(candidates))]


def _article(slug: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=f"{slug} title",
        is_opinion=True,
        outlet=SimpleNamespace(slug=slug, newsroom_id=uuid.uuid4()),
    )


def _settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "commentary_window_days": 7,
        "commentary_neighbours": 20,
        "commentary_topic_min": 0.56,
        "commentary_rerank_max": 12,
        "commentary_per_story": 2,
        "commentary_event_min": 0.05,
        "rerank_threshold": 0.15,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_linking_replaces_the_set_and_enforces_the_cap(monkeypatch) -> None:  # type: ignore[no-untyped-def]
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
    session = FakeSession()

    linked, unvectorised = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        story,
        store=SimpleNamespace(),
        texts=texts,
        reranker=FakeReranker(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert (linked, unvectorised) == (2, 0)
    assert str(session.statements[0]).startswith("DELETE FROM story_commentary")
    assert len(session.statements) == 3, "one replacement delete plus two capped inserts"
    assert story.source_revision == 2


def test_no_qualifying_candidates_clears_stale_links(monkeypatch) -> None:  # type: ignore[no-untyped-def]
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
    session = FakeSession()

    linked, _ = commentary.link_commentary(  # type: ignore[arg-type]
        session,
        story,
        store=SimpleNamespace(),
        texts={member.id: "member"},
        reranker=FakeReranker(),  # type: ignore[arg-type]
        settings=_settings(),  # type: ignore[arg-type]
    )

    assert linked == 0
    assert len(session.statements) == 1
    assert str(session.statements[0]).startswith("DELETE FROM story_commentary")
    assert story.source_revision == 2
