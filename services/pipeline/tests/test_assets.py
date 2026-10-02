"""Asset bodies, run with stand-ins for everything they talk to.

These exist because the clients used to be constructed inside the asset: a test
could reach the helper functions around an asset but never the asset itself, so
the parts only an asset does -- deciding what to skip, refusing to degrade --
were the untested parts. They are also the parts that publish.
"""

import uuid
from types import SimpleNamespace

import pytest
from dagster import Failure, build_asset_context

from unbubble_core.enums import Language
from unbubble_core.rerank import RerankerUnavailableError
from unbubble_core.schemas.methodology import (
    CostStats,
    GuardrailStats,
    MethodologyFigures,
    TriageStats,
)
from unbubble_pipeline.assets import clustering as clustering_assets
from unbubble_pipeline.assets import methodology
from unbubble_pipeline.assets.clustering import embed, link_commentary
from unbubble_pipeline.assets.ingestion import retention_purge
from unbubble_pipeline.assets.methodology import methodology_figures, methodology_report


def _article(title: str = "Eine Meldung") -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        outlet_id=uuid.uuid4(),
        language=Language.DE,
        published_at=None,
        title=title,
        teaser="Teaser",
    )


class FakeLlm:
    """Returns one vector per text, and remembers what it was asked."""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.batches.append(texts)
        return [[float(len(text)), 1.0] for text in texts]

    def client(self) -> "FakeLlm":
        """The `llm` resource's interface."""
        return self


class TestEmbed:
    def test_only_what_the_store_lacks_is_sent_to_the_model(
        self,
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
    ) -> None:
        """The asset runs hourly over a window most of which is already
        indexed, so "embed everything in the window" would pay for the whole
        corpus every hour."""
        known, missing = _article("Schon indexiert"), _article("Neu")
        store = fake_vector_store({known.id: [0.0, 1.0]})
        session = fake_session(scalars=[known, missing])
        llm = FakeLlm()

        result = embed(
            build_asset_context(resources={"db": session, "llm": llm, "vector_store": store})
        )

        assert result.value == 1
        assert [point.article_id for point in store.upserted] == [missing.id]
        assert llm.batches == [["Neu. Teaser"]]

    def test_a_fully_indexed_window_costs_nothing(
        self,
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
    ) -> None:
        article = _article()
        store = fake_vector_store({article.id: [0.0, 1.0]})
        llm = FakeLlm()

        result = embed(
            build_asset_context(
                resources={
                    "db": fake_session(scalars=[article]),
                    "llm": llm,
                    "vector_store": store,
                }
            )
        )

        assert result.value == 0
        assert llm.batches == [], "a quiet hour must not call the embedding service at all"

    def test_the_collection_is_ensured_before_anything_is_written(
        self,
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
    ) -> None:
        """Qdrant is derived data that a backfill rebuilds, so an empty or
        newly-widened collection is a normal state this asset must create."""
        store = fake_vector_store()
        embed(
            build_asset_context(
                resources={"db": fake_session(scalars=[]), "llm": FakeLlm(), "vector_store": store}
            )
        )
        assert store.ensured == 1


