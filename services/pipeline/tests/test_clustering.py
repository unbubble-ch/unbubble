"""Grouping behaviour, especially the chaining that single-linkage causes."""

import uuid

import numpy as np
import pytest

from unbubble_pipeline.clustering.grouping import Edge, UnionFind, blobs, group, split_blob
from unbubble_pipeline.clustering.similarity import ClusterParams, combined_score


def ids(n: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=i) for i in range(n)]


# -- union-find -------------------------------------------------------------


def test_union_find_merges_transitively() -> None:
    a, b, c = ids(3)
    uf = UnionFind()
    uf.union(a, b)
    uf.union(b, c)
    assert uf.find(a) == uf.find(c)


def test_blobs_keep_singletons_separate() -> None:
    a, b, c = ids(3)
    components, _ = blobs([a, b, c], [Edge(a, b, 0.9)])
    assert sorted(len(x) for x in components) == [1, 2]


def test_membership_score_records_the_strongest_edge() -> None:
    a, b, c = ids(3)
    _, best = blobs([a, b, c], [Edge(a, b, 0.6), Edge(a, c, 0.9)])
    assert best[a] == pytest.approx(0.9)


# -- the reason splitting exists -------------------------------------------


def test_average_linkage_splits_a_chain_that_union_find_merges() -> None:
    """A~B and B~C must not put A and C in one story when A and C are unrelated.

    Measured on real data, single-linkage put 855 of 1077 articles into a
    single "story". This is that failure in miniature.
    """
    members = ids(3)
    # A and B are close, B and C are close, A and C are far apart.
    vectors = np.array([[1.0, 0.0, 0.0], [0.72, 0.70, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    components, _ = blobs(
        members, [Edge(members[0], members[1], 0.72), Edge(members[1], members[2], 0.70)]
    )
    assert len(components[0]) == 3  # union-find chains them

    parts = split_blob(members, vectors, distance_cut=0.20, max_cluster_size=15)
    assert len(parts) > 1, "average linkage should break the chain"


def test_tight_group_survives_splitting() -> None:
    members = ids(3)
    vectors = np.array([[1.0, 0.02, 0.0], [0.99, 0.05, 0.0], [0.98, 0.03, 0.0]], dtype=np.float32)
    parts = split_blob(members, vectors, distance_cut=0.35, max_cluster_size=15)
    assert len(parts) == 1
    assert sorted(parts[0]) == sorted(members)


def test_oversized_clusters_are_split_further_or_dropped() -> None:
    """A cluster of 54 unrelated culture briefs is a catch-all, not a story."""
    from unbubble_pipeline.clustering.grouping import pair_distances

    n = 40
    members = ids(n)
    rng = np.random.default_rng(0)
    # All mutually linked at middling strength, with no real structure.
    scores = {
        (members[i], members[j]): float(rng.uniform(0.55, 0.75))
        for i in range(n)
        for j in range(i + 1, n)
    }
    condensed = pair_distances(members, scores)
    parts = split_blob(members, condensed, distance_cut=0.45, max_cluster_size=5)
    assert all(len(p) <= 5 for p in parts)


def test_group_never_emits_a_singleton() -> None:
    members = ids(3)
    scores = {(members[0], members[1]): 0.99}
    result = group(members, [Edge(members[0], members[1], 0.99)], scores)
    assert all(len(c) > 1 for c in result.clusters)


def test_splitting_uses_reranker_distance_not_cosine() -> None:
    """Splitting on cosine undid the reranker's decisions: it broke one real
    story into two clusters and another into three."""
    a, b, c = ids(3)
    # a~b strongly, and c only weakly attached to b.
    scores = {(a, b): 0.95, (b, c): 0.20}
    result = group(
        [a, b, c],
        [Edge(a, b, 0.95), Edge(b, c, 0.20)],
        scores,
        distance_cut=0.50,
        max_cluster_size=15,
    )
    merged = [set(cluster) for cluster in result.clusters]
    assert {a, b} in merged, "a strong reranker pair must survive splitting"


def test_pairs_that_were_never_candidates_get_maximum_distance() -> None:
    from unbubble_pipeline.clustering.grouping import pair_distances

    a, b, c = ids(3)
    condensed = pair_distances([a, b, c], {(a, b): 0.9})
    # order is (a,b), (a,c), (b,c)
    assert condensed[0] == pytest.approx(0.1)
    assert condensed[1] == pytest.approx(1.0)
    assert condensed[2] == pytest.approx(1.0)


# -- params -----------------------------------------------------------------


def test_params_hash_changes_with_the_threshold() -> None:
    """A backfill must be distinguishable from the run that made the stories.

    Built from settings rather than positionally: a positional literal has to
    be rewritten every time the parameter list grows, which is a standing
    incentive not to grow it, and the list being incomplete is the failure this
    hash has actually had.
    """
    from unbubble_core.config import Settings

    settings = Settings(_env_file=None)
    base = ClusterParams.from_settings(settings)
    other = ClusterParams.from_settings(
        settings.model_copy(update={"cluster_similarity_threshold": 0.60})
    )
    assert base.hash() != other.hash()
    assert base.hash() == ClusterParams.from_settings(settings).hash()


def test_entity_boost_is_additive_and_capped() -> None:
    assert combined_score(0.70, 0.5, entity_boost=0.10) == pytest.approx(0.75)
    assert combined_score(0.99, 1.0, entity_boost=0.50) == 1.0
    # Disabled by default (docs/decisions/0002): measured not to help.
    assert combined_score(0.70, 1.0, entity_boost=0.0) == pytest.approx(0.70)


# -- story naming -----------------------------------------------------------


def test_digest_headlines_do_not_name_a_story() -> None:
    """Slugs are permanent public URLs. SRF publishes roundups that arrive
    first and mention several events; letting one anchor the slug produced
    "kulturnews-in-kurzform-zz-top-drummer-frank-beard"."""
    from unbubble_pipeline.clustering.naming import DIGEST_HEADLINE

    for digest in (
        "Kulturnews in Kurzform – ZZ-Top-Drummer Frank Beard gestorben",
        "News aus dem Tennis - Williams-Schwestern verlieren",
        "DIE NEUESTEN ENTWICKLUNGEN - Trumps zweite Amtszeit",
        "LIVE-TICKER - Iran-Krieg",
        "Roglic bestätigt Vuelta-Start +++ Williams verlieren",
    ):
        assert DIGEST_HEADLINE.search(digest), digest

    for real in (
        "ZZ-Top-Drummer Frank Beard mit 77 Jahren gestorben",
        "Serena und Venus Williams verlieren ihre Comeback-Partie",
        "Twint lanciert Direktlastschrift",
    ):
        assert not DIGEST_HEADLINE.search(real), real


def test_an_oversized_neighbour_does_not_shred_a_coherent_story() -> None:
    """Stage 3 tightens the oversized part only, not the whole blob.

    The bound stage used to lower the cut until the blob's *largest* part fitted
    `max_cluster_size`, so a well-formed story sharing a blob with a sprawling
    one was re-cut far below the threshold it had legitimately passed -- and the
    fragments, being size one, were then dropped by `group` without a trace.
    Measured on a real window this cost 144 articles.
    """
    from unbubble_pipeline.clustering.grouping import pair_distances

    everything = ids(34)
    story, sprawl = everything[:4], everything[4:]
    members = list(everything)

    scores: dict[tuple[uuid.UUID, uuid.UUID], float] = {}
    for i in range(len(story)):
        for j in range(i + 1, len(story)):
            scores[(story[i], story[j])] = 0.70
    rng = np.random.default_rng(0)
    for i in range(len(sprawl)):
        for j in range(i + 1, len(sprawl)):
            scores[(sprawl[i], sprawl[j])] = float(rng.uniform(0.55, 0.75))
    # One weak thread is enough for union-find to put them in one blob.
    scores[(story[0], sprawl[0])] = 0.30

    parts = split_blob(
        members,
        pair_distances(members, scores),
        distance_cut=0.45,
        max_cluster_size=5,
    )
    assert all(len(part) <= 5 for part in parts), "the bound is still enforced"
    assert sorted(story) in [sorted(part) for part in parts], (
        "the coherent story must survive its neighbour being oversized"
    )


class TestClusterParamsCompleteness:
    """The hash exists to tell two runs apart, which needs a complete list.

    It was incomplete for a long time in the one place it mattered most: the
    reranker's threshold. Cosine cannot decide whether two candidates are the
    same event -- it scores genuine pairs 0.845 and junk pairs 0.843 -- so every
    same-event decision rests on the reranker, and a run at 0.35 and a run at
    0.15 produced 13 stories and 54 stories under the same hash.
    """

    @staticmethod
    def _params(**overrides: object):
        from unbubble_core.config import Settings
        from unbubble_pipeline.clustering.similarity import ClusterParams

        return ClusterParams.from_settings(Settings(_env_file=None).model_copy(update=overrides))

    def test_every_setting_that_moves_articles_changes_the_hash(self) -> None:
        baseline = self._params().hash()
        # Each of these decides which articles end up in which cluster, or
        # which clusters become stories.
        decisive = {
            "cluster_window_days": 14,
            "cluster_similarity_threshold": 0.6,
            "syndication_similarity_threshold": 0.9,
            "cluster_entity_boost": 0.5,
            "cluster_neighbours": 10,
            "cluster_blob_threshold": 0.55,
            "cluster_distance_cut": 0.5,
            "cluster_max_size": 40,
            "rerank_threshold": 0.35,
            "model_reranker": "some-other-reranker",
            "model_embedding": "some-other-embedder",
            "story_gate_min_newsrooms": 4,
            "story_gate_one_sided_min_newsrooms": 3,
        }
        unchanged = [
            name
            for name, value in decisive.items()
            if self._params(**{name: value}).hash() == baseline
        ]
        assert not unchanged, (
            "these change which articles cluster together but leave the hash "
            f"identical, so a backfill would be indistinguishable: {unchanged}"
        )

    def test_settings_that_only_change_speed_leave_the_hash_alone(self) -> None:
        """A batch size or a rate limit changes how long a run takes, not what
        it produces, and folding them in would make every unrelated tuning look
        like a different clustering."""
        baseline = self._params().hash()
        for name, value in {
            "rerank_batch": 8,
            "reranker_min_interval_seconds": 5.0,
            "reranker_rate_limit_retries": 9,
            "fetch_batch_size": 3,
        }.items():
            assert self._params(**{name: value}).hash() == baseline, name


def test_a_cosine_a_hair_above_one_is_a_zero_distance_not_a_crash() -> None:
    """Two near-identical essays scored 1.0000001 on 2026-09-16 and scipy's
    linkage refused the negative distance, taking the whole grouping down."""
    from unbubble_pipeline.clustering.grouping import pair_distances

    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    members = [a, b, c]
    scores = {tuple(sorted((a, b), key=str)): 1.0000001, tuple(sorted((b, c), key=str)): 0.4}
    condensed = pair_distances(members, scores)  # type: ignore[arg-type]
    assert (condensed >= 0).all()
    assert split_blob(members, condensed, distance_cut=0.5, max_cluster_size=15)
