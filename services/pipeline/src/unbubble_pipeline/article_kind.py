"""Report, perspective or discard, for every fetched article.

The opinion label answers whether a piece argues a position. The commentary
linker used it to decide whether a piece belongs beside a story, which is a
different question, and the gap fell on the newsrooms the product exists to
show: of one production fortnight, 41 of 47 Republik and 23 of 36 WOZ
articles were linked nowhere, because analysis, essays, explainers and
interviews are rightly not opinion and report no occurrence either
(docs/decisions/0023). The kind names where an article can go: a report to
the stories of its occurrence, a perspective beside them or into a debate, a
discard nowhere.

This module only writes the kind; `clustering` places articles by it. The
opinion classifier runs unchanged beside this one and produces the «Meinung»
mark readers see, which places nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import structlog
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind, FulltextStatus
from unbubble_core.llm.client import LlmClient, LlmError
from unbubble_core.llm.prompts import load_prompt, render, xml_text
from unbubble_core.llm.schemas import ArticleKindLabel
from unbubble_core.models import Article, StoryCommentary
from unbubble_pipeline.opinion import SYSTEM, lead_text
from unbubble_pipeline.synthesis.ledger import record

log = structlog.get_logger(__name__)

PROMPT = "classify_kind"
PURPOSE = "classify_kind"
#: Shown to the model where no opening could be read, so that an empty tag
#: is not read as an article with no text.
NO_OPENING = "(not available: the text is behind a paywall or could not be read)"


def url_path(url: str) -> str:
    """The address without scheme, host or query.

    The section a newsroom files a piece under (``/meinung/``, ``/briefing/``,
    ``/sport/sport-news/…-ticker``) is the cheapest evidence of its kind,
    and for a paywalled article it is most of the evidence there is. The
    host adds nothing the newsroom name does not say.
    """
    return urlsplit(url).path or "/"


def pending_articles(session: Session, *, limit: int, window_days: int) -> list[Article]:
    """Primaries without a kind, newest first, once their fetch has settled.

    The same population the opinion classifier reads, for the same reasons:
    a syndicated copy is the primary's text, and a label from the headline
    alone while the body is still on its way would be a guess.

    Plus every article linked as commentary, whatever its age. A link is
    shown only for a perspective (`sources.is_confirmed_commentary`), so a
    link older than the classifier would vanish from its story the next time
    the story is released, without anyone having judged it. Their bodies may
    be purged by then; the classifier is told the opening is not available.
    """
    since = datetime.now(UTC) - timedelta(days=window_days)
    linked = select(StoryCommentary.article_id)
    return list(
        session.scalars(
            select(Article)
            .options(selectinload(Article.outlet), selectinload(Article.content))
            .where(
                Article.kind.is_(None),
                Article.is_syndication_primary.is_(True),
                Article.fulltext_status != FulltextStatus.PENDING,
                Article.title != "",
                or_(Article.published_at >= since, Article.id.in_(linked)),
            )
            .order_by(Article.published_at.desc())
            .limit(limit)
        ).all()
    )


def prompt_for(article: Article, settings: Settings) -> str:
    """The filled prompt. The opening is read only from what the fetch stored,
    which for a paywalled article is nothing: no text is fetched here."""
    template, _version = load_prompt(PROMPT)
    body = article.content.fulltext if article.content is not None else None
    lead = lead_text(body, chars=settings.classify_lead_chars)
    return render(
        template,
        outlet_name=xml_text(article.outlet.name),
        article_language=article.language.value,
        url_path=xml_text(url_path(article.url)),
        title=xml_text(article.title),
        teaser=xml_text(article.teaser or ""),
        lead=xml_text(lead) if lead else NO_OPENING,
    )


def classify_one(session: Session, article: Article, client: LlmClient, settings: Settings) -> bool:
    """Write one article's kind and reason; return whether it was written.

    A failed call is recorded in ``llm_call`` and leaves the kind NULL, so the
    next run asks again and the asset's all-failed rule turns an outage red.
    """
    if article.kind is not None:
        return False
    user = prompt_for(article, settings)
    model = f"openai/{settings.model_extraction}"
    try:
        label, result = client.structured(
            model=model, system=SYSTEM, user=user, schema=ArticleKindLabel, temperature=0.0
        )
    except LlmError as exc:
        record(session, purpose=PURPOSE, model=model, subject_id=article.id, error=str(exc))
        return False
    except Exception as exc:  # noqa: BLE001  # recorded in llm_call and counted by the asset, which raises when nothing worked
        record(session, purpose=PURPOSE, model=model, subject_id=article.id, error=str(exc))
        log.warning("classify_kind.provider_error", article=str(article.id), error=str(exc)[:200])
        return False
    record(session, purpose=PURPOSE, model=model, subject_id=article.id, result=result)
    article.kind = ArticleKind(label.kind)
    article.kind_reason = label.reason
    return True


__all__ = ["PROMPT", "PURPOSE", "classify_one", "pending_articles", "prompt_for", "url_path"]
