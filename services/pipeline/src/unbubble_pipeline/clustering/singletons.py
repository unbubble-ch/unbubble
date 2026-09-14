"""Choosing which unmatched articles become stories on their own.

Normally a lone article is not a story: this product compares how newsrooms
framed the same event, and one article is no comparison. But that is only half of
what it is for. Getting a reader out of a bubble also means showing them what one
side reported and the others did not -- and two of our newsrooms almost never
share an event with anybody.

Measured over the corpus, the share of each outlet's articles that ends up in any
cluster at all:

    republik     1.0%      weltwoche   19.5%      blick        42.2%
    woz          4.6%      rts-info    24.5%      watson       62.6%

The gap between 4.6% and 19.5% is the whole rule. It is a fact about genre, not
about politics, and keying on it rather than on a fög bucket has three
consequences worth having: Republik qualifies without unbubble inventing a
political rating for it (docs/product.md 1.3), the news outlets never qualify because
they cluster normally, and moving the left/right cut can no longer switch
clustering behaviour on or off as a side effect.

Selection then has to be ruthless, because eligibility alone leaves far too many:
157 unclustered articles from those two outlets over the first corpus. Three
filters, in order of how much they remove:

1. **A standing column is not a story.** Recurrence is read off the headline
   before the first colon, which is how Swiss papers name their columns.
2. **It has to be readable.** With one article there is nothing else to write the
   story from, so a teaser or a purged body leaves a page that can never say more
   than its own headline.
3. **It has to connect to what the rest of the press is covering.** An essay on
   the Neutralitätsinitiative, which 87 articles in the corpus touch, adds a
   perspective to a debate the reader is already following. An essay on a subject
   nobody else went near is a good read that answers no question the front page
   is asking. Measured as the best cosine to any article from an outlet that is
   *not* one of these -- which is also why it cannot be gamed by the two of them
   writing about each other.

157 becomes 28 after the first two and 7 at a connectedness floor of 0.70, with a
hard cap on top so a burst cannot flood a review queue whose only bottleneck is
human attention.

Two guards were added after the rule misfired on a rebuilt corpus
(docs/decisions/0011). The clustering rate is read from story membership, and
the morning the story table was rebuilt that history was empty: the Weltwoche,
31% clustered a week later, read as 0% and had eight pieces published as unique
perspectives. So the rate is not trusted until the oldest story is
``singleton_min_history_days`` old. And one of those eight was a four-topic
daily digest -- "Erdrutschsieg für die AfD ... Amoklauf: Dickes Lob ...
ETH-Forscher fordern ... Budliger-Artieda ..." -- which is a newsletter, not a
perspective on anything; a headline made of several sentences is filtered before
anything is paid for it.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import structlog

from unbubble_core.config import Settings
from unbubble_core.enums import FulltextStatus
from unbubble_core.models import Article
from unbubble_core.ratings import title_head
from unbubble_core.rerank import Reranker

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Candidate:
    """One article that could stand alone, and how well it connects."""

    article_id: uuid.UUID
    outlet_slug: str
    title: str
    connectedness: float


#: Sentence boundaries inside a headline: a full stop, question or exclamation
#: mark followed by a space and a capital. "Amoklauf: Dickes Lob" is one
#: sentence with a colon; "... aus der Schweiz. Amoklauf: ..." is two.
_SENTENCE_BREAK = re.compile(r"[.!?]\s+(?=[A-ZÄÖÜ«\"„])")
#: From how many sentences on a headline is a digest rather than a title. Real
#: headlines run to one sentence, occasionally two ("X. Y reagiert."); a daily
#: newsletter's subject line lists its items.
DIGEST_SENTENCES = 3


def looks_like_digest(title: str) -> bool:
    """Whether a headline is a list of several items rather than one story's title."""
    return len(_SENTENCE_BREAK.split(title.strip())) >= DIGEST_SENTENCES


def enough_history(oldest_story: datetime | None, *, now: datetime, settings: Settings) -> bool:
    """Whether story membership goes back far enough to read a clustering rate from it."""
    if oldest_story is None:
        return False
    return oldest_story <= now - timedelta(days=settings.singleton_min_history_days)


