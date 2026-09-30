"""Persist source-scoped framing findings once per article, for the newsroom cards."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.enums import AnalysisScope
from unbubble_core.llm.client import LlmClient, is_scaleway
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.models import Article
from unbubble_pipeline.synthesis.framing_inputs import (
    Evidence,
    render_source,
    validate_references,
    verified_terms,
)
from unbubble_pipeline.synthesis.ledger import record

MAX_FRAMING_BODY_CHARS = 20_000


def source_risk(body: str) -> str | None:
    """Why a retrieved body cannot be read as the whole article, if it cannot."""
    # A marker on its own line denotes a page-level cut. Inline bracketed
    # ellipses are ordinary omissions inside quotations; treating every one as
    # a truncated page rejected valid Le Temps and RTS articles in production.
    if any(line.strip() in {"[…]", "[...]"} for line in body.splitlines()):
        return "standalone_excerpt_marker"
    return None


@dataclass(frozen=True, slots=True)
class FramingSource:
    paragraphs: list[str]
    scope: AnalysisScope


def framing_source(article: Article) -> FramingSource | None:
    """Choose the strongest lawfully retrieved text and state its limits."""
    body = article.content.fulltext if article.content else None
    if body:
        risk = source_risk(body)
        limited = len(body) > MAX_FRAMING_BODY_CHARS or risk is not None
        scope = AnalysisScope.TRUNCATED_TEXT if limited else AnalysisScope.FULL_TEXT
        if risk:
            lines = body.splitlines()
            marker = next(
                (index for index, line in enumerate(lines) if line.strip() in {"[…]", "[...]"}),
                len(lines),
            )
            text = "\n".join(lines[:marker])[:MAX_FRAMING_BODY_CHARS]
        else:
            text = body[:MAX_FRAMING_BODY_CHARS]
    elif article.teaser:
        scope = AnalysisScope.PUBLIC_PREVIEW
        text = article.teaser
    else:
        # A headline alone can reveal headline wording but cannot support a
        # useful article-level framing card.
        return None
    paragraphs = [paragraph.strip() for paragraph in text.splitlines() if paragraph.strip()]
    return FramingSource(paragraphs=paragraphs, scope=scope) if paragraphs else None


def enrich(session: Session, article: Article, client: LlmClient, settings: Settings) -> bool:
    template, version = load_prompt("framing_evidence")
    data = dict(article.extraction or {})
    data["framing_prompt_version"] = version
    source = framing_source(article)
    if source is None:
        data["framing_status"] = "unusable_or_partial_source"
        data["framing"] = None
        data["framing_scope"] = None
        article.extraction = data
        return False
    data["framing_attempts"] = int(data.get("framing_attempts") or 0) + 1
    data["framing_scope"] = source.scope.value
    model = f"openai/{settings.model_extraction}"
    try:
        evidence, result = client.structured(
            model=model,
            system="Analyse media framing from evidence. Return JSON only.",
            user=render(
                template,
                article=render_source(article.title, source.paragraphs, scope=source.scope.value),
            ),
            schema=Evidence,
            response_format="json_object" if is_scaleway(settings.llm_api_base) else "json_schema",
            temperature=0.2,
            max_tokens=3072,
            max_retries=1,
        )
        record(
            session, purpose="framing_extract", model=model, subject_id=article.id, result=result
        )
        validate_references(evidence, len(source.paragraphs))
    except Exception as exc:  # noqa: BLE001  # omit the card, preserve valid basic extraction
        record(
            session,
            purpose="framing_extract",
            model=model,
            subject_id=article.id,
            error=f"{type(exc).__name__}: {exc}",
        )
        data["framing_status"] = "failed"
        data["framing"] = None
        ready = False
    else:
        terms, dropped = verified_terms(evidence, source.paragraphs, article.title)
        data["framing_status"] = "ready"
        data["framing"] = evidence.model_copy(update={"terms": terms}).model_dump()
        data["framing_terms_dropped"] = dropped
        ready = True
    article.extraction = data
    return ready
