"""Turning a sparse similarity graph into clusters.

Union-find alone is single-linkage clustering, and single-linkage chains: A~B
and B~C puts A and C together even when they are unrelated. Measured on a real
day of Swiss news this was not a marginal effect. No threshold worked at all:

    threshold   clusters   largest   ground-truth events kept
      0.52         27        855              9 / 9
      0.65         91        270              7 / 9
      0.80         63         51              0 / 9

At every setting either one blob swallowed most of the corpus or the events
fell apart. So clustering runs in three stages (docs/ARCHITECTURE.md 4.4 permits either
"agglomerative or simple threshold grouping"; the measurement chose):

1. **Blobs.** Union-find over the sparse kNN graph at a deliberately generous
   threshold. Over-merges on purpose -- this stage only has to avoid losing
   articles that belong together.
2. **Split.** Average-linkage agglomerative clustering inside each blob.
   Average linkage does not chain, and blobs are small enough that an O(n^2)
   distance matrix is cheap.
3. **Bound.** Anything still larger than ``max_cluster_size`` is re-split at
   progressively tighter cuts. Real stories in a 7-day window across eleven
   outlets run to a handful of articles; a cluster of 54 is a catch-all of
   unrelated culture briefs, not a story.

Throughout, the bias is towards splitting rather than merging. A story split
in two is two smaller stories. A story that merges two unrelated events is
incoherent, and publishing it is a credibility failure this product cannot
afford.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    import numpy as np

log = structlog.get_logger(__name__)


@dataclass
class UnionFind:
    parent: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    rank: dict[uuid.UUID, int] = field(default_factory=dict)

    def add(self, item: uuid.UUID) -> None:
        self.parent.setdefault(item, item)
        self.rank.setdefault(item, 0)

    def find(self, item: uuid.UUID) -> uuid.UUID:
        self.add(item)
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != root:  # path compression
            self.parent[item], item = root, self.parent[item]
        return root

    def union(self, a: uuid.UUID, b: uuid.UUID) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


@dataclass(frozen=True, slots=True)
class Edge:
    a: uuid.UUID
    b: uuid.UUID
    score: float


@dataclass(slots=True)
class Grouping:
    #: article id -> the other members it was grouped with
    clusters: list[list[uuid.UUID]]
    #: best score that put each article into its cluster, for cluster_member
    membership_score: dict[uuid.UUID, float]

    @property
    def sizes(self) -> dict[str, int]:
        """Cluster-size histogram, keyed by size, for the asset metadata."""
        counts: dict[str, int] = defaultdict(int)
        for cluster in self.clusters:
            counts[str(len(cluster))] += 1
        return dict(sorted(counts.items(), key=lambda kv: int(kv[0])))


def blobs(
    article_ids: list[uuid.UUID], edges: list[Edge]
) -> tuple[list[list[uuid.UUID]], dict[uuid.UUID, float]]:
    """Stage 1: connected components over the sparse graph. Over-merges."""
    uf = UnionFind()
    for article_id in article_ids:
        uf.add(article_id)

    best: dict[uuid.UUID, float] = {}
    # Strongest edges first, so membership_score records the reason an article
    # is in its cluster rather than an arbitrary weak link.
    for edge in sorted(edges, key=lambda e: -e.score):
        uf.union(edge.a, edge.b)
        best[edge.a] = max(best.get(edge.a, 0.0), edge.score)
        best[edge.b] = max(best.get(edge.b, 0.0), edge.score)

    grouped: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for article_id in article_ids:
        grouped[uf.find(article_id)].append(article_id)
    return list(grouped.values()), best


def pair_distances(
    members: list[uuid.UUID], scores: dict[tuple[uuid.UUID, uuid.UUID], float]
) -> "np.ndarray":
    """Condensed distance matrix built from cross-encoder scores.

    Splitting used to run on cosine distance, which quietly undid the
    reranker's work: measured, it broke one Kushner story into two clusters, a
    fatal-carriage-accident story into three, and a Hormuz story into two. The
    stage exists to break chains, so it has to judge with the same signal that
    formed the links.

    Pairs that were never candidates get the maximum distance. That is correct
    rather than merely convenient: retrieval already decided they were not
    among each other's nearest thirty.
    """
    import numpy as np

    index = {member: i for i, member in enumerate(members)}
    size = len(members)
    matrix = np.ones((size, size), dtype=np.float32)
    np.fill_diagonal(matrix, 0.0)
    for (a, b), score in scores.items():
        i, j = index.get(a), index.get(b)
        if i is None or j is None:
            continue
        # A cosine between unit vectors lands a rounding error above 1.0 for a
        # near-duplicate pair, and scipy's linkage refuses a negative distance
        # outright. Seen on the debate pool (2026-09-16): two essays at 1.0000001
        # took the whole grouping down. Zero is the honest distance for them.
        distance = max(0.0, 1.0 - float(score))
        matrix[i, j] = matrix[j, i] = distance

    from scipy.spatial.distance import squareform

    condensed: np.ndarray = squareform(matrix, checks=False)
    return condensed


def split_blob(
    members: list[uuid.UUID],
    condensed: "np.ndarray",
    *,
    distance_cut: float,
    max_cluster_size: int,
    min_cut: float = 0.05,
) -> list[list[uuid.UUID]]:
    """Stages 2 and 3: average-linkage split, then tighten what is still too big.

    Stage 3 tightens *only the oversized part*, not the whole blob, and that
    distinction is worth more than it sounds. It used to lower the cut until the
    blob's **largest** part fitted, so one sprawling part dragged the cut down
    for every well-formed story beside it: a coherent eight-article story
    sharing a blob with 200 articles of rolling war coverage was re-cut at 0.10
    and shredded, and every resulting fragment of size one was then silently
    dropped by `group`.

    Measured over a real window: 16 blobs exceed `max_cluster_size` and hold 912
    of 3969 articles, and confining the tightening recovers 144 articles into
    clusters (1989 -> 2133) while producing *fewer*, larger clusters. It cannot
    merge anything the looser cut did not already merge, so it trades no
    precision for that recall -- it only stops punishing a story for its
    neighbours.

    One linkage tree throughout, refined rather than rebuilt: `fcluster` at a
    tighter `t` is a strict refinement of the same tree, so restricting the
    tighter labels to one part yields exactly that part's sub-partition.
    """
    if len(members) < 2:
        return [members]

    from scipy.cluster.hierarchy import fcluster, linkage

    tree = linkage(condensed, method="average")
    position = {member: i for i, member in enumerate(members)}

    def partition(part: list[uuid.UUID], cut: float) -> list[list[uuid.UUID]]:
        labels = fcluster(tree, t=cut, criterion="distance")
        groups: dict[int, list[uuid.UUID]] = defaultdict(list)
        for member in part:
            groups[int(labels[position[member]])].append(member)
        return list(groups.values())

    done: list[list[uuid.UUID]] = []
    queue: list[tuple[list[uuid.UUID], float]] = [
        (part, distance_cut) for part in partition(members, distance_cut)
    ]
    while queue:
        part, cut = queue.pop()
        if len(part) <= max_cluster_size:
            done.append(part)
            continue
        if cut <= min_cut:
            # Refused rather than published: a part this size at the tightest
            # cut is a catch-all of generic low-signal articles, not a story.
            log.warning(
                "clustering.unsplittable",
                size=len(part),
                hint="dropped; generic low-signal articles with no real topic",
            )
            continue
        tighter = round(cut - 0.05, 2)
        queue.extend((piece, tighter) for piece in partition(part, tighter))
    return done


def group(
    article_ids: list[uuid.UUID],
    edges: list[Edge],
    scores: dict[tuple[uuid.UUID, uuid.UUID], float],
    *,
    distance_cut: float = 0.75,
    max_cluster_size: int = 15,
) -> Grouping:
    """Full three-stage grouping. See the module docstring for why."""
    components, best = blobs(article_ids, edges)
    clusters: list[list[uuid.UUID]] = []
    for members in components:
        if len(members) < 2:
            continue
        condensed = pair_distances(members, scores)
        for part in split_blob(
            members,
            condensed,
            distance_cut=distance_cut,
            max_cluster_size=max_cluster_size,
        ):
            if len(part) > 1:
                clusters.append(part)

    return Grouping(clusters=clusters, membership_score=best)


def syndication_groups(edges: list[Edge], threshold: float) -> dict[uuid.UUID, uuid.UUID]:
    """Near-duplicates collapsed to one representative per group.

    Tamedia syndicates one text across many mastheads. Counting it once is what
    makes "7 Artikel, 3 Redaktionen" honest.
    """
    uf = UnionFind()
    for edge in edges:
        if edge.score >= threshold:
            uf.union(edge.a, edge.b)
    return {member: uf.find(member) for member in uf.parent}