class TestLinkCommentary:
    def test_an_unreachable_reranker_fails_the_asset(
        self,
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
        fake_reranker,  # type: ignore[no-untyped-def]
    ) -> None:
        """Cosine cannot tell "comments on this event" from "shares this
        vocabulary", so a link drawn without the cross-encoder would carry our
        credibility to a wrong one. Failing leaves the existing links standing
        (docs/decisions/0010)."""
        session = fake_session()
        context = build_asset_context(
            resources={
                "db": session,
                "llm": FakeLlm(),
                "vector_store": fake_vector_store(),
                "reranker": fake_reranker(healthy=False),
            }
        )
        with pytest.raises(RerankerUnavailableError):
            link_commentary(context)
        assert session.statements == [], "it must fail before touching the database"

    def test_a_story_whose_window_closed_is_left_as_it_is(
        self,
        monkeypatch,  # type: ignore[no-untyped-def]
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
        fake_reranker,  # type: ignore[no-untyped-def]
    ) -> None:
        """Re-scoring every published story's frozen pool was most of the
        asset's 21 to 26 minutes per run (measured 2026-09-15). A story that can
        gain no candidate is skipped and keeps its links."""
        from datetime import UTC, datetime, timedelta

        def story(age_days: int) -> SimpleNamespace:
            article = _article()
            article.published_at = datetime.now(UTC) - timedelta(days=age_days)
            return SimpleNamespace(
                slug=f"story-{age_days}",
                last_activity_at=article.published_at,
                story_articles=[SimpleNamespace(article_id=article.id, article=article)],
            )

        fresh, frozen = story(1), story(60)
        monkeypatch.setattr(clustering_assets, "published_stories", lambda _s: [fresh, frozen])
        linked: list[str] = []

        def fake_link(_session, story, **_kwargs):  # type: ignore[no-untyped-def]
            linked.append(story.slug)
            return 1, 0

        monkeypatch.setattr(clustering_assets, "link_story_commentary", fake_link)
        context = build_asset_context(
            resources={
                "db": fake_session(),
                "llm": FakeLlm(),
                "vector_store": fake_vector_store(),
                "reranker": fake_reranker(),
            }
        )

        result = link_commentary(context)

        assert linked == ["story-1"]
        assert result.metadata["stories_frozen"].value == 1
        assert result.metadata["stories"].value == 1

    def test_a_run_stops_scoring_at_its_request_budget_and_defers_the_rest(
        self,
        monkeypatch,  # type: ignore[no-untyped-def]
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
        fake_reranker,  # type: ignore[no-untyped-def]
        settings,  # type: ignore[no-untyped-def]
    ) -> None:
        """A cold cache must not turn one run into three hours: the newest
        stories are scored, the rest keep their links until the next run."""
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)

        def story(hours_ago: int) -> SimpleNamespace:
            article = _article()
            article.published_at = now - timedelta(hours=hours_ago)
            return SimpleNamespace(
                slug=f"story-{hours_ago}h",
                last_activity_at=now - timedelta(hours=hours_ago),
                story_articles=[SimpleNamespace(article_id=article.id, article=article)],
            )

        older, newest = story(30), story(2)
        monkeypatch.setattr(clustering_assets, "published_stories", lambda _s: [older, newest])
        monkeypatch.setattr(
            clustering_assets, "get_settings", lambda: settings(commentary_max_requests_per_run=1)
        )
        scorer = fake_reranker()
        scored: list[str] = []

        def fake_link(_session, story, *, reranker, **_kwargs):  # type: ignore[no-untyped-def]
            scored.append(story.slug)
            reranker.score("candidate", ["member"])
            return 1, 0

        monkeypatch.setattr(clustering_assets, "link_story_commentary", fake_link)
        context = build_asset_context(
            resources={
                "db": fake_session(),
                "llm": FakeLlm(),
                "vector_store": fake_vector_store(),
                "reranker": scorer,
            }
        )

        result = link_commentary(context)

        assert scored == ["story-2h"], "newest first, then the budget is spent"
        assert result.metadata["stories_deferred"].value == 1
        assert result.metadata["reranker_requests"].value == 1


class TestRetentionPurge:
    def test_stale_reranker_scores_go_with_the_full_text(
        self,
        fake_session,  # type: ignore[no-untyped-def]
    ) -> None:
        """Both caches are derived data nothing reads once their articles have
        left every window; before this they grew without bound (117 MB in eight
        days, measured 2026-09-15)."""
        session = fake_session(0)
        context = build_asset_context(resources={"db": session})

        result = retention_purge(context)

        deletes = [str(s) for s in session.executed if str(s).startswith("DELETE")]
        assert any("FROM pair_score" in d and "created_at <" in d for d in deletes)
        assert any("FROM directed_score" in d and "created_at <" in d for d in deletes)
        assert result.metadata["pair_scores_purged"].value == 0