def essayistic_outlets(
    rates: Mapping[uuid.UUID, tuple[int, int]],
    settings: Settings,
) -> set[uuid.UUID]:
    """Outlet ids whose articles almost never join a cluster.

    `rates` maps outlet id to (articles, ever-clustered) counted over the whole
    corpus, not over the current window. That distinction was a bug first: the
    rate was computed from the articles in the seven-day clustering window, and a
    weekly holds one issue there -- about fifteen articles against Blick's
    eleven hundred. So the minimum-sample guard rejected precisely the outlets
    the rule exists for, and the first live run produced nothing.

    Measuring over the full corpus is also the more honest question. How often an
    outlet shares an event with the rest of the press is a property of what it
    publishes, not of which seven days you sampled.

    Outlets below `singleton_min_articles` are still excluded. A share is
    meaningless on four articles, and a feed that first arrives between two runs
    would otherwise read as 0% and qualify at once.
    """
    # If nothing anywhere has ever clustered, this is not an essayistic corpus --
    # it is a broken pipeline, and promoting every article as its own story would
    # be the worst possible response to it.
    if not any(clustered for _total, clustered in rates.values()):
        # Nothing anywhere has ever clustered: not an essayistic corpus, a
        # broken pipeline. Said out loud, because the empty result it produces
        # is indistinguishable from "no candidates today".
        log.error("singletons.nothing_has_clustered", outlets=len(rates))
        return set()

    return {
        outlet_id
        for outlet_id, (total, clustered) in rates.items()
        if total >= settings.singleton_min_articles
        and clustered / total <= settings.singleton_cluster_rate_max
    }


