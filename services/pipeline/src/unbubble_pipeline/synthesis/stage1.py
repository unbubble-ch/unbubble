"""Stage 1: structured extraction, one article at a time, in its own language.

Output is Pydantic-validated; on failure the client retries once with the
validation error in the prompt, and a second failure dead-letters. What lands
on the article is unbubble's own analysis -- claims, frame, tone, gists -- not
the publisher's text, which is why it is display-safe while the full text it
was derived from is not.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.config import Settings, get_settings
from unbubble_core.enums import FulltextStatus, Language
from unbubble_core.headlines import missing as missing_headlines
from unbubble_core.headlines import usable as usable_headlines
from unbubble_core.llm.client import LlmClient, LlmError
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.llm.schemas import ArticleExtraction
from unbubble_core.llm.translate import translate_headline
from unbubble_core.models import Article, ArticleContent, StoryArticle
from unbubble_pipeline.synthesis.ledger import dead_letter, record

log = structlog.get_logger(__name__)

PROMPT = "extract_v3"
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
    """Ready story members with missing or stale input, best-covered first.

    Only story members: an article that never reached a story needs no
    extraction, and extracting everything ingested would spend most of the
    inference budget on material no reader will ever see.

    Ordered by the story's newsroom count so the two stages converge. Ordering
    by publication date instead left Stage 2 with nothing to do -- it wants the
    best-covered stories, and Stage 1 was extracting whatever happened to be
    newest, which was usually somewhere else entirely.

    **Commentary counts as a story member here.** It reaches a story through
    `story_commentary` rather than `story_articles`, and selecting only the
    latter meant a commentary could never carry an extraction -- so Stage 2
    could not discuss it even once it was allowed to, and the reader saw a card
    on the page that the synthesis above it was blind to. It is the same
    oversight recorded in CLAUDE.md 4.4 for `article.is_opinion`, which is
    written by Stage 1 and therefore never reaches the non-members that the
    opinion gate was meant to classify.
    """
    from unbubble_core.models import Story, StoryCommentary

    linked = (
        select(StoryArticle.article_id.label("article_id"), Story.newsroom_count.label("rank"))
        .join(Story, Story.id == StoryArticle.story_id)
        .union_all(
            select(
                StoryCommentary.article_id.label("article_id"),
                Story.newsroom_count.label("rank"),
            ).join(Story, Story.id == StoryCommentary.story_id)
        )
        .subquery()
    )

    candidates = session.scalars(
        select(Article)
        .join(linked, linked.c.article_id == Article.id)
        .options(selectinload(Article.outlet), selectinload(Article.content))
        .where(Article.fulltext_status != FulltextStatus.PENDING, Article.title != "")
        .order_by(linked.c.rank.desc(), Article.published_at.desc().nullslast())
    ).unique()
    selected = []
    for article in candidates:
        if needs_extraction(article, get_settings()):
            selected.append(article)
            if len(selected) >= limit:
                break
    return selected if limit > 0 else []


def articles_missing_headlines(session: Session, limit: int) -> list[Article]:
    """Story members whose headline is not available in all three languages.

    Separate from `pending_articles` because it is a different question. That
    one asks who has no extraction at all; this one asks who is missing a
    display field, which includes every article extracted under an older prompt
    -- and nothing else revisits those, since Stage 1 selects on
    ``extraction IS NULL``. A prompt fix therefore never reached the articles
    already extracted, which is why two of them still served their own French
    and Italian headlines as German.

    The gap test is Python-side: it needs `langid`, so it cannot be pushed into
    SQL. Only the candidate set is narrowed here -- story members, extracted,
    and not already holding three usable slots -- and the count is small enough
    that reading them to decide is cheaper than the calls it saves.
    """
    from unbubble_core.models import Story

    rows = session.scalars(
        select(Article)
        .join(StoryArticle, StoryArticle.article_id == Article.id)
        .join(Story, Story.id == StoryArticle.story_id)
        .options(selectinload(Article.outlet))
        .where(Article.extraction.isnot(None), Article.title != "")
        .order_by(Story.newsroom_count.desc(), Article.published_at.desc().nullslast())
    ).unique()

    out: list[Article] = []
    for article in rows:
        if missing_headlines(
            article.title_translations, original=article.title, language=article.language
        ):
            out.append(article)
        if len(out) >= limit:
            break
    return out


def body_for(article: Article, content: ArticleContent | None) -> str:
    """The best text available: full text if we have it, else the teaser.

    A teaser-only article still yields a usable frame and gist, which is what
    keeps paywalled outlets present in the comparison instead of silently
    dropping out of it.
    """
    if content is not None and content.fulltext:
        return content.fulltext[:MAX_BODY_CHARS]
    return article.teaser or article.title


def input_metadata(article: Article) -> dict[str, str | bool]:
    body = body_for(article, article.content)
    full = article.content.fulltext if article.content else None
    return {
        "scope": "retrieved_text" if full else "teaser_or_title",
        "truncated": bool(full and len(full) > MAX_BODY_CHARS),
        "content_hash": hashlib.sha256(
            f"{article.title}\n{article.language}\n{article.published_at}\n{body}".encode()
        ).hexdigest(),
    }


def needs_extraction(article: Article, settings: Settings | None = None) -> bool:
    """Whether either the basic extract or private-alpha framing needs work."""
    return needs_basic_extraction(article) or needs_framing(article, settings)


def needs_basic_extraction(article: Article) -> bool:
    if article.fulltext_status == FulltextStatus.PENDING:
        return False
    if not article.extraction:
        return True
    # Retention expiry must not replace a full-text analysis with a teaser.
    if article.fulltext_status == FulltextStatus.PURGED:
        return False
    return article.extraction.get("input") != input_metadata(article)


def needs_framing(article: Article, settings: Settings | None) -> bool:
    """Select a bounded framing repair without repeating the basic extract."""
    if not settings or settings.release_policy != "private_alpha" or not article.extraction:
        return False
    if article.fulltext_status in (FulltextStatus.PENDING, FulltextStatus.PURGED):
        return False
    from unbubble_pipeline.synthesis.framing import framing_source

    if framing_source(article) is None:
        return False
    current_version = load_prompt("framing_evidence_v2")[1]
    if article.extraction.get("framing_prompt_version") != current_version:
        return True
    status = article.extraction.get("framing_status")
    if status == "ready":
        return False
    if status == "failed":
        # Existing failures predate the bounded corrective retry. Once a new
        # attempt has been recorded, do not spend on the same item forever.
        return int(article.extraction.get("framing_attempts") or 0) < 1
    return True


def extract_one(session: Session, article: Article, client: LlmClient, settings: Settings) -> bool:
    if article.fulltext_status == FulltextStatus.PENDING:
        return False
    if article.extraction and not needs_basic_extraction(article):
        if needs_framing(article, settings):
            from unbubble_pipeline.synthesis.framing import enrich

            return enrich(session, article, client, settings)
        return False
    template, prompt_version = load_prompt(PROMPT)
    source = input_metadata(article)
    user = render(
        template,
        outlet_name=article.outlet.name,
        article_language=article.language.value,
        published_at=article.published_at.isoformat() if article.published_at else "unknown",
        title=article.title,
        fulltext=(
            f"Input scope: {source['scope']}; truncated: {source['truncated']}. "
            "Retrieval does not independently establish completeness.\n"
            + body_for(article, article.content)
        ),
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
        return False
    except Exception as exc:  # noqa: BLE001  # recorded in llm_call and counted; the asset raises when nothing worked
        # A provider error is not dead-lettered, matching Stage 2: the dead-letter
        # queue is for output a human must look at, and an outage needs no
        # per-article review. The article keeps `extraction IS NULL`, so the
        # next run simply picks it up again -- verified 2026-08-27 by running the
        # asset against a dead endpoint: attempt 1 failed loudly, the articles
        # were extracted by the next healthy run, nothing was lost.
        record(session, purpose="extract", model=model, subject_id=article.id, error=str(exc))
        log.warning("extract.provider_error", article=str(article.id), error=str(exc)[:200])
        return False

    record(session, purpose="extract", model=model, subject_id=article.id, result=result)
    _apply(article, extraction, prompt_version, had_fulltext=_has_fulltext(article))
    article.extraction = {
        **(article.extraction or {}),
        "input": source,
        "extracted_at": datetime.now(UTC).isoformat(),
    }
    if source["truncated"]:
        article.extraction = {**article.extraction, "omissions": []}
    fill_missing_headlines(article, client, model, session)
    if settings.release_policy == "private_alpha":
        from unbubble_pipeline.synthesis.framing import enrich

        enrich(session, article, client, settings)
    return True


@dataclass(frozen=True, slots=True)
class HeadlineFill:
    """What one article's headline repair actually did.

    Three numbers because they mean three different things: `filled` is work
    done; `provider_failures` is an outage signal the asset raises on when it is
    total; and the difference -- answers that came back but were rejected as
    unusable (unchanged, or in the wrong language) -- is a quality signal to
    count, not an outage. On 2026-08-27 an asset guard that saw only `filled ==
    0` failed a run in which all twenty calls had succeeded.
    """

    filled: list[Language]
    attempted: int
    provider_failures: int

    @property
    def rejected(self) -> int:
        return self.attempted - len(self.filled) - self.provider_failures


def fill_missing_headlines(
    article: Article, client: LlmClient, model: str, session: Session | None = None
) -> HeadlineFill:
    """Translate the headline slots the main call could not fill.

    A reader whose language is missing sees the original with a language tag,
    which is honest but is the bubble this product exists to open. One extra
    call per missing language is cheap next to that, and most articles need
    none.

    Gaps are found with the shared predicate rather than by absent dict keys.
    A slot holding the untranslated original is *present* but unusable, and
    keying on presence alone left it in place forever: it is what put RTS's
    French headline on the German story page.

    Returns the languages actually filled, so a caller can report real work
    rather than attempts.
    """
    have = dict(article.title_translations or {})
    filled: list[Language] = []
    attempted = provider_failures = 0
    for language in missing_headlines(have, original=article.title, language=article.language):
        attempted += 1
        translated, call = translate_headline(
            client,
            model=model,
            title=article.title,
            source=article.language,
            target=language,
        )
        if session is not None:
            record(
                session,
                purpose="translate_headline",
                model=model,
                subject_id=article.id,
                result=call,
                error=None if call else "provider call failed",
            )
        if call is None:
            provider_failures += 1
        if translated:
            have[language.value] = translated
            filled.append(language)
    # Re-checked on the way out: a repaired row must not keep the bad slot the
    # translator declined to replace.
    article.title_translations = usable_headlines(
        have, original=article.title, language=article.language
    )
    return HeadlineFill(filled=filled, attempted=attempted, provider_failures=provider_failures)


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
    """The slots that were actually translated, per `unbubble_core.headlines`.

    The model returns the original headline unchanged often enough that this
    cannot be trusted on write, and the same predicate guards the read side.
    """
    return usable_headlines(headlines, original=article.title, language=article.language)


def extractions_for(
    session: Session, article_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    """The Stage 1 output Stage 2 consumes, keyed by article."""
    rows = session.scalars(
        select(Article).where(Article.id.in_(article_ids), Article.extraction.isnot(None))
    ).all()
    return {row.id: row.extraction for row in rows if row.extraction}
