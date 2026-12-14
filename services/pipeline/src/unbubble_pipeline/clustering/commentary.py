"""Linking commentary to the story it comments on.

Event clustering answers "did these two report the same thing?". That question
has no room for a piece whose subject is the story but whose content is an
argument about it, and the cost of that gap fell almost entirely on one outlet:
over the first real corpus the Weltwoche (+59 on the fög scale) appeared in 46
stories and the WOZ (-79) in one. Both are weeklies, both ingest cleanly, so
neither cadence nor ingestion explains it -- the WOZ simply publishes commentary,
essays and columns where the dailies publish event reports.

The result was a political spectrum whose left edge was invisible: the "Links"
column filled with Blick (-14) and Le Temps (-10) while the measured pole never
appeared. Since showing that range is the product's central claim
(docs/product.md 1.1), the gap mattered more than the mechanism was worth defending.

**A commentary is never coverage.** Links live in their own table, count towards
no gate and no newsroom total, and render under their own heading. The reader is
told what they are looking at, and "8 Artikel, 5 Redaktionen" keeps meaning
exactly what it meant before.

**What may be linked is a perspective** (docs/decisions/0023): commentary,
analysis, essay, explainer, an interview about a subject. The opinion bit
decided this once, and it left most of Republik's and the WOZ's analyses
linked nowhere. **And a report check B placed on the story's occurrence as
commentary** (decision 0027, the owner's, 2026-10-02): a portrait, a legacy
piece or a pension explainer filed by a news desk on the day. It reports no
occurrence of its own, so it is neither a member nor a founder, and 0022's
table puts it here. Each perspective sits beside at most
`commentary_stories_per_article` stories, and never beside two stories of one
occurrence.
"""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, StoryKind, StoryStatus
from unbubble_core.llm.client import LlmClient
from unbubble_core.models import (
    Article,
    AttachmentCheck,
    Story,
    StoryArticle,
    StoryCommentary,
)
from unbubble_core.occurrence import NEWS_CYCLE_HOURS
from unbubble_core.rerank import Reranker
from unbubble_core.sources import is_confirmed_commentary
from unbubble_core.vectors import VectorStore
from unbubble_pipeline.clustering.confirm import COMMENTARY_PURPOSE, MEMBER, check_attachments
from unbubble_pipeline.clustering.embedding import embeddable_text
from unbubble_pipeline.clustering.rerank_edges import ordered, score_directed, score_pairs
from unbubble_pipeline.clustering.tracking import cluster_attaches, founding_ids

log = structlog.get_logger(__name__)

#: The one relation of check B under which a perspective is linked.
COMMENTARY = "commentary"


class CommentaryCheckFailedError(Exception):
    """The model could not judge a story's candidates; its links are left as they are."""


#: Two stories whose founding coverage began further apart than this are two
#: occurrences by the membership rule of decision 0022, the same bound the
#: membership checks read in their prompts.
OCCURRENCE_HOURS = NEWS_CYCLE_HOURS
#: Founders per story read for "one occurrence?". Three bounds a pair of
#: stories at nine scored pairs; they are the founding cluster, which is what
#: defines the occurrence.
OCCURRENCE_ANCHORS = 3


def candidate_window(story: Story, window_days: int) -> tuple[datetime, datetime] | None:
    """The publication dates a candidate for this story may carry, or None
    when the story has no dated members and so draws no candidates at all.

    `window_days` on either side of the members' own dates: a piece published
    well after the event is a different conversation, and one published well
    before cannot be about it.
    """
    dates = [
        member.article.published_at
        for member in story.story_articles
        if member.article.published_at
    ]
    if not dates:
        return None
    return min(dates) - timedelta(days=window_days), max(dates) + timedelta(days=window_days)


def accepts_new_candidates(story: Story, window_days: int, now: datetime) -> bool:
    """Whether an article ingested now could still become a candidate.

    Once the window has closed behind the newest member, the pool is frozen:
    every run would retrieve the same candidates and ask the model the same
    questions. Measured on 2026-09-15, 101 of 455 published stories were past
    that point in a corpus only eight days old -- in a corpus a month old it is
    most of them -- and the linker re-scored every one of them on every run,
    21 to 26 minutes per run. A frozen story keeps the links it has.
    """
    window = candidate_window(story, window_days)
    return window is not None and window[1] >= now