class TestMethodologyFigures:
    def test_both_figures_read_one_store(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_vector_store,  # type: ignore[no-untyped-def]
    ) -> None:
        store = fake_vector_store()
        seen: list[object] = []

        def record(count: int):  # type: ignore[no-untyped-def]
            def export(_window_start: object, given: object) -> int:
                seen.append(given)
                return count

            return export

        monkeypatch.setattr(methodology, "export_embedding_map", record(7))
        monkeypatch.setattr(methodology, "export_pair_relationships", record(5))

        result = methodology_figures(build_asset_context(resources={"vector_store": store}))

        assert result.value == 12
        assert seen == [store, store]

    def test_an_empty_figure_does_not_replace_the_last_usable_one(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_vector_store,  # type: ignore[no-untyped-def]
    ) -> None:
        """Both live methodology SVGs once went blank on a thin window while
        every service stayed healthy, which is why zero rows is a failure."""
        monkeypatch.setattr(methodology, "export_embedding_map", lambda *_args: 7)
        monkeypatch.setattr(methodology, "export_pair_relationships", lambda *_args: 0)

        context = build_asset_context(resources={"vector_store": fake_vector_store()})
        with pytest.raises(Failure, match="relationship pairs=0"):
            methodology_figures(context)


class TestMethodologyReport:
    def test_the_counted_set_is_stored_with_the_moment_it_was_taken(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_session,  # type: ignore[no-untyped-def]
    ) -> None:
        figures = MethodologyFigures(
            window_days=30,
            guardrails=GuardrailStats(window_days=30, syntheses_checked=51_811),
            triage=TriageStats(window_days=30),
            cost=CostStats(window_days=30),
        )
        taken: list[object] = []
        stored: list[tuple[object, object]] = []

        def compute(_session: object, *, daily_cap_usd: float, now: object) -> MethodologyFigures:
            taken.append(now)
            return figures

        def store(_session: object, given: MethodologyFigures, *, generated_at: object) -> None:
            stored.append((given, generated_at))

        monkeypatch.setattr(methodology, "compute_figures", compute)
        monkeypatch.setattr(methodology, "store_figures", store)

        result = methodology_report(build_asset_context(resources={"db": fake_session()}))

        assert result.value == 51_811
        # One timestamp for both: the date the page prints must be the moment
        # the counts were taken, not when the row happened to be written.
        assert stored == [(figures, taken[0])]


class TestClusterStoriesReadsTheKind:
    """Placement reads the kind (docs/decisions/0023), so its absence is loud."""

    def _context(self, session, fake_vector_store, fake_reranker):  # type: ignore[no-untyped-def]
        return build_asset_context(
            resources={
                "db": session,
                "llm": FakeLlm(),
                "vector_store": fake_vector_store(),
                "reranker": fake_reranker(),
            }
        )

    def test_the_classifier_switched_off_fails_the_asset(
        self,
        monkeypatch,  # type: ignore[no-untyped-def]
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
        fake_reranker,  # type: ignore[no-untyped-def]
        settings,  # type: ignore[no-untyped-def]
    ) -> None:
        """Without kinds nothing may be placed, and placing everything as a
        report would be the silent fallback this forbids."""
        monkeypatch.setattr(
            clustering_assets, "get_settings", lambda: settings(classify_kind=False)
        )
        session = fake_session()
        with pytest.raises(Failure, match="classify_kind is off"):
            clustering_assets.cluster_stories(
                self._context(session, fake_vector_store, fake_reranker)
            )
        assert session.statements == []

    def test_a_window_without_a_single_kind_fails_the_asset(
        self,
        fake_session,  # type: ignore[no-untyped-def]
        fake_vector_store,  # type: ignore[no-untyped-def]
        fake_reranker,  # type: ignore[no-untyped-def]
    ) -> None:
        """Every unassigned article unread means the classifier is not
        running; a green run that placed nothing would read as a quiet day."""
        articles = [_article("Eins"), _article("Zwei")]
        for article in articles:
            article.is_syndication_primary = True
            article.kind = None
        session = fake_session(scalars=articles)
        with pytest.raises(Failure, match="has a kind"):
            clustering_assets.cluster_stories(
                self._context(session, fake_vector_store, fake_reranker)
            )