def connectedness(
    candidates: Sequence[uuid.UUID],
    vectors: Mapping[uuid.UUID, list[float]],
    reference: Sequence[uuid.UUID],
) -> dict[uuid.UUID, float]:
    """Best cosine from each candidate to anything in `reference`.

    `reference` is deliberately every article from an outlet that is *not*
    essayistic. Comparing against the whole corpus would let the two of them
    validate each other -- two essays about the same untouched subject would each
    look well connected -- and the question being asked is whether the wider press
    is covering this, not whether a fellow magazine is.

    One matrix product rather than a loop: 28 candidates against ~4000 vectors is
    instant in numpy and a minute in Python.
    """
    usable = [a for a in reference if a in vectors]
    wanted = [a for a in candidates if a in vectors]
    if not usable or not wanted:
        return {}
    matrix = np.array([vectors[a] for a in usable], dtype=np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-12
    probe = np.array([vectors[a] for a in wanted], dtype=np.float32)
    probe /= np.linalg.norm(probe, axis=1, keepdims=True) + 1e-12
    best = (probe @ matrix.T).max(axis=1)
    return {article_id: float(score) for article_id, score in zip(wanted, best, strict=True)}


def _eligible(
    articles: Mapping[uuid.UUID, Article],
    clustered: set[uuid.UUID],
    essayists: set[uuid.UUID],
    recurring: Mapping[tuple[uuid.UUID, str], int],
) -> list[uuid.UUID]:
    """Articles worth scoring at all, before anything expensive is paid for.

    An article already in a story is not standing alone; one without a body
    cannot be synthesised from; a title head the same outlet has used more
    than once is a standing column, which is furniture rather than a
    perspective nobody else offered; and a headline that lists several
    subjects is a digest, which is a perspective on nothing in particular.
    """
    eligible: list[uuid.UUID] = []
    for article_id, article in articles.items():
        if article_id in clustered or article.outlet_id not in essayists:
            continue
        if article.fulltext_status != FulltextStatus.FETCHED:
            continue
        if recurring.get((article.outlet_id, title_head(article.title)), 0) > 1:
            continue
        if looks_like_digest(article.title):
            continue
        eligible.append(article_id)
    return eligible


def choose(
    articles: Mapping[uuid.UUID, Article],
    clustered: set[uuid.UUID],
    vectors: Mapping[uuid.UUID, list[float]],
    recurring: Mapping[tuple[uuid.UUID, str], int],
    rates: Mapping[uuid.UUID, tuple[int, int]],
    settings: Settings,
    *,
    reranker: Reranker | None = None,
    member_texts: Mapping[uuid.UUID, str] | None = None,
    candidate_texts: Mapping[uuid.UUID, str] | None = None,
) -> list[Candidate]:
    """The unmatched articles that earn a story of their own, best first.

    The reranker pass is the last filter and the one that separates the two
    things a high topic score cannot tell apart:

        high topic, high event   a clustering near-miss -- it *is* that story,
                                 and publishing it alone says the opposite
        high topic, low event    same subject, different piece: a perspective
        low topic                unrelated

    Measured on the live corpus, the difference is not marginal. "Neutralitäts-
    initiative: Neutral für Putins Kriegskassen?" scored topic 0.790 and event
    0.293, so it was the top-ranked singleton candidate while actually being the
    same event as a published story -- and RTS pieces on Ebola and a drought
    scored 0.998, i.e. certainly the same event. Without this check those are
    promoted as unique perspectives, which is precisely backwards.

    It runs only on candidates that already cleared every cheaper filter, so the
    cost is a handful of calls: eight on the current corpus.
    """
    essayists = essayistic_outlets(rates, settings)
    if not essayists:
        return []

    eligible = _eligible(articles, clustered, essayists, recurring)

    reference = [a for a, art in articles.items() if art.outlet_id not in essayists]
    scores = connectedness(eligible, vectors, reference)

    ranked = sorted(
        (
            (score, article_id)
            for article_id, score in scores.items()
            if score >= settings.singleton_connectedness_min
        ),
        key=lambda row: (-row[0], str(row[1])),
    )

    chosen: list[Candidate] = []
    for score, article_id in ranked:
        if len(chosen) >= settings.singleton_max_per_run:
            break
        if reranker is not None and member_texts and candidate_texts:
            text = candidate_texts.get(article_id)
            nearest = _nearest_members(article_id, vectors, member_texts, limit=5)
            if not (text and nearest):
                # The near-miss check cannot run for this candidate. Skip the
                # candidate, not the check: promoting an unverified article as a
                # "unique perspective" is the failure this filter exists to stop.
                log.warning("singletons.unverifiable_candidate", article_id=str(article_id))
                continue
            results = reranker.score(text, [member_texts[m] for m in nearest])
            event = max((r.score for r in results), default=0.0)
            if event >= settings.rerank_threshold:
                log.info(
                    "singleton.is_a_clustering_miss",
                    title=articles[article_id].title[:70],
                    topic=round(score, 3),
                    event_score=round(event, 3),
                )
                continue
        chosen.append(
            Candidate(
                article_id=article_id,
                outlet_slug=articles[article_id].outlet.slug,
                title=articles[article_id].title,
                connectedness=score,
            )
        )
    if len(ranked) > len(chosen):
        log.info("singleton.narrowed", above_floor=len(ranked), chosen=len(chosen))
    return chosen


def _nearest_members(
    article_id: uuid.UUID,
    vectors: Mapping[uuid.UUID, list[float]],
    member_texts: Mapping[uuid.UUID, str],
    *,
    limit: int,
) -> list[uuid.UUID]:
    """The story members closest in subject, so the reranker is asked about the
    only candidates that could plausibly be the same event."""
    probe = vectors.get(article_id)
    usable = [m for m in member_texts if m in vectors]
    if probe is None or not usable:
        return []
    matrix = np.array([vectors[m] for m in usable], dtype=np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-12
    vector = np.array(probe, dtype=np.float32)
    vector /= np.linalg.norm(vector) + 1e-12
    order = np.argsort(-(matrix @ vector))[:limit]
    return [usable[int(i)] for i in order]


__all__ = [
    "DIGEST_SENTENCES",
    "Candidate",
    "choose",
    "connectedness",
    "enough_history",
    "essayistic_outlets",
    "looks_like_digest",
]
