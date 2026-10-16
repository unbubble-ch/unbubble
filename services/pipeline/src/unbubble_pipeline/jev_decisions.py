"""The pipeline's closed questions, asked of a Jev decision model instead of the LLM.

Selected by ``decisions_backend = "jev"``. Each function answers the same
question its LLM counterpart does, in the shape the caller already consumes,
so a call site switches with one branch and nothing downstream changes.

Jev returns probabilities, not prose, so the ``reason`` a verdict is stored
with names the probability that decided it. The partitions (check A and the
debate check) are not one answer here but every pairwise answer, grouped in
code by average linkage: the model judges pairs, the rule that turns pairs
into groups is ours and is a number in `config`.
"""

from __future__ import annotations

import itertools
import uuid
from collections.abc import Sequence
from datetime import datetime

from unbubble_core.config import Settings
from unbubble_core.jev import SAME, JevAnswer, JevClient, question, same_occurrence
from unbubble_core.models import Article
from unbubble_pipeline.opinion import lead_text, url_path

_clients: dict[int, JevClient] = {}


def client(settings: Settings) -> JevClient:
    """One client per settings object, so a run reuses its connections."""
    if id(settings) not in _clients:
        _clients[id(settings)] = JevClient(settings)
    return _clients[id(settings)]


def enabled(settings: Settings) -> bool:
    return settings.decisions_backend == "jev"


def _section(url: str) -> str | None:
    # One rule for what a section is, the one the LLM checks use.
    from unbubble_pipeline.clustering.confirm import _section as section

    return section(url)


def card(
    article: Article,
    settings: Settings,
    *,
    founding_span: tuple[datetime, datetime] | None = None,
) -> dict[str, object]:
    """What the membership questions see of one article: our metadata, the
    newsroom's headline and teaser, and the gap to the founding coverage stated
    as numbers, because the model reads dates as text, not as quantities."""
    d: dict[str, object] = {
        "newsroom": article.outlet.name,
        "language": article.language.value,
        "headline": article.title,
    }
    teaser = " ".join((article.teaser or "").split())[: settings.confirm_teaser_chars]
    if teaser:
        d["teaser"] = teaser
    section = _section(article.url)
    if section:
        d["section"] = section
    published = article.published_at
    if founding_span is not None and published is not None:
        first, latest = founding_span
        d["hours_after_first_founding"] = round((published - first).total_seconds() / 3600)
        d["hours_after_latest_founding"] = round((published - latest).total_seconds() / 3600)
    elif published is not None:
        d["published"] = f"{published:%Y-%m-%d %H:%M}"
    return d


def classifier_state(article: Article, settings: Settings) -> dict[str, object]:
    body = article.content.fulltext if article.content is not None else None
    d: dict[str, object] = {
        "newsroom": article.outlet.name,
        "language": article.language.value,
        "address": url_path(article.url),
        "headline": article.title,
    }
    if article.teaser:
        d["teaser"] = article.teaser
    opening = lead_text(body, chars=settings.classify_lead_chars)
    if opening:
        d["opening"] = opening
    return d


def classify_kind(
    jev: JevClient, article: Article, settings: Settings
) -> tuple[str, float, JevAnswer]:
    """The kind Jev chooses and its confidence; the caller decides whether to use it."""
    answer = jev.ask(classifier_state(article, settings), {"kind": question("kind")})
    kind, confidence = answer.choice("kind")
    return kind, confidence, answer


def classify_opinion(
    jev: JevClient, article: Article, settings: Settings
) -> tuple[bool, JevAnswer]:
    answer = jev.ask(
        classifier_state(article, settings),
        {"opinion": question("opinion")},
    )
    return answer.noul("opinion") >= settings.jev_opinion_threshold, answer