def candidates(
    session: Session,
    story: Story,
    store: VectorStore,
    *,
    window_days: int,
    per_member: int,
    topic_min: float,
) -> tuple[int, list[tuple[Article, float]]]:
    """Articles near the story *in subject*, with their similarity, not in it.

    Retrieved through the vector store, one query per member, rather than by
    scanning the date window. The first version did the latter -- every article
    within a few days, capped at 400 and ordered by recency -- and the cap is
    what made it wrong: a nine-day window holds well over 400 articles across
    eleven outlets, so `ORDER BY published_at DESC LIMIT 400` silently dropped
    candidates before anything scored them. The WOZ commentary this feature was
    built for was one of the dropped ones, at a similarity that would have
    ranked it fourth.

    Asking Qdrant for nearest neighbours is both correct and cheaper: it is what
    retrieval is for, it returns the similarity rather than making us recompute
    it over hundreds of vectors, and a cap on *neighbours per member* drops only
    things that were far away anyway.

    The time filter stays, loosely. A piece published well after the event is a
    different conversation, and one published well before cannot be about it.
    """
    members = [member.article_id for member in story.story_articles]
    window = candidate_window(story, window_days)
    if not members or window is None:
        return 0, []
    since, until = window
    # Existing links are candidates again because the result below replaces the
    # story's whole commentary set.  Excluding them made each hourly run append
    # up to ``commentary_per_story`` new rows forever: the live Swiss Post page
    # accumulated five links even though the configured cap is three.
    excluded = set(members)

    best: dict[uuid.UUID, float] = {}
    unvectorised = 0  # members with no vector draw no candidates; the caller reports it
    for member in members:
        vector = store.vector_of(member)
        if vector is None:
            unvectorised += 1
            continue
        for hit in store.neighbours(
            vector, limit=per_member, since=since, score_threshold=topic_min
        ):
            if hit.article_id in excluded:
                continue
            if hit.score > best.get(hit.article_id, 0.0):
                best[hit.article_id] = hit.score
    if not best:
        return unvectorised, []

    rows = session.scalars(
        select(Article)
        .options(selectinload(Article.outlet))
        .where(
            Article.id.in_(best),
            Article.published_at <= until,
            # Link only a classified perspective, the same rule as
            # `is_confirmed_commentary`. A provisional row was once written
            # while invisible to readers and synthesis; when its label later
            # arrived, the effective source set grew without any observable
            # link change that could advance the story's source revision.
            Article.kind == ArticleKind.PERSPECTIVE,
        )
    ).all()
    found = [(article, best[article.id]) for article in rows]
    found.sort(key=lambda item: item[1], reverse=True)
    return unvectorised, found


def placed_reports(session: Session, story_id: uuid.UUID) -> list[Article]:
    """Reports check B placed on this story's occurrence as commentary.

    Tracking asks check B about each report it proposes and stores the verdict
    per (story, article) in `attachment_check`, whatever the story's status.
    That row is what keeps the report for the story: tracking holds it out of
    discovery for as long as it proposes it, and this linker reads it the
    first time the story is published, so a verdict reached while the story
    was a candidate is not lost by the wait. A report that has since become
    a member of any story is not commentary anywhere.
    """
    return list(
        session.scalars(
            select(Article)
            .options(selectinload(Article.outlet))
            .join(AttachmentCheck, AttachmentCheck.article_id == Article.id)
            .where(
                AttachmentCheck.story_id == story_id,
                AttachmentCheck.relation == COMMENTARY,
                Article.kind == ArticleKind.REPORT,
                Article.id.notin_(select(StoryArticle.article_id)),
            )
        )
    )


def reports_with_a_place(session: Session) -> set[uuid.UUID]:
    """Reports check B has placed on a story that still stands, outside every story.

    A verdict of `commentary` says the report has no occurrence of its own;
    `same_event` says its occurrence is that story's. Either way it must not
    found a second story, and discovery reads this set rather than tracking's
    per-run hold, because tracking holds only what it proposes again. On a
    story that grows past its founding coverage the proposals stop: on
    2026-10-03 a photo gallery called commentary on the 84-member Parmelin
    story at 17:44 was no longer proposed eleven hours later, and founded a
    second resignation story beside seven retrospectives. Over the 199 event
    stories founded from 2026-10-01 to 2026-10-05, this set removes every
    founding report of 6 of the 16 that operators later merged as duplicates.
    It takes one founding report from one other story, which had seven.

    A retracted story is no place. A merged one stands for its keeper.
    """
    return set(
        session.scalars(
            select(AttachmentCheck.article_id)
            .join(Article, Article.id == AttachmentCheck.article_id)
            .join(Story, Story.id == AttachmentCheck.story_id)
            .where(
                AttachmentCheck.relation.in_((COMMENTARY, MEMBER)),
                Article.kind == ArticleKind.REPORT,
                Story.status != StoryStatus.RETRACTED,
                Article.id.notin_(select(StoryArticle.article_id)),
            )
            .distinct()
        )
    )


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0.0


