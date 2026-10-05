"""What a story is called, and therefore what its URL is for ever.

A slug is generated once, at promotion, and never rewritten (docs/ARCHITECTURE.md 6). Two
independent things decide it: which of the cluster's articles stands for the
event, and what the model makes of that.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.llm.client import LlmClient
from unbubble_core.models import Article
from unbubble_pipeline.slugs import neutral_slug

#: Rolling-digest and live-ticker headlines. They belong to a story but must
#: not *name* it: SRF and others publish roundups that mention several events,
#: and letting one anchor the slug produces permanent URLs like
#: "kulturnews-in-kurzform-zz-top-drummer-frank-beard". Extend as new formats
#: appear; being wrong here costs a slightly worse slug, nothing more.
DIGEST_HEADLINE = re.compile(
    r"(?:\+\+\+|in kurzform|news aus dem|die neuesten entwicklungen"
    r"|live-?ticker|das wichtigste des tages|im ticker|ticker zum)",
    re.I,
)


def lead_article(
    articles: list[Article], vectors: dict[uuid.UUID, list[float]] | None = None
) -> Article:
    """The article a story is named after, and therefore its permanent URL.

    The most *representative* headline, not the earliest one. Picking the
    earliest gave slugs like "kulturnews-in-kurzform-zz-top-drummer-frank-beard"
    because SRF publishes digest formats ("Kulturnews in Kurzform", "News aus
    dem Tennis") that arrive first and bury the actual story in a roundup.
    The headline nearest the cluster centroid is the one that describes what
    the cluster is about.
    """
    known = vectors or {}
    usable = [a for a in articles if a.id in known]
    if len(usable) > 1:
        import numpy as np

        matrix = np.asarray([known[a.id] for a in usable], dtype=np.float32)
        centroid = matrix.mean(axis=0)
        norm = np.linalg.norm(centroid)
        if norm > 0:
            closeness = matrix @ (centroid / norm)
            order = sorted(
                range(len(usable)),
                key=lambda i: (
                    bool(DIGEST_HEADLINE.search(usable[i].title)),
                    -float(closeness[i]),
                    usable[i].published_at or datetime.max.replace(tzinfo=UTC),
                ),
            )
            return usable[order[0]]
    return min(
        articles,
        key=lambda a: (a.published_at or datetime.max.replace(tzinfo=UTC), -len(a.title)),
    )


def name_story(
    articles: list[Article],
    vectors: dict[uuid.UUID, list[float]] | None,
    session: Session,
    client: LlmClient,
    settings: Settings,
) -> str:
    """The slug for a cluster about to become a story.

    Named after the event rather than after whichever headline sat closest to
    the centroid (`docs/decisions/0006`). Falls back to exactly that on any
    failure, because a story must still get a URL when the model is down, and
    the URL is permanent either way.
    """
    # The fallback is a headline, so it is a German one where a German
    # newsroom reported: the URL should not be a lottery of languages.
    german = [a for a in articles if a.language == Language.DE]
    lead = lead_article(german or articles, vectors)
    return neutral_slug(
        [article.title for article in articles],
        lead.title,
        session,
        client,
        settings,
    )


__all__ = ["DIGEST_HEADLINE", "lead_article", "name_story"]
