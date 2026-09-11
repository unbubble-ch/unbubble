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
from unbubble_pipeline.assets import methodology
from unbubble_pipeline.assets.clustering import embed, link_commentary
from unbubble_pipeline.assets.methodology import methodology_figures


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
        with pytest.raises(RerankerUnavailableError):
            link_commentary(
                build_asset_context(
                    resources={
                        "db": session,
                        "vector_store": fake_vector_store(),
                        "reranker": fake_reranker(healthy=False),
                    }
                )
            )
        assert session.statements == [], "it must fail before touching the database"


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

        with pytest.raises(Failure, match="relationship pairs=0"):
            methodology_figures(
                build_asset_context(resources={"vector_store": fake_vector_store()})
            )
