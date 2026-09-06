"""Persist source-scoped framing once per article for private-alpha synthesis."""

from sqlalchemy.orm import Session

from unbubble_core.config import Settings
from unbubble_core.llm.client import LlmClient, is_scaleway
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.models import Article
from unbubble_pipeline.framing_inputs import Evidence, source_data, stable, validate_references
from unbubble_pipeline.framing_review import source_risk
from unbubble_pipeline.synthesis.ledger import record


def enrich(session: Session, article: Article, client: LlmClient, settings: Settings) -> None:
    template, version = load_prompt("framing_evidence_v2")
    body = article.content.fulltext if article.content else None
    data = dict(article.extraction or {})
    data["framing_prompt_version"] = version
    if not body or len(body) > 20000 or source_risk(body):
        data["framing_status"] = "unusable_or_partial_source"
        data["framing"] = None
        article.extraction = data
        return
    paragraphs = [p.strip() for p in body.splitlines() if p.strip()]
    model = f"openai/{settings.model_extraction}"
    try:
        evidence, result = client.structured(
            model=model,
            system="Analyse media framing from evidence. Return JSON only.",
            user=render(template, article=stable(source_data(article.title, paragraphs))),
            schema=Evidence,
            response_format="json_object" if is_scaleway(settings.llm_api_base) else "json_schema",
            temperature=0.2,
            max_tokens=3072,
            max_retries=0,
        )
        record(
            session, purpose="framing_extract", model=model, subject_id=article.id, result=result
        )
        validate_references(evidence, len(paragraphs))
    except Exception as exc:  # noqa: BLE001 -- omit the card, preserve valid basic extraction
        record(
            session,
            purpose="framing_extract",
            model=model,
            subject_id=article.id,
            error=type(exc).__name__,
        )
        data["framing_status"] = "failed"
        data["framing"] = None
    else:
        data["framing_status"] = "ready"
        data["framing"] = evidence.model_dump()
    article.extraction = data
