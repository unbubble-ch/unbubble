"""Replay a span of real articles through track-then-discover, in memory.

The question this settles (docs/decisions/0011): with assignment before
clustering, how many stories does a week of Swiss news produce, does any
article land in two of them, and how many stories does one real event become?
Production is the baseline -- its story table is the rebuild-then-reconcile
result over the same articles -- so the report puts the two side by side.

    uv run python -m unbubble_pipeline.experiments.replay_tracking --days 10

Runs against the *local* database, which `make sync-prod-db --with-vectors`
fills with production's articles, pair-score cache and vectors. Nothing here
writes a story; the only rows it writes are reranker scores into `pair_score`,
which is a cache and which the run needs anyway to be affordable a second
time. Cache misses go to the reranker `UNBUBBLE_RERANKER_API_BASE` names.

The replay starts *warm*: the production stories that existed when the span
begins are loaded as they were, with their anchors, because that is the state
the deployed pipeline inherits too. Only articles published inside the span
are assigned by the new rules.

The simulation uses the pipeline's own pure functions -- `tracking.assign`,
`grouping.group`, `gate.decide`, `rerank_edges.score_pairs` -- and differs
from the asset in three known ways: articles arrive by `published_at` rather
than by fetch time, a story minted during the replay anchors on its founding
cluster rather than on its first release, and single-article stories are not
minted. Those are stated so the numbers are read for what they are: a
calibration of the attachment threshold and the open period, not a rehearsal
of a deployment.
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus
from unbubble_core.models import (
    Article,
    Outlet,
    PairScore,
    Story,
    StoryArticle,
    StoryRelease,
    StoryReleaseSource,
    Synthesis,
)
from unbubble_core.ratings import bucket_of, title_head
from unbubble_core.rerank import Reranker, RerankerUnavailableError
from unbubble_core.sources import tracked_newsrooms
from unbubble_core.vectors import VectorStore
from unbubble_pipeline.clustering import rerank_edges
from unbubble_pipeline.clustering.embedding import embeddable_text, fetch_vectors
from unbubble_pipeline.clustering.gate import decide
from unbubble_pipeline.clustering.grouping import Edge, group
from unbubble_pipeline.clustering.rerank_edges import Pair, ordered, score_pairs
from unbubble_pipeline.clustering.tracking import (
    TRACKABLE,
    OpenStory,
    anchor_ids,
    assign,
    cluster_attaches,
    founding_ids,
    is_open,
    pairs_to_score,
    propose,
    within_lead,
)


class MemoryCache:
    """The whole pair cache in one dict, serving `score_pairs` for the replay.

    `load_cached` asks Postgres for each 2000-pair chunk with two IN lists, and a
    step of this replay looks up sixty thousand pairs: measured, that query
    path made a step take 250 seconds of which the reranker was a few. The
    replay has no other user of the table, so it reads the model's rows once
    and answers from memory, writing new scores through to the table so the
    next run (and the asset) find them.
    """

    def __init__(self, session: Session, model: str) -> None:
        self.model = model
        self.scores: dict[Pair, float] = {}
        for a, b, score in session.execute(
            select(PairScore.article_a_id, PairScore.article_b_id, PairScore.score).where(
                PairScore.model == model
            )
        ):
            self.scores[(a, b)] = score
        self.writes = 0

    def load(self, _session: Session, pairs: set[Pair], model: str) -> dict[Pair, float]:
        if model != self.model:
            return {}
        return {pair: self.scores[pair] for pair in pairs if pair in self.scores}

    def store(self, session: Session, scores: dict[Pair, float], model: str) -> None:
        if model == self.model:
            self.scores.update(scores)
            self.writes += len(scores)
        _store_rows(session, scores, model)

    def install(self) -> None:
        """Point the two names `score_pairs` reads at this cache."""
        rerank_edges.load_cached = self.load  # type: ignore[assignment]
        rerank_edges.store = self.store


_store_rows = rerank_edges.store


@dataclass
class SimStory:
    id: uuid.UUID
    created: datetime
    members: list[uuid.UUID]
    anchors: tuple[uuid.UUID, ...]
    oldest: datetime
    newest: datetime
    #: The founding cluster, which a same-run fragment is measured against.
    founders: tuple[uuid.UUID, ...] = ()
    #: Earliest publication among the anchors, for `story_attach_lead_hours`.
    founded_at: datetime | None = None

    def as_open(self) -> OpenStory:
        return OpenStory(
            story_id=self.id,
            anchors=self.anchors,
            members=frozenset(self.members),
            founded_at=self.founded_at,
        )


@dataclass
class Replay:
    settings: Settings
    threshold: float
    open_days: int
    max_age_days: int
    anchor_size: int
    articles: dict[uuid.UUID, Article]
    vectors: dict[uuid.UUID, np.ndarray]
    stories: dict[uuid.UUID, SimStory] = field(default_factory=dict)
    assigned: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    calls: Counter[str] = field(default_factory=Counter)

    # -- retrieval, in numpy: the corpus is small enough and Qdrant's time
    # filter cannot be told "as of this hour".
    def _neighbours(
        self, queries: list[uuid.UUID], reference: list[uuid.UUID], *, k: int, floor: float
    ) -> dict[uuid.UUID, list[tuple[uuid.UUID, float]]]:
        queries = [q for q in queries if q in self.vectors]
        reference = [r for r in reference if r in self.vectors]
        if not queries or not reference:
            return {}
        q = np.stack([self.vectors[i] for i in queries])
        r = np.stack([self.vectors[i] for i in reference])
        sims = q @ r.T
        out: dict[uuid.UUID, list[tuple[uuid.UUID, float]]] = {}
        for row, query in enumerate(queries):
            order = np.argsort(-sims[row])[: k + 1]
            hits = [
                (reference[j], float(sims[row, j]))
                for j in order
                if reference[j] != query and sims[row, j] >= floor
            ][:k]
            if hits:
                out[query] = hits
        return out

    def step(
        self,
        session: Session,
        reranker: Reranker,
        *,
        now: datetime,
        pool: list[uuid.UUID],
        gate_context: dict[str, object],
    ) -> None:
        s = self.settings
        # 1. tracking against the open stories
        opened = [
            st.as_open()
            for st in sorted(self.stories.values(), key=lambda st: st.created)
            if is_open(
                (st.oldest, st.newest),
                now=now,
                open_days=self.open_days,
                max_age_days=self.max_age_days,
            )
        ]
        by_story = {o.story_id: o for o in opened}
        candidates = [a for a in pool if a not in self.assigned]
        if opened and candidates:
            members = sorted({m for o in opened for m in o.members}, key=str)
            hits = self._neighbours(
                candidates, members, k=s.cluster_neighbours, floor=s.cluster_blob_threshold
            )
            proposed = within_lead(
                propose({a: [m for m, _ in h] for a, h in hits.items()}, opened),
                {a: self.articles[a].published_at for a in hits},
                by_story,
                lead=timedelta(hours=s.story_attach_lead_hours),
            )
            if proposed:
                pairs = pairs_to_score(proposed, by_story)
                texts = {i: embeddable_text(self.articles[i]) for i in self._ids_of(pairs)}
                scores = score_pairs(
                    session,
                    pairs,
                    texts,
                    reranker,
                    batch=s.rerank_batch,
                    confirm_above=self.threshold,
                )
                self.calls["tracking_pairs"] += len(pairs)
                chosen = assign(proposed, by_story, scores, threshold=self.threshold)
                for article_id, story_id in chosen.items():
                    story = self.stories[story_id]
                    story.members.append(article_id)
                    published = self.articles[article_id].published_at
                    if published and published > story.newest:
                        story.newest = published
                    self.assigned[article_id] = story_id

        # 2. discovery over what no story took. Neighbours are looked up in
        # the *whole* window and then restricted to the unassigned, exactly as
        # the asset does with Qdrant: retrieving among the unassigned only
        # would pick different, further neighbours and miss the cache the
        # production run left behind, which made a step cost 60k fresh scores.
        rest = [a for a in pool if a not in self.assigned]
        if len(rest) < 2:
            return
        unassigned = set(rest)
        hits = self._neighbours(
            rest,
            pool,
            k=s.cluster_neighbours,
            floor=min(s.cluster_similarity_threshold, s.cluster_blob_threshold),
        )
        pairs = {ordered(a, m) for a, h in hits.items() for m, _ in h if m in unassigned}
        texts = {i: embeddable_text(self.articles[i]) for i in self._ids_of(pairs)}
        scores = score_pairs(
            session, pairs, texts, reranker, batch=s.rerank_batch, confirm_above=s.rerank_threshold
        )
        self.calls["discovery_pairs"] += len(pairs)
        edges = [Edge(a, b, sc) for (a, b), sc in scores.items() if sc >= s.rerank_threshold]
        grouping = group(
            rest,
            edges,
            scores,
            distance_cut=s.cluster_distance_cut,
            max_cluster_size=s.cluster_max_size,
        )
        minted: list[SimStory] = []
        for members in sorted(grouping.clusters, key=len, reverse=True):
            articles = [self.articles[m] for m in members]
            verdict = decide(articles, settings=s, **gate_context)  # type: ignore[arg-type]
            if not verdict.promote:
                continue
            joined = next(
                (
                    st
                    for st in minted
                    if cluster_attaches(members, st.founders, scores, threshold=self.threshold)
                ),
                None,
            )
            if joined is not None:
                joined.members.extend(members)
                for m in members:
                    self.assigned[m] = joined.id
                self.calls["fragments_joined"] += 1
                continue
            dated = sorted(
                articles, key=lambda a: (a.published_at is None, a.published_at, str(a.id))
            )
            story = SimStory(
                id=uuid.uuid4(),
                created=now,
                members=list(members),
                anchors=tuple(a.id for a in dated[: self.anchor_size]),
                oldest=min(a.published_at for a in articles if a.published_at),
                newest=max(a.published_at for a in articles if a.published_at),
                founders=tuple(members),
                founded_at=dated[0].published_at,
            )
            self.stories[story.id] = story
            minted.append(story)
            for m in members:
                self.assigned[m] = story.id

    @staticmethod
    def _ids_of(pairs: set[Pair]) -> set[uuid.UUID]:
        return {i for pair in pairs for i in pair}


def _production_events(
    session: Session, article_ids: set[uuid.UUID]
) -> tuple[dict[uuid.UUID, uuid.UUID], dict[uuid.UUID, set[uuid.UUID]], dict[uuid.UUID, str]]:
    """Production's stories over the same articles, and its events.

    An *event* is a connected component of published stories linked by a
    shared article: two stories sharing eight bus-crash articles are one
    event that production shows as two pages. Returns article -> component,
    component -> its production story ids, and story id -> headline.
    """
    rows = session.execute(
        select(StoryArticle.story_id, StoryArticle.article_id)
        .join(Story, Story.id == StoryArticle.story_id)
        .where(Story.status == StoryStatus.PUBLISHED, StoryArticle.article_id.in_(article_ids))
    ).all()
    parent: dict[uuid.UUID, uuid.UUID] = {}

    def find(x: uuid.UUID) -> uuid.UUID:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    of_article: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for story_id, article_id in rows:
        of_article[article_id].append(story_id)
    for stories in of_article.values():
        for other in stories[1:]:
            parent[find(stories[0])] = find(other)
    component_of_article = {a: find(stories[0]) for a, stories in of_article.items()}
    stories_of_component: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for story_id, _ in rows:
        stories_of_component[find(story_id)].add(story_id)
    headlines: dict[uuid.UUID, str] = {}
    for story_id, headline in session.execute(
        select(Story.id, Synthesis.headline)
        .join(Synthesis, Synthesis.release_id == Story.published_release_id)
        .where(Synthesis.language == "de", Story.id.in_({s for s, _ in rows}))
    ):
        headlines[story_id] = headline
    return component_of_article, stories_of_component, headlines


def _warm_start(
    session: Session, replay: Replay, store: VectorStore, *, start: datetime, anchor_size: int
) -> int:
    """Load production's stories as they stood when the span begins.

    Every trackable story created before ``start`` becomes a replay story with
    its real anchors (first release, else the founding cluster) and its whole
    membership, so an article in the span can join it. Its members are marked
    assigned, and their texts and vectors are loaded so they can be retrieved
    and scored against.
    """
    stories = (
        session.scalars(
            select(Story)
            .options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet),
                selectinload(Story.releases)
                .selectinload(StoryRelease.sources)
                .selectinload(StoryReleaseSource.article),
            )
            .where(Story.status.in_(TRACKABLE), Story.created_at < start)
        )
        .unique()
        .all()
    )
    extra: dict[uuid.UUID, Article] = {}
    for story in stories:
        members = [link.article for link in story.story_articles]
        dated = [a.published_at for a in members if a.published_at]
        if not dated:
            continue
        anchors = anchor_ids(story, size=anchor_size)
        if not anchors:
            continue
        published = {a.id: a.published_at for a in members}
        for release in story.releases:
            for source in release.sources:
                published.setdefault(source.article_id, source.article.published_at)
        anchor_dates = [d for a in anchors if (d := published.get(a)) is not None]
        sim = SimStory(
            id=story.id,
            created=story.created_at,
            members=[a.id for a in members],
            anchors=anchors,
            oldest=min(dated),
            newest=max(dated),
            founders=tuple(founding_ids(story)),
            founded_at=min(anchor_dates) if anchor_dates else None,
        )
        replay.stories[sim.id] = sim
        for article in members:
            replay.assigned.setdefault(article.id, sim.id)
            extra.setdefault(article.id, article)
        for release in story.releases:
            for source in release.sources:
                extra.setdefault(source.article_id, source.article)
    missing = [i for i in extra if i not in replay.articles]
    for i in missing:
        replay.articles[i] = extra[i]
    for i, v in fetch_vectors(store, [i for i in missing if i not in replay.vectors]).items():
        vec = np.asarray(v, dtype=np.float32)
        replay.vectors[i] = vec / (np.linalg.norm(vec) + 1e-12)
    return len(replay.stories)


def _dump_event(
    needle: str,
    replay: Replay,
    component_of: dict[uuid.UUID, uuid.UUID],
    stories_of_component: dict[uuid.UUID, set[uuid.UUID]],
    headlines: dict[uuid.UUID, str],
) -> None:
    """What the replay made of one production event, story by story, for the hand check."""
    wanted = {
        component
        for component, stories in stories_of_component.items()
        if any(needle.casefold() in headlines.get(s, "").casefold() for s in stories)
    }
    for component in wanted:
        members = [a for a, c in component_of.items() if c == component]
        by_story: dict[uuid.UUID | None, list[uuid.UUID]] = defaultdict(list)
        for a in members:
            by_story[replay.assigned.get(a)].append(a)
        print(
            f"\n## event '{needle}': {len(stories_of_component[component])} production stories, "
            f"{len(members)} articles, {len([k for k in by_story if k])} replay stories"
        )
        for story_id, articles in sorted(by_story.items(), key=lambda kv: -len(kv[1])):
            dated = sorted(
                (replay.articles[a] for a in articles if a in replay.articles),
                key=lambda a: a.published_at or datetime.max.replace(tzinfo=UTC),
            )
            if not dated:
                continue
            span = f"{dated[0].published_at:%d.%m %H:%M} - {dated[-1].published_at:%d.%m %H:%M}"
            label = "unassigned" if story_id is None else str(story_id)[:8]
            print(f"- {label}  {len(articles):3d} articles  {span}")
            for article in dated[:3]:
                print(f"    {article.outlet.slug}: {article.title[:90]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="replay_tracking")
    parser.add_argument("--days", type=int, default=10, help="span replayed, ending now")
    parser.add_argument("--step-hours", type=float, default=1.0)
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--open-days", type=int, default=None)
    parser.add_argument("--max-age-days", type=int, default=None)
    parser.add_argument("--anchor-size", type=int, default=None)
    parser.add_argument(
        "--cold", action="store_true", help="start with no stories instead of production's"
    )
    parser.add_argument(
        "--dump-event",
        action="append",
        default=[],
        help="print the replay stories holding a production event whose headline contains this",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    threshold = args.threshold if args.threshold is not None else settings.story_attach_threshold
    open_days = args.open_days if args.open_days is not None else settings.story_open_days
    max_age = args.max_age_days if args.max_age_days is not None else settings.story_max_age_days
    anchor_size = args.anchor_size if args.anchor_size is not None else settings.story_anchor_size
    now = datetime.now(UTC)
    start = now - timedelta(days=args.days)
    window = timedelta(days=settings.cluster_window_days)

    store = VectorStore(settings)
    reranker = Reranker(settings)
    with session_scope() as session:
        articles = {
            a.id: a
            for a in session.scalars(
                select(Article)
                .options(selectinload(Article.outlet).selectinload(Outlet.ratings))
                .where(
                    Article.published_at >= start - window,
                    Article.published_at <= now,
                    Article.title != "",
                    Article.is_syndication_primary.is_(True),
                )
            )
        }
        raw = fetch_vectors(store, list(articles))
        vectors = {i: np.asarray(v, dtype=np.float32) for i, v in raw.items()}
        for i, v in vectors.items():
            vectors[i] = v / (np.linalg.norm(v) + 1e-12)

        tracked_on_side: dict[str, int] = defaultdict(int)
        for outlet in session.scalars(select(Outlet).options(selectinload(Outlet.ratings))):
            bucket = bucket_of(outlet, settings)
            if bucket in ("left", "right"):
                tracked_on_side[bucket] += 1
        recurring: dict[tuple[uuid.UUID, str], int] = defaultdict(int)
        for outlet_id, title in session.execute(select(Article.outlet_id, Article.title)):
            recurring[(outlet_id, title_head(title))] += 1
        gate_context: dict[str, object] = {
            "tracked_on_side": tracked_on_side,
            "tracked_in_region": tracked_newsrooms(session),
            "recurring_heads": recurring,
        }

        cache = MemoryCache(session, reranker.model)
        cache.install()
        print(f"pair cache in memory: {len(cache.scores)} scores", file=sys.stderr)
        replay = Replay(settings, threshold, open_days, max_age, anchor_size, articles, vectors)
        if not args.cold:
            inherited = _warm_start(session, replay, store, start=start, anchor_size=anchor_size)
            print(f"warm start: {inherited} production stories open or recent", file=sys.stderr)
        ordered_ids = sorted(
            articles,
            key=lambda i: articles[i].published_at or now,
        )
        t = start
        step = timedelta(hours=args.step_hours)
        steps = 0
        while t < now:
            t = min(t + step, now)
            pool = [
                i
                for i in ordered_ids
                if (p := articles[i].published_at) is not None and t - window <= p <= t
            ]
            began = time.monotonic()
            for attempt in range(8):
                try:
                    replay.step(session, reranker, now=t, pool=pool, gate_context=gate_context)
                    break
                except RerankerUnavailableError as exc:
                    # The hosted endpoint answers 502 now and then. Scores
                    # already taken are checkpointed in the cache, so the step
                    # is simply asked again.
                    print(f"  reranker unavailable ({exc}); retry {attempt + 1}", file=sys.stderr)
                    session.rollback()
                    time.sleep(30)
            else:
                raise SystemExit("reranker stayed unavailable")
            steps += 1
            print(
                f"  {t:%Y-%m-%d %H:%M}  {time.monotonic() - began:6.1f}s  pool {len(pool):5d}  "
                f"stories {len(replay.stories):4d}  assigned {len(replay.assigned):5d}  "
                f"reranker calls so far {reranker.total_tokens} tokens",
                file=sys.stderr,
                flush=True,
            )

        # -- report --------------------------------------------------------
        in_span = {i for i in articles if (articles[i].published_at or now) >= start}
        component_of, stories_of_component, headlines = _production_events(session, in_span)

    sizes = sorted((len(s.members) for s in replay.stories.values()), reverse=True)
    print(f"# replay: {args.days} days to {now:%Y-%m-%d %H:%M} UTC, step {args.step_hours}h")
    print(
        f"threshold {threshold}, open {open_days}d, max age {max_age}d, anchors {anchor_size}, "
        f"cluster_max_size {settings.cluster_max_size}"
    )
    print(f"articles (primaries) in span: {len(in_span)}, with vectors: {len(vectors)}")
    median = sizes[len(sizes) // 2] if sizes else 0
    print(f"replay stories: {len(sizes)}; largest {sizes[:8]}; median {median}")
    print(f"articles assigned to exactly one story: {len(replay.assigned)} (none in two)")
    print(f"fragments joined inside one step: {replay.calls['fragments_joined']}")
    print(
        f"reranker pairs looked up: tracking {replay.calls['tracking_pairs']}, "
        f"discovery {replay.calls['discovery_pairs']}; scored fresh {cache.writes}"
    )

    prod_published = len({s for stories in stories_of_component.values() for s in stories})
    print(
        f"\nproduction over the same articles: {prod_published} published stories "
        f"in {len(stories_of_component)} events"
    )

    # For each production event, how many replay stories hold its articles.
    replay_story_of = replay.assigned
    print("\n## production events with the most stories, and what the replay made of them")
    print("| prod stories | replay stories | articles | headline |")
    print("|---|---|---|---|")
    ranked = sorted(stories_of_component.items(), key=lambda kv: -len(kv[1]))[:12]
    for component, prod_stories in ranked:
        members = [a for a, c in component_of.items() if c == component]
        replay_stories = {replay_story_of[a] for a in members if a in replay_story_of}
        headline = next((headlines.get(s) for s in prod_stories if headlines.get(s)), "?")
        print(f"| {len(prod_stories)} | {len(replay_stories)} | {len(members)} | {headline} |")

    for needle in args.dump_event:
        _dump_event(needle, replay, component_of, stories_of_component, headlines)

    # Coherence: replay stories whose members production put in several events.
    mixed = 0
    for story in replay.stories.values():
        components = {component_of[m] for m in story.members if m in component_of}
        if len(components) > 1:
            mixed += 1
    print(f"\nreplay stories mixing articles of several production events: {mixed} of {len(sizes)}")
    fragments_total = sum(
        len({replay_story_of[a] for a in members if a in replay_story_of}) > 1
        for component, prod_stories in stories_of_component.items()
        for members in [[a for a, c in component_of.items() if c == component]]
    )
    print(
        f"production events the replay still splits: {fragments_total} "
        f"of {len(stories_of_component)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
