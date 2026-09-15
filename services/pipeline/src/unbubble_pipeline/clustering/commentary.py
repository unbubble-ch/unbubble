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
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings
from unbubble_core.enums import StoryKind, StoryStatus
from unbubble_core.models import Article, Story, StoryArticle, StoryCommentary
from unbubble_core.rerank import Reranker
from unbubble_core.sources import is_confirmed_commentary
from unbubble_core.vectors import VectorStore
from unbubble_pipeline.clustering.embedding import embeddable_text
from unbubble_pipeline.clustering.rerank_edges import score_directed

log = structlog.get_logger(__name__)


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
            # Link only a confirmed opinion. A provisional row was previously
            # written while remaining invisible to readers and synthesis; when
            # Stage 1 later changed NULL to true, the effective source set grew
            # without any observable link change that could advance the story's
            # source revision.
            Article.is_opinion.is_(True),
        )
    ).all()
    found = [(article, best[article.id]) for article in rows]
    found.sort(key=lambda item: item[1], reverse=True)
    return unvectorised, found


def _select(
    session: Session,
    pool: list[tuple[Article, float]],
    texts: dict[uuid.UUID, str],
    members: list[uuid.UUID],
    reranker: Reranker,
    settings: Settings,
) -> list[tuple[Article, float, float]]:
    """Take the candidates the reranker agrees are the subject but not the event.

    Answers with (article, topic similarity, event score) in the order the pool
    offered them, up to `commentary_per_story`.

    Every score goes through the directed cache (`rerank_edges.score_directed`),
    so a candidate already read against these members costs nothing on the
    next run and a new member costs one call per candidate. The direction is
    kept deliberately -- see the ceiling below -- which is why the symmetric
    `pair_score` cache is not used here.
    """
    considered = [
        (article, topic)
        for article, topic in pool[: settings.commentary_rerank_max]
        if article.id in texts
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
        if not scores:
            continue
        event = max(scores.values())
        # The ceiling has to be judged on the statistic *clustering* judges on,
        # which is the lower of the two directions.
        #
        # "Anything at or above `rerank_threshold` is a clustering miss rather
        # than a commentary" is the right rule and it was applied to the wrong
        # number. Clustering takes the min of both directions; this took the
        # candidate-as-query score, and docs/ARCHITECTURE.md 4.4 already records that this
        # direction is systematically inflated for exactly the writing commentary
        # exists to catch -- "a WOZ essay used as the query scores 0.807 against
        # a news report, while the report used as the query scores the essay
        # 0.13".
        #
        # So the two mechanisms read opposite ends of the same asymmetry and both
        # said no. Measured on the WOZ piece about the Neutralitätsinitiative,
        # against two published stories on that exact vote: clustering saw
        # 0.086 and 0.091 and declined it as not the same event, while commentary
        # saw 0.600 and 0.807 and declined it as clustering's job. It is the
        # strongest unlinked WOZ article in the corpus and nothing could take it.
        #
        # If clustering looked at this pair and passed, it is not a clustering
        # miss, whatever the other direction says.
        # Only paid for when it can change the answer. The reverse direction
        # needs the member as the query, so it is a call per member; computing it
        # for every candidate would multiply the cost of this asset by the size
        # of the story. Candidates below the ceiling are already kept, so the
        # question only arises for the ones this rule used to discard.
        if event >= settings.rerank_threshold:
            best = max(scores, key=lambda member: scores[member])
            back = score_directed(
                session, {best: [article.id]}, texts, reranker, batch=settings.rerank_batch
            )
            reverse = back.get((best, article.id), 0.0)
            if min(event, reverse) >= settings.rerank_threshold:
                continue
        # The floor still uses the higher direction: a label claiming topical
        # relevance and counted towards nothing needs no protection that strict.
        if event < settings.commentary_event_min:
            continue
        chosen.append((article, topic, event))
        if len(chosen) >= settings.commentary_per_story:
            break
    return chosen


def link_commentary(
    session: Session,
    story: Story,
    *,
    store: VectorStore,
    reranker: Reranker,
    settings: Settings,
    texts: dict[uuid.UUID, str] | None = None,
) -> tuple[int, int]:
    """Attach topically-related non-coverage to one story. Returns how many.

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

    **The reranker for the boundary.** It confirms the shared subject is real
    and, more importantly, proves the link is *not* an event match: anything at
    or above `rerank_threshold` is a clustering miss rather than a commentary,
    and is left alone rather than filed here under a label that understates it.

    The higher of the two scoring directions is used, unlike clustering, which
    takes the lower. That rule exists because one 0.983 in the wrong direction
    merged three unrelated fires, and it is right for the gate. But it penalises
    stylistically atypical writing: a WOZ essay as query scores 0.807 against a
    news report, while the report as query scores the essay at 0.13. A label
    claiming topical relevance, counted towards nothing, does not need
    protection that strict.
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

    chosen = _select(session, pool, texts, members, reranker, settings)

    # A commentary list is a current classification, not an append-only log.
    # Replacing it enforces the configured cap and removes candidates that Stage
    # 1 has since identified as ordinary reporting.  Scoring happens first, so a
    # provider failure leaves the last good set intact.
    session.execute(delete(StoryCommentary).where(StoryCommentary.story_id == story.id))
    new_confirmed = {
        article.id for article, _topic, _event in chosen if is_confirmed_commentary(article)
    }
    if new_confirmed != old_confirmed:
        story.source_revision = (getattr(story, "source_revision", None) or 1) + 1
    for article, topic, event in chosen:
        session.execute(
            insert(StoryCommentary)
            .values(
                story_id=story.id,
                article_id=article.id,
                topic_similarity=topic,
                event_score=event,
            )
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
    "accepts_new_candidates",
    "candidate_window",
    "candidates",
    "link_commentary",
    "published_stories",
]
