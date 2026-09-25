"""Opt-in, unpublished framing comparison using existing local article text.

Run with --story SLUG --outlets nzz,srf-news. No source bodies or private
reasoning are exported. Every provider response is priced before validation;
there are no automatic retries. Production assets remain unchanged while the
editorial approach is calibrated.

Frozen against three private names in `unbubble_core.llm.client` -- pricing
before the call, recording answers that failed validation, and reporting a
finish reason are exactly what the public `structured()` hides. See this
package's README for why that is not fixable by swapping the call, and what to
do instead if the experiment has to be re-run.
"""

import argparse
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from unbubble_core.db import session_scope
from unbubble_core.llm.client import (
    CallResult,
    LlmClient,
    _json_schema_format,
    _unfence,
    is_scaleway,
)
from unbubble_core.llm.pricing import cost_usd
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.llm.schemas import ArticlePerspective
from unbubble_core.models import Story
from unbubble_core.spend import spend_today, unpriced_today
from unbubble_pipeline.synthesis.framing_inputs import (
    Evidence,
    profile_for,
    render_source,
    source_data,
    stable,
    validate_references,
)
from unbubble_pipeline.synthesis.framing_inputs import (
    Finding as Finding,
)
from unbubble_pipeline.synthesis.framing_review import (
    REPAIRABLE,
    CardReview,
    candidate,
    repairable,
    source_risk,
)
from unbubble_pipeline.synthesis.ledger import record
from unbubble_pipeline.synthesis.prompting import build_input


class FindingCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding: int
    verdict: Literal["supported", "unsupported", "uncertain"]
    reason: str
    paragraphs: list[int]


class EvidenceAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checks: list[FindingCheck]


class CardAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["supported", "unsupported", "uncertain"]
    reason: str
    issues: list[str]
    paragraphs: list[int]


def checked_evidence(evidence: Evidence, audit: EvidenceAudit, count: int) -> Evidence:
    ids = [check.finding for check in audit.checks]
    if sorted(ids) != list(range(1, len(evidence.findings) + 1)):
        raise ValueError("Audit must check every finding exactly once")
    for check in audit.checks:
        if any(i < 1 or i > count for i in check.paragraphs):
            raise ValueError("Audit cites a nonexistent paragraph")
        if check.verdict == "supported" and not check.paragraphs:
            raise ValueError("Support requires source references")
    kept = {check.finding for check in audit.checks if check.verdict == "supported"}
    return evidence.model_copy(
        update={"findings": [f for i, f in enumerate(evidence.findings, 1) if i in kept]}
    )


def card_passes(audit: CardAudit, count: int) -> bool:
    if any(i < 1 or i > count for i in audit.paragraphs):
        raise ValueError("Card audit cites a nonexistent paragraph")
    return audit.verdict == "supported" and not audit.issues and bool(audit.paragraphs)


