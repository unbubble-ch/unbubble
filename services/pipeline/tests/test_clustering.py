"""Grouping behaviour, especially the chaining that single-linkage causes."""

import uuid

import numpy as np
import pytest

from perspekt_pipeline.clustering.grouping import Edge, UnionFind, blobs, group, split_blob
from perspekt_pipeline.clustering.similarity import ClusterParams, combined_score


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
    n = 40
    members = ids(n)
    rng = np.random.default_rng(0)
    # All mutually similar enough to survive one cut, but with no real structure.
    vectors = (np.ones((n, 8)) + rng.normal(0, 0.05, (n, 8))).astype(np.float32)
    parts = split_blob(members, vectors, distance_cut=0.35, max_cluster_size=5)
    assert all(len(p) <= 5 for p in parts)


def test_group_never_emits_a_singleton() -> None:
    members = ids(3)
    vectors = {m: [1.0, 0.0] for m in members}
    vectors[members[2]] = [0.0, 1.0]
    result = group(members, [Edge(members[0], members[1], 0.99)], vectors)
    assert all(len(c) > 1 for c in result.clusters)


def test_articles_without_vectors_are_skipped_not_crashed() -> None:
    a, b = ids(2)
    result = group([a, b], [Edge(a, b, 0.9)], {a: [1.0, 0.0]})
    assert result.clusters == []


# -- params -----------------------------------------------------------------


def test_params_hash_changes_with_the_threshold() -> None:
    """A backfill must be distinguishable from the run that made the stories."""
    base = ClusterParams(7, 0.52, 0.95, 0.0, 3, "m", 30)
    other = ClusterParams(7, 0.60, 0.95, 0.0, 3, "m", 30)
    assert base.hash() != other.hash()
    assert base.hash() == ClusterParams(7, 0.52, 0.95, 0.0, 3, "m", 30).hash()


def test_entity_boost_is_additive_and_capped() -> None:
    assert combined_score(0.70, 0.5, entity_boost=0.10) == pytest.approx(0.75)
    assert combined_score(0.99, 1.0, entity_boost=0.50) == 1.0
    # Disabled by default (docs/decisions/0002): measured not to help.
    assert combined_score(0.70, 1.0, entity_boost=0.0) == pytest.approx(0.70)
