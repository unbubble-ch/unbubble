"""The rule that turns Jev's pairwise answers into occurrences is ours, so it is tested here."""

from unbubble_pipeline.jev_decisions import average_linkage


def test_two_occurrences_and_a_stray_separate() -> None:
    # 0-1-2 one occurrence, 3-4 another, 5 alone.
    same = {(0, 1), (0, 2), (1, 2), (3, 4)}
    sim = {(i, j): (0.95 if (i, j) in same else 0.02) for i in range(6) for j in range(i + 1, 6)}
    groups = sorted(sorted(g) for g in average_linkage(6, sim, cut=0.85))
    assert groups == [[0, 1, 2], [3, 4], [5]]


def test_one_strong_cross_pair_does_not_chain_two_groups() -> None:
    # Single linkage would join 0-1-2 to 3-4-5 through the one 0.9 pair; the
    # mean over the nine cross pairs is 0.1, a distance beyond the cut.
    inside = {(0, 1), (0, 2), (1, 2), (3, 4), (3, 5), (4, 5)}
    sim = {(i, j): (0.95 if (i, j) in inside else 0.0) for i in range(6) for j in range(i + 1, 6)}
    sim[(2, 3)] = 0.9
    groups = sorted(sorted(g) for g in average_linkage(6, sim, cut=0.85))
    assert groups == [[0, 1, 2], [3, 4, 5]]