class Experiment:
    def __init__(self, client: LlmClient, verifier_model: str | None = None) -> None:
        self.client = client
        self.verifier_model = verifier_model
        self.reserved = 0.0

    def call(self, purpose: str, user: str, thinking: bool, schema: type[BaseModel]) -> BaseModel:
        settings = self.client.settings.model_copy(
            update={
                "llm_disable_thinking": not thinking,
                "llm_reasoning": "low" if thinking else "off",
                "llm_rate_limit_retries": 0,
            }
        )
        client = LlmClient(settings)
        selected_model = (
            self.verifier_model
            if self.verifier_model and schema in (EvidenceAudit, CardAudit, CardReview)
            else settings.model_synthesis
        )
        model = f"openai/{selected_model}"
        system = "Analyse media framing from supplied evidence. Return the requested JSON only."
        # The first pilot exhausted 4096 before returning a thinking answer.
        # Keep the overall reservation unchanged while allowing a longer call.
        if thinking:
            ceiling = 8192
        elif schema is ArticlePerspective:
            ceiling = 1536
        else:
            ceiling = 3072
        # UTF-8 bytes are a deliberately conservative input-token bound.
        # Reserve at uncached rates, including all allowed reasoning/output.
        response_format = (
            {"type": "json_object"} if schema is ArticlePerspective else _json_schema_format(schema)
        )
        bound = cost_usd(
            model, len((system + user + stable(response_format)).encode()) + 512, ceiling
        )
        if bound is None or self.reserved + bound > 0.20:
            raise RuntimeError("Experiment's conservative USD 0.20 reservation exhausted")
        with session_scope() as session:
            if (
                unpriced_today(session)
                or spend_today(session) + bound > settings.llm_daily_spend_cap_usd
            ):
                raise RuntimeError("Daily spend guard prevents this experiment call")
        self.reserved += bound
        started = time.monotonic()
        response = client._completion(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format=response_format,
            max_tokens=ceiling,
            temperature=0.2,
        )
        usage = response.usage
        price = cost_usd(model, usage.prompt_tokens, usage.completion_tokens)
        details = getattr(usage, "prompt_tokens_details", None)
        cached = getattr(details, "cached_tokens", None)
        completion_details = getattr(usage, "completion_tokens_details", None)
        reasoning = getattr(completion_details, "reasoning_tokens", None)
        finish = response.choices[0].finish_reason
        result = CallResult(
            model=model,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            cost_usd=price,
            cached_prompt_tokens=cached,
            latency_ms=int((time.monotonic() - started) * 1000),
        )
        output = None
        error = None
        if finish != "stop":
            error = f"Provider did not finish: {finish}"
        else:
            try:
                output = schema.model_validate_json(
                    _unfence(response.choices[0].message.content or "")
                )
            except ValueError:
                error = "Invalid structured output"
        # Commit independently, including failed validation, without raw responses.
        with session_scope() as session:
            record(
                session,
                purpose="framing_eval",
                model=model,
                subject_id=None,
                result=result,
                error=error,
            )
        print(
            stable(
                {
                    "stage": purpose,
                    "thinking": thinking,
                    "usage": result.model_dump(),
                    "reasoning_tokens": reasoning,
                    "finish": finish,
                }
            ),
            flush=True,
        )
        if error:
            raise RuntimeError(error)
        assert output is not None
        print(
            stable({"stage": purpose, "thinking": thinking, "output": output.model_dump()}),
            flush=True,
        )
        return output