def with_placed_reports(
    pool: list[tuple[Article, float]],
    reports: Sequence[Article],
    story: Story,
    store: VectorStore,
) -> list[tuple[Article, float]]:
    """The candidate pool with the placed reports in it, each at its topic similarity.

    Added directly rather than left to retrieval: a report on the occurrence
    sits among the members in vector space, and on a story with thirty members
    the neighbours each member returns are mostly other members, which the
    candidate query skips. Its topic similarity is the highest cosine to a
    member, the number retrieval would have reported.
    """
    known = {article.id for article, _ in pool}
    member_vectors = [
        v for m in story.story_articles if (v := store.vector_of(m.article_id)) is not None
    ]
    added: list[tuple[Article, float]] = []
    for report in reports:
        if report.id in known:
            continue
        vector = store.vector_of(report.id)
        topic = (
            max((_cosine(vector, v) for v in member_vectors), default=0.0)
            if vector is not None
            else 0.0
        )
        added.append((report, topic))
    return [*pool, *added]


def _select(
    session: Session,
    pool: list[tuple[Article, float]],
    texts: dict[uuid.UUID, str],
    members: list[uuid.UUID],
    reranker: Reranker,
    settings: Settings,
    *,
    limit: int | None,
    placed: frozenset[uuid.UUID] = frozenset(),
) -> list[tuple[Article, float, float]]:
    """Take the candidates the reranker agrees share the story's subject.

    ``placed`` are reports check B has already put on the story's occurrence;
    the floors exist to propose candidates to that check, so they are scored
    for the record and kept whatever they score.

    Answers with (article, topic similarity, event score) in the order the pool
    offered them, up to ``limit`` when one is given.

    Every score goes through the directed cache (`rerank_edges.score_directed`),
    so a candidate already read against these members costs nothing on the
    next run and a new member costs one call per candidate. The candidate is
    the query, the direction that reads an essay fairly (see below), which is
    why the symmetric `pair_score` cache is not used here.

    There is no ceiling. One stood here while any article could be a member:
    a candidate that clustering would have joined was coverage it had missed,
    and filing it as commentary understated it. A perspective is never
    tracked into a story (docs/decisions/0023), so that reasoning no longer
    applies, and the ceiling would only refuse the pieces closest to the
    event -- the analysis of this very vote, the interview about this very
    decision.
    """
    considered = [
        (article, topic)
        for index, (article, topic) in enumerate(pool)
        if article.id in texts and (index < settings.commentary_rerank_max or article.id in placed)
    ]
    member_ids = [m for m in members if m in texts]
    if not considered or not member_ids:
        return []
    forward = score_directed(
        session,
        {article.id: member_ids for article, _ in considered},
        texts,
        reranker,
        batch=settings.rerank_batch,
    )
    chosen: list[tuple[Article, float, float]] = []
    for article, topic in considered:
        scores = {
            member: forward[(article.id, member)]
            for member in member_ids
            if (article.id, member) in forward
        }
        if not scores and article.id not in placed:
            continue
        event = max(scores.values(), default=0.0)
        # The floor uses the higher direction: a WOZ essay used as the query
        # scores 0.807 against a news report, while the report used as the
        # query scores the essay 0.13 (docs/ARCHITECTURE.md 4.4), and a label
        # claiming topical relevance, counted towards nothing, needs no
        # protection that strict.
        if event < settings.commentary_event_min and article.id not in placed:
            continue
        chosen.append((article, topic, event))
        if limit is not None and len(chosen) >= limit:
            break
    return chosen