def relations(
    jev: JevClient,
    settings: Settings,
    anchors: Sequence[Article],
    candidates: Sequence[Article],
) -> tuple[dict[uuid.UUID, tuple[str, str]], JevAnswer]:
    """Check B: each candidate's relation to the occurrence the anchors report,
    as (relation, reason). One request; each candidate is its own question."""
    dated = [a.published_at for a in anchors if a.published_at is not None]
    span = (min(dated), max(dated)) if dated else None
    state = {
        "founding": [card(a, settings) for a in anchors],
        "candidates": {
            f"c{i}": card(c, settings, founding_span=span) for i, c in enumerate(candidates)
        },
    }
    questions = {
        f"c{i}": question("relation", candidate=f"candidates.c{i}") for i in range(len(candidates))
    }
    answer = jev.ask(state, questions)
    out: dict[uuid.UUID, tuple[str, str]] = {}
    for i, c in enumerate(candidates):
        relation, confidence = answer.choice(f"c{i}")
        out[c.id] = (relation, f"jev: {relation}, confidence {confidence:.2f}")
    return out, answer


def _pairwise(
    jev: JevClient,
    settings: Settings,
    articles: Sequence[Article],
    *,
    debate: bool,
) -> tuple[dict[tuple[int, int], float], JevAnswer]:
    """Every pair's probability of reporting one occurrence (of arguing one
    question, for a debate), from one request holding each article once."""
    state = {f"a{i}": card(a, settings) for i, a in enumerate(articles)}
    pairs = list(itertools.combinations(range(len(articles)), 2))
    if debate:
        questions = {f"p{i}_{j}": question("same_question", a=f"a{i}", b=f"a{j}") for i, j in pairs}
    else:
        questions = {f"p{i}_{j}": same_occurrence(f"a{i}", f"a{j}") for i, j in pairs}
    answer = jev.ask(state, questions)
    if debate:
        return {(i, j): answer.noul(f"p{i}_{j}") for i, j in pairs}, answer
    return {(i, j): answer.probability(f"p{i}_{j}", SAME) for i, j in pairs}, answer


def average_linkage(
    n: int, similarity: dict[tuple[int, int], float], cut: float
) -> list[list[int]]:
    """Merge the two closest groups while their mean distance (one minus the
    probability) stays within ``cut``."""
    groups = [[i] for i in range(n)]
    while len(groups) > 1:
        best: tuple[float, int, int] | None = None
        for x, y in itertools.combinations(range(len(groups)), 2):
            distance = sum(
                1 - similarity[(min(a, b), max(a, b))] for a in groups[x] for b in groups[y]
            ) / (len(groups[x]) * len(groups[y]))
            if best is None or distance < best[0]:
                best = (distance, x, y)
        assert best is not None
        if best[0] > cut:
            break
        _, x, y = best
        groups[x] += groups.pop(y)
    return groups


def partition(
    jev: JevClient,
    settings: Settings,
    articles: Sequence[Article],
    *,
    debate: bool = False,
) -> tuple[list[tuple[uuid.UUID, ...]], list[uuid.UUID], JevAnswer]:
    """Check A (or the debate check): groups of two or more articles that report
    one occurrence (argue one question), and the articles that fit none."""
    similarity, answer = _pairwise(jev, settings, articles, debate=debate)
    groups = average_linkage(len(articles), similarity, settings.jev_partition_cut)
    kept = [tuple(articles[i].id for i in sorted(g)) for g in groups if len(g) >= 2]
    unrelated = [articles[g[0]].id for g in groups if len(g) == 1]
    return kept, unrelated, answer


def same_subject(
    jev: JevClient, settings: Settings, earlier: str, later: str
) -> tuple[bool, float, JevAnswer]:
    answer = jev.ask(
        {"earlier_story": earlier, "later_story": later},
        {"same": question("same_subject")},
    )
    p = answer.noul("same")
    return p >= settings.jev_subject_threshold, p, answer


__all__ = [
    "average_linkage",
    "card",
    "classify_kind",
    "classify_opinion",
    "partition",
    "relations",
    "same_subject",
]
