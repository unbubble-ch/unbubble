"""Stage 1: structured extraction, one article at a time, in its own language.

Output is Pydantic-validated; on failure the client retries once with the
validation error in the prompt, and a second failure dead-letters. What lands
on the article is perspekt's own analysis -- claims, frame, tone, gists -- not
the publisher's text, which is why it is display-safe while the full text it
was derived from is not.
"""

import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from perspekt_core.config import Settings
from perspekt_core.llm.client import LlmClient, LlmError
from perspekt_core.llm.prompts import load_prompt, render
from perspekt_core.llm.schemas import ArticleExtraction
from perspekt_core.models import Article, ArticleContent, StoryArticle
from perspekt_pipeline.synthesis.ledger import dead_letter, record

log = structlog.get_logger(__name__)

PROMPT = "extract_v1"
SYSTEM = (
    "Du bist ein praeziser Analyst fuer Schweizer Medien. Du antwortest "
    "ausschliesslich mit JSON nach dem vorgegebenen Schema."
)

#: How much article text Stage 1 sees. Enough for framing and claims without
#: paying for the whole body on long features.
MAX_BODY_CHARS = 6000


def pending_articles(session: Session, limit: int) -> list[Article]:
    """Story members that have no extraction yet, best-covered stories first.

    Only story members: an article that never reached a story needs no
    extraction, and extracting everything ingested would spend most of the
    inference budget on material no reader will ever see.

    Ordered by the story's newsroom count so the two stages converge. Ordering
    by publication date instead left Stage 2 with nothing to do -- it wants the
    best-covered stories, and Stage 1 was extracting whatever happened to be
    newest, which was usually somewhere else entirely.
    """
    from perspekt_core.models import Story

    return list(
        session.scalars(
            select(Article)
            .join(StoryArticle, StoryArticle.article_id == Article.id)
            .join(Story, Story.id == StoryArticle.story_id)
            .options(selectinload(Article.outlet), selectinload(Article.content))
            .where(Article.extraction.is_(None), Article.title != "")
            .order_by(Story.newsroom_count.desc(), Article.published_at.desc().nullslast())
            .limit(limit)
        )
    )


def body_for(article: Article, content: ArticleContent | None) -> str:
    """The best text available: full text if we have it, else the teaser.

    A teaser-only article still yields a usable frame and gist, which is what
    keeps paywalled outlets present in the comparison instead of silently
    dropping out of it.
    """
    if content is not None and content.fulltext:
        return content.fulltext[:MAX_BODY_CHARS]
    return article.teaser or article.title


def extract_one(
    session: Session, article: Article, client: LlmClient, settings: Settings
) -> ArticleExtraction | None:
    template, prompt_version = load_prompt(PROMPT)
    user = render(
        template,
        outlet_name=article.outlet.name,
        article_language=article.language.value,
        published_at=article.published_at.isoformat() if article.published_at else "unknown",
        title=article.title,
        fulltext=body_for(article, article.content),
    )
    model = f"openai/{settings.model_extraction}"
    try:
        extraction, result = client.structured(
            model=model, system=SYSTEM, user=user, schema=ArticleExtraction, temperature=0.1
        )
    except LlmError as exc:
        record(session, purpose="extract", model=model, subject_id=article.id, error=str(exc))
        dead_letter(
            session,
            stage="extract",
            subject_id=article.id,
            payload={"url": article.url, "prompt_version": prompt_version},
            error=str(exc),
        )
        return None
    except Exception as exc:
        record(session, purpose="extract", model=model, subject_id=article.id, error=str(exc))
        log.warning("extract.provider_error", article=str(article.id), error=str(exc)[:200])
        return None

    record(session, purpose="extract", model=model, subject_id=article.id, result=result)
    _apply(article, extraction, prompt_version)
    return extraction


def _apply(article: Article, extraction: ArticleExtraction, prompt_version: str) -> None:
    article.extraction = {
        **extraction.model_dump(mode="json"),
        "prompt_version": prompt_version,
    }
    article.gists = extraction.gists.as_dict()
    article.is_opinion = extraction.is_opinion


def extractions_for(
    session: Session, article_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The Stage 1 output Stage 2 consumes, keyed by article."""
    rows = session.scalars(
        select(Article).where(Article.id.in_(article_ids), Article.extraction.isnot(None))
    ).all()
    return {row.id: row.extraction for row in rows if row.extraction}