class Occurrences:
    """Where each perspective already sits, and whether two stories are one occurrence.

    A perspective on a subject is near every story on it, and the linker asks
    story by story, so without a cap across stories one essay would appear
    beside a week of related events. It sits beside at most
    `commentary_stories_per_article` stories, and never beside two stories of
    one occurrence (docs/decisions/0023). A story it founded counts as one of
    its places.

    Two stories are one occurrence when their founding coverage began within
    `OCCURRENCE_HOURS` of each other and most of one's founders would attach
    to the other's, by the cross-encoder statistic and threshold tracking
    attaches with (`tracking.cluster_attaches`). That is the pipeline's own
    "same event" instrument, read from the stories' own membership, and it is
    the one available until stories carry a ``related`` link (decision 0022).
    It errs the safe way: the cross-encoder calls two occurrences of one kind
    the same event more often than the reverse, which costs a link, not a
    duplicate. The time bound comes first because it is free and because it
    is the membership rule itself: coverage more than about 48 hours after an
    occurrence is a new one (decision 0022). Without it, every pair of stories
    on one subject cost about a dozen reranker requests.

    One instance per run: it keeps the verdict for each pair of stories and
    the anchors it loaded, and reads placements from the session, so a link
    written for one story is seen by the next.
    """

    def __init__(self, session: Session, reranker: Reranker, settings: Settings) -> None:
        self.session = session
        self.reranker = reranker
        self.settings = settings
        self._anchors: dict[uuid.UUID, list[Article]] = {}
        self._same: dict[tuple[uuid.UUID, uuid.UUID], bool] = {}
        #: Candidates refused, by reason, for the run's metadata.
        self.refused: dict[str, int] = {"cap": 0, "same_occurrence": 0}

    def _anchors_of(self, story_id: uuid.UUID) -> list[Article]:
        if story_id not in self._anchors:
            # Founding coverage first, as tracking's anchors are: later members
            # may already be the story's aftermath.
            self._anchors[story_id] = list(
                self.session.scalars(
                    select(Article)
                    .join(StoryArticle, StoryArticle.article_id == Article.id)
                    .where(StoryArticle.story_id == story_id)
                    .order_by(
                        StoryArticle.added_at.asc().nulls_last(),
                        Article.published_at.asc().nulls_last(),
                    )
                    .limit(OCCURRENCE_ANCHORS)
                )
            )
        return self._anchors[story_id]

    def same(self, a: uuid.UUID, b: uuid.UUID) -> bool:
        """Whether two stories report one occurrence."""
        key = ordered(a, b)
        if key not in self._same:
            left, right = self._anchors_of(a), self._anchors_of(b)
            first, second = (
                min((x.published_at for x in side if x.published_at), default=None)
                for side in (left, right)
            )
            apart = timedelta(hours=OCCURRENCE_HOURS)
            if first is None or second is None or abs(first - second) > apart:
                self._same[key] = False
                return False
            pairs = {ordered(x.id, y.id) for x in left for y in right}
            texts = {x.id: embeddable_text(x) for x in [*left, *right]}
            threshold = self.settings.story_attach_threshold
            scores = score_pairs(
                self.session,
                pairs,
                texts,
                self.reranker,
                batch=self.settings.rerank_batch,
                confirm_above=threshold,
            )
            left_ids, right_ids = [x.id for x in left], [y.id for y in right]
            self._same[key] = cluster_attaches(
                left_ids, right_ids, scores, threshold=threshold
            ) or cluster_attaches(right_ids, left_ids, scores, threshold=threshold)
        return self._same[key]

    def placements(
        self, article_ids: list[uuid.UUID], story_id: uuid.UUID
    ) -> dict[uuid.UUID, set[uuid.UUID]]:
        """The event stories each article sits in or beside, other than this one."""
        found: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        if not article_ids:
            return found
        linked = select(StoryCommentary.article_id, StoryCommentary.story_id).where(
            StoryCommentary.article_id.in_(article_ids), StoryCommentary.story_id != story_id
        )
        member = (
            select(StoryArticle.article_id, StoryArticle.story_id)
            .join(Story, Story.id == StoryArticle.story_id)
            .where(
                StoryArticle.article_id.in_(article_ids),
                StoryArticle.story_id != story_id,
                Story.kind == StoryKind.EVENT,
            )
        )
        for article_id, other in [*self.session.execute(linked), *self.session.execute(member)]:
            found[article_id].add(other)
        return found

    def eligible(
        self, story: Story, pool: list[tuple[Article, float]]
    ) -> list[tuple[Article, float]]:
        """The candidates that may still be placed beside this story."""
        cap = self.settings.commentary_stories_per_article
        placed = self.placements([article.id for article, _ in pool], story.id)
        kept: list[tuple[Article, float]] = []
        for article, topic in pool:
            others = placed.get(article.id, set())
            if len(others) >= cap:
                self.refused["cap"] += 1
                continue
            if any(self.same(story.id, other) for other in others):
                self.refused["same_occurrence"] += 1
                continue
            kept.append((article, topic))
        return kept


