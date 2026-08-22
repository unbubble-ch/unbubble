"""Stage 1: structured extraction, one article at a time, in its own language.

Output is Pydantic-validated; on failure the client retries once with the
validation error in the prompt, and a second failure dead-letters. What lands
on the article is unbubble's own analysis -- claims, frame, tone, gists -- not
the publisher's text, which is why it is display-safe while the full text it
was derived from is not.
"""

import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings
from unbubble_core.enums import ALL_LANGUAGES
from unbubble_core.llm.client import LlmClient, LlmError
from unbubble_core.llm.langid import detect
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.llm.schemas import ArticleExtraction
from unbubble_core.llm.translate import translate_headline
from unbubble_core.models import Article, ArticleContent, StoryArticle
from unbubble_pipeline.synthesis.ledger import dead_letter, record

log = structlog.get_logger(__name__)

PROMPT = "extract_v2"
SYSTEM = (
    "Du bist ein praeziser Analyst fuer Schweizer Medien. Du antwortest "
    "ausschliesslich mit JSON nach dem vorgegebenen Schema."
)

#: How much article text Stage 1 sees.
#:
#: Was 6000, which truncated 22 of 773 story members -- but those 22 are
#: exactly the long features where framing lives, and a bias analysis that
#: never reads the second half of an argument is guessing. Measured against
#: the corpus: mean body 2542 chars, max 56101, so 20000 covers essentially
#: everything while leaving the average call unchanged. The cap exists at all
#: only to stop one pathological page from dominating a batch's token spend.
MAX_BODY_CHARS = 20000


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
    from unbubble_core.models import Story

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
    _apply(article, extraction, prompt_version, had_fulltext=_has_fulltext(article))
    _fill_missing_headlines(article, client, model)
    return extraction


def _fill_missing_headlines(article: Article, client: LlmClient, model: str) -> None:
    """Translate the headline slots the main call could not fill.

    A reader whose language is missing sees the original with a language tag,
    which is honest but is the bubble this product exists to open. One extra
    call per missing language is cheap next to that, and most articles need
    none.
    """
    have = dict(article.title_translations or {})
    for language in ALL_LANGUAGES:
        if language.value in have or language == article.language:
            continue
        translated = translate_headline(
            client,
            model=model,
            title=article.title,
            source=article.language,
            target=language,
        )
        if translated:
            have[language.value] = translated
    article.title_translations = have


def _has_fulltext(article: Article) -> bool:
    return bool(article.content is not None and article.content.fulltext)


def _apply(
    article: Article,
    extraction: ArticleExtraction,
    prompt_version: str,
    *,
    had_fulltext: bool,
) -> None:
    stored = extraction.model_dump(mode="json")
    headlines = _checked_headlines(extraction.headlines.as_dict(), article)
    stored["headlines"] = headlines

    # An omission found in a paywalled teaser is a fact about our access, not
    # about the newsroom. The prompt says not to infer one from where the text
    # stops, and mostly it obeys -- but a 147-character Tages-Anzeiger teaser
    # still came back with "no statement from the initiative's supporters",
    # which is true of the teaser and says nothing about the article. Dropped
    # here rather than trusted upstream, because this one would be published
    # as a claim about a newsroom.
    if not had_fulltext:
        stored["omissions"] = []

    article.extraction = {**stored, "prompt_version": prompt_version}
    article.gists = extraction.gists.as_dict()
    article.title_translations = headlines
    article.is_opinion = extraction.is_opinion


def _checked_headlines(headlines: dict[str, str], article: Article) -> dict[str, str]:
    """Drop headline slots that were not actually translated.

    The model sometimes returns the original headline unchanged in all three
    slots -- reliably so for live-ticker titles like "En direct, guerre en
    Ukraine - ...", which it seems to read as a name rather than a sentence.
    A French string sitting in the German slot is worse than an absent one: the
    page would present it as the German headline and the reader would be back
    in the bubble, only now misinformed about whose words they are reading.

    Two ways a slot fails. It is byte-identical to the original, or `langid`
    positively identifies it as some other language than the slot's. Detection
    returning None is not a failure -- headlines are short and often carry no
    function words at all, so silence there means "cannot tell", and a
    plausible translation is kept.
    """
    checked: dict[str, str] = {}
    original = article.title.strip()
    for code, text in headlines.items():
        candidate = (text or "").strip()
        if not candidate:
            continue
        if code != article.language.value and candidate == original:
            continue
        detected = detect(candidate)
        if detected is not None and detected.value != code:
            continue
        checked[code] = candidate
    return checked


def extractions_for(
    session: Session, article_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The Stage 1 output Stage 2 consumes, keyed by article."""
    rows = session.scalars(
        select(Article).where(Article.id.in_(article_ids), Article.extraction.isnot(None))
    ).all()
    return {row.id: row.extraction for row in rows if row.extraction}