def review_and_repair(
    experiment: Experiment,
    slug: str,
    source: str,
    evidence: Evidence,
    card: BaseModel,
    language: str,
    thinking: bool,
    count: int,
) -> tuple[BaseModel, CardReview, bool]:
    def review(proposed: BaseModel) -> CardReview:
        result = experiment.call(
            slug + ":review_card_v2",
            render(
                load_prompt("framing_verify_card")[0],
                article=source,
                evidence=stable(evidence.model_dump()),
                card=stable(proposed.model_dump()),
            ),
            thinking,
            CardReview,
        )
        assert isinstance(result, CardReview)
        return result

    checked = review(card)
    if not repairable(checked, count):
        return card, checked, False
    # Exactly one rewrite. Advisory preferences never reach the repair prompt.
    corrected = experiment.call(
        slug + ":repair_card",
        render(
            load_prompt("framing_repair_card")[0],
            article=source,
            card=stable(card.model_dump()),
            language=language,
            issues=stable([i.model_dump() for i in checked.issues if i.kind in REPAIRABLE]),
        ),
        thinking,
        ArticlePerspective,
    )
    return corrected, review(corrected), True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--story", required=True)
    parser.add_argument("--outlets", default="nzz,srf-news")
    parser.add_argument("--thinking", choices=("both", "on", "off"), default="off")
    parser.add_argument("--cards-only", action="store_true", help="Skip legacy collection extracts")
    parser.add_argument("--verifier-model", default=None)
    parser.add_argument("--output-language", choices=("de", "fr", "it"), default="de")
    args = parser.parse_args()
    client = LlmClient()
    if not is_scaleway(client.settings.llm_api_base):
        raise RuntimeError("This comparison is scoped to the configured Scaleway endpoint")
    selected = args.outlets.split(",")
    if not 1 <= len(selected) <= 2 or len(set(selected)) != len(selected):
        raise ValueError("Choose one or two different outlets for this bounded pilot")
    with session_scope() as session:
        story = session.scalar(select(Story).where(Story.slug == args.story))
        if story is None:
            raise ValueError("Story not found")
        built = None if args.cards_only else build_input(story, client.settings)
        if built is None and not args.cards_only:
            raise ValueError("Missing story extracts")
        coverage = built[0] if built else {}
        coverage["outlet_context"] = {
            member.article.outlet.slug: profile_for(member.article.outlet, client.settings)
            for member in story.story_articles
        }
        articles = {}
        for member in sorted(story.story_articles, key=lambda m: str(m.article.id)):
            article = member.article
            slug = article.outlet.slug
            if slug not in selected or slug in articles:
                continue
            body = article.content.fulltext if article.content else None
            if not body or len(body) > 20000:
                continue
            paragraphs = [p.strip() for p in body.splitlines() if p.strip()]
            articles[slug] = (
                paragraphs,
                profile_for(article.outlet, client.settings),
                article.title,
            )
        if set(articles) != set(selected):
            raise ValueError("Selected outlets need available full text under 20,000 characters")
    experiment = Experiment(client, verifier_model=args.verifier_model)
    modes = (False, True) if args.thinking == "both" else (args.thinking == "on",)
    for thinking in modes:
        analyses = {}
        for slug in sorted(articles):
            paragraphs, profile, title = articles[slug]
            risk = source_risk("\n".join(paragraphs))
            if risk:
                print(
                    stable(
                        {
                            "stage": slug + ":result",
                            "status": "withheld_source_quality",
                            "reason": risk,
                        }
                    ),
                    flush=True,
                )
                continue
            source = stable(source_data(title, paragraphs))
            # The same rendering production uses, so the experiment measures
            # the prompt as it runs; the verifiers below read the JSON form.
            prompt = render(
                load_prompt("framing_evidence")[0],
                article=render_source(title, paragraphs, scope="retrieved article text"),
            )
            evidence = experiment.call(slug + ":evidence", prompt, thinking, Evidence)
            assert isinstance(evidence, Evidence)
            validate_references(evidence, len(paragraphs))
            audit = experiment.call(
                slug + ":verify_evidence",
                render(
                    load_prompt("framing_verify_evidence")[0],
                    article=source,
                    evidence=stable(evidence.model_dump()),
                ),
                thinking,
                EvidenceAudit,
            )
            assert isinstance(audit, EvidenceAudit)
            evidence = checked_evidence(evidence, audit, len(paragraphs))
            if not evidence.findings:
                print(
                    stable({"stage": slug + ":result", "status": "withheld_no_supported_findings"}),
                    flush=True,
                )
                continue
            prompt = render(
                load_prompt("framing_perspective")[0],
                evidence=stable(evidence.model_dump()),
                profile=stable({**profile, "article_headline": title}),
                language={"de": "Deutsch", "fr": "français", "it": "italiano"}[
                    args.output_language
                ],
            )
            perspective = experiment.call(
                slug + ":perspective", prompt, thinking, ArticlePerspective
            )
            original_card = perspective.model_dump()
            perspective, card_audit, repaired = review_and_repair(
                experiment,
                slug,
                source,
                evidence,
                perspective,
                args.output_language,
                thinking,
                len(paragraphs),
            )
            accepted = candidate(card_audit, len(paragraphs))
            print(
                stable(
                    {
                        "stage": slug + ":result",
                        "status": "candidate" if accepted else "withheld",
                        "surviving_findings": len(evidence.findings),
                        "repair_attempted": repaired,
                        "text_changed": perspective.model_dump() != original_card,
                        "advisories": [
                            i.model_dump() for i in card_audit.issues if i.kind not in REPAIRABLE
                        ],
                        "human_approval_required": True,
                    }
                ),
                flush=True,
            )
            if not accepted:
                continue
            analyses[slug] = {
                "evidence": evidence.model_dump(),
                "perspective": perspective.model_dump(),
                "profile": profile,
            }
        if args.cards_only:
            continue
        prompt = render(
            load_prompt("framing_gaps")[0], coverage=stable(coverage), analyses=stable(analyses)
        )
        experiment.call("collection:gaps", prompt, thinking, ArticlePerspective)


if __name__ == "__main__":
    main()