def link_commentary(
    session: Session,
    story: Story,
    *,
    store: VectorStore,
    reranker: Reranker,
    settings: Settings,
    texts: dict[uuid.UUID, str] | None = None,
    occurrences: Occurrences | None = None,
    client: LlmClient | None = None,
) -> tuple[int, int]:
    """Attach topically-related perspectives to one story. Returns how many.

    ``texts`` is what the reranker reads for each member and candidate; left
    out, it is built here from the articles themselves, so the caller does not
    have to retrieve the candidate pool a second time just to know whose text
    to prepare.

    Two gates, each using the signal it is actually good at.

    **Cosine for topic.** It cannot separate events -- measured at 0.845 for
    genuine pairs against 0.843 for junk (docs/decisions/0002) -- which is
    exactly why it is the right instrument for "same subject". Measured on the
    case this was built for: a WOZ commentary on the Neutralitätsinitiative
    scored 0.63 against the story about the poll, and 0.13 against an unrelated
    story about a drummer's death.

    **The reranker for the subject.** It confirms the shared subject is real
    and not shared vocabulary. The higher of the two scoring directions is
    used, unlike clustering, which takes the lower. That rule exists because
    one 0.983 in the wrong direction merged three unrelated fires, and it is
    right for the gate. But it penalises stylistically atypical writing: a WOZ
    essay as query scores 0.807 against a news report, while the report as
    query scores the essay at 0.13. A label claiming topical relevance, counted
    towards nothing, does not need protection that strict.

    ``occurrences`` enforces the per-article cap across the run's stories;
    without it, which the tests use, each story is linked on its own.

    **A language model for the occurrence.** Cosine and the cross-encoder
    only propose. With `commentary_check`, check B of decision 0022 names each
    candidate's relation to the story's founding coverage, and only
    ``commentary`` links: a piece on this occurrence or its immediate subject,
    never one on the general topic. Replayed on a fortnight, similarity alone
    put 7 wrong links in a sample of 30 (docs/evaluations/
    2026-09-30-article-kind-stage2.md). Verdicts are stored per (story,
    article) in `attachment_check` and asked once; if the model cannot
    answer, `CommentaryCheckFailedError` is raised and the story keeps its links.
    """
    old_confirmed = {
        link.article_id
        for link in getattr(story, "commentary", [])
        if is_confirmed_commentary(link.article)
    }
    unvectorised, pool = candidates(
        session,
        story,
        store,
        window_days=settings.commentary_window_days,
        per_member=settings.commentary_neighbours,
        topic_min=settings.commentary_topic_min,
    )
    reports = placed_reports(session, story.id)
    if reports:
        pool = with_placed_reports(pool, reports, story, store)
    placed = frozenset(r.id for r in reports)
    if occurrences is not None:
        # The per-article caps apply to a placed report like to any link.
        pool = occurrences.eligible(story, pool)
    if texts is None:
        texts = {
            member.article_id: embeddable_text(member.article) for member in story.story_articles
        }
        texts.update({article.id: embeddable_text(article) for article, _ in pool})
    members = [member.article_id for member in story.story_articles if member.article_id in texts]
    if not pool or not members:
        session.execute(delete(StoryCommentary).where(StoryCommentary.story_id == story.id))
        if old_confirmed:
            story.source_revision = (getattr(story, "source_revision", None) or 1) + 1
        return 0, unvectorised

    # A newsroom the story does not already have comes first, and only then the
    # strongest subject match.
    #
    # Ranking by similarity alone hands every slot to the outlets that reported
    # the event, because a news report about a subject is far closer to other
    # news reports than an argument about it is. Measured on the
    # Neutralitätsinitiative: all three slots on one story went to RTS, Le Temps
    # and Corriere del Ticino at cosine 0.75-0.85 -- newsrooms already listed
    # above under Perspektiven -- while the WOZ piece on the same Vorlage, the
    # highest-scoring unlinked WOZ article in the corpus at 0.691, got none.
    #
    # A second piece from a voice the reader already has is not the broad
    # spectrum of opinions this section exists for (docs/product.md 1.4). Novelty is
    # the ordering, not a filter: where no outside newsroom qualifies, the
    # covering ones still fill the slots.
    covering = {
        member.article.outlet.newsroom_id
        for member in story.story_articles
        if member.article.outlet is not None
    }
    pool.sort(key=lambda item: (item[0].outlet.newsroom_id in covering, -item[1]))

    if settings.commentary_check:
        if client is None:
            raise ValueError("commentary_check is on but no LLM client was passed")
        # Similarity proposes and the model decides (docs/decisions/0025).
        # Every candidate that clears the floors is asked, so that a refused
        # one leaves its slot to the next rather than to nobody.
        proposed = _select(
            session, pool, texts, members, reranker, settings, limit=None, placed=placed
        )
        founders = founding_ids(story)
        anchors = sorted(
            (m.article for m in story.story_articles if m.article_id in founders),
            key=lambda a: (a.published_at is None, a.published_at),
        )[: settings.story_anchor_size]
        relations = (
            check_attachments(
                session,
                client,
                settings,
                story_id=story.id,
                anchors=anchors,
                candidates=[article for article, _, _ in proposed],
                purpose=COMMENTARY_PURPOSE,
            )
            if proposed and anchors
            else {}
        )
        if relations is None:
            # The last good set stays: nothing is linked on a guess, and
            # nothing already linked is withdrawn because the provider failed.
            raise CommentaryCheckFailedError(story.slug)
        chosen = [c for c in proposed if relations.get(c[0].id) == COMMENTARY][
            : settings.commentary_per_story
        ]
    else:
        chosen = _select(
            session,
            pool,
            texts,
            members,
            reranker,
            settings,
            limit=settings.commentary_per_story,
            placed=placed,
        )

    # A commentary list is a current classification, not an append-only log.
    # Replacing it enforces the configured cap and removes candidates that Stage
    # 1 has since identified as ordinary reporting.  Scoring happens first, so a
    # provider failure leaves the last good set intact.
    #
    # Preserve `added_at` for links that were already present: resetting it to
    # NOW() on every hourly run made `selection.outgrown()` treat unchanged
    # commentary as a brand-new newsroom every cooldown cycle, driving 73.9% of
    # all syntheses (v6..v80) over a 14-day production window (2026-12-14).
    # Read from `story.commentary` (already loaded for `old_confirmed`) so no
    # extra round-trip is needed.
    existing_added = {c.article_id: getattr(c, "added_at", None) for c in story.commentary}
    session.execute(delete(StoryCommentary).where(StoryCommentary.story_id == story.id))
    new_confirmed = {
        article.id for article, _topic, _event in chosen if is_confirmed_commentary(article)
    }
    if new_confirmed != old_confirmed:
        story.source_revision = (getattr(story, "source_revision", None) or 1) + 1
    for article, topic, event in chosen:
        values: dict[str, object] = {
            "story_id": story.id,
            "article_id": article.id,
            "topic_similarity": topic,
            "event_score": event,
        }
        if article.id in existing_added and existing_added[article.id] is not None:
            values["added_at"] = existing_added[article.id]
        session.execute(
            insert(StoryCommentary)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["story_id", "article_id"])
        )
        log.info(
            "commentary.linked",
            story=story.slug,
            outlet=article.outlet.slug,
            topic=round(topic, 3),
            # Not `event=`: that is structlog's own key for the message, and
            # passing it raised at runtime on the first successful link.
            event_score=round(event, 3),
        )
    return len(chosen), unvectorised


def published_stories(session: Session) -> list[Story]:
    """Event stories a commentary can be attached to.

    Debates are excluded: their members are the opinion pieces, and a
    commentary on a debate would be a fourth voice, which joins it as a member
    in `discover_debates` instead.
    """
    return list(
        session.scalars(
            select(Story)
            .options(
                selectinload(Story.story_articles).selectinload(StoryArticle.article),
                selectinload(Story.commentary),
            )
            .where(Story.status == StoryStatus.PUBLISHED, Story.kind == StoryKind.EVENT)
        ).unique()
    )


__all__ = [
    "COMMENTARY",
    "CommentaryCheckFailedError",
    "Occurrences",
    "accepts_new_candidates",
    "candidate_window",
    "candidates",
    "link_commentary",
    "placed_reports",
    "published_stories",
    "reports_with_a_place",
    "with_placed_reports",
]
