"""Opt-in two-source verifier screening; expected labels never reach the model."""

import hashlib

from sqlalchemy import select

from unbubble_core.db import session_scope
from unbubble_core.llm.client import LlmClient, is_scaleway
from unbubble_core.llm.prompts import load_prompt, render
from unbubble_core.models import Story
from unbubble_pipeline.framing_eval import (
    EvidenceAudit,
    Experiment,
    Finding,
    checked_evidence,
)
from unbubble_pipeline.framing_inputs import Evidence, source_data, stable

MODELS = (
    "deepseek-v4-flash-0731",
    "mistral-small-3.2-24b-instruct-2506",
    "qwen3.6-35b-a3b",
    "qwen3.5-397b-a17b",
    "glm-5.2",
)

# Source-checked propositions from the previous pilot. This is a small diagnostic
# set, not a blind benchmark. True means supported; false means contradicted.
CASES = (
    (
        "volkswagen-aufsichtsrat-beschliesst-50-000-weiteren-stellenabbau",
        "srf-news",
        (
            (
                "The company is quoted only indirectly, unlike the union which is quoted directly.",
                [5, 7, 13],
                False,
            ),
            (
                "The article attributes the necessity argument to VW's boards and also reports "
                "the union's criticism of management.",
                [10, 13],
                True,
            ),
            (
                "The journalist states in their own voice that the cuts are necessary; "
                "necessity is not attributed to the company.",
                [10],
                False,
            ),
            (
                "The closing body paragraphs give the union's response and its account of "
                "preserved co-determination the final position.",
                [13, 14],
                True,
            ),
        ),
    ),
    (
        "staenderatskommission-stimmt-fuer-eu-vertragspaket",
        "watson",
        (
            (
                "The article qualifies the clear committee majority by noting its composition "
                "and the unexplained third no vote.",
                [2, 3],
                True,
            ),
            (
                "The unions' threat to reject the package is quoted verbatim as a direct "
                "quotation, unlike the committee's position.",
                [9],
                False,
            ),
            (
                "The article ends with the unions' rejection threat, "
                "giving their opposition the final word.",
                [9],
                False,
            ),
            (
                "The report explains wage-protection disagreements and notes criticism "
                "from both the left and the employer association.",
                [8, 9],
                True,
            ),
        ),
    ),
)


def main() -> None:
    client = LlmClient()
    if not is_scaleway(client.settings.llm_api_base):
        raise RuntimeError("Scaleway-only experiment")
    prepared = []
    with session_scope() as session:
        for slug, outlet, claims in CASES:
            story = session.scalar(select(Story).where(Story.slug == slug))
            if story is None:
                raise ValueError("Missing benchmark story")
            article = next(
                m.article for m in story.story_articles if m.article.outlet.slug == outlet
            )
            if article.content is None or not article.content.fulltext:
                raise ValueError("Benchmark source text unavailable")
            paragraphs = [p.strip() for p in article.content.fulltext.splitlines() if p.strip()]
            source = stable(source_data(article.title, paragraphs))
            evidence = Evidence(
                findings=[
                    Finding(
                        lens="sourcing",
                        voice="narrator",
                        treatment="editorial_selection",
                        observation=claim,
                        paragraphs=refs,
                        strength="moderate",
                        counterevidence="Check the full source for counterevidence.",
                        counter_paragraphs=[],
                    )
                    for claim, refs, _ in claims
                ],
                limits="Assess only the supplied text.",
            )
            prompt = render(
                load_prompt("framing_verify_evidence_v1")[0],
                article=source,
                evidence=stable(evidence.model_dump()),
            )
            prepared.append((outlet, prompt, evidence, len(paragraphs), [v for _, _, v in claims]))
            print(
                stable(
                    {
                        "case": outlet,
                        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                    }
                ),
                flush=True,
            )
    experiment = Experiment(client)  # ONE aggregate USD 0.20 reservation across all models.
    settings = client.settings
    for model in MODELS:
        experiment.client = LlmClient(
            settings.model_copy(update={"model_synthesis": model, "llm_fallback_api_base": None})
        )
        for outlet, prompt, evidence, count, expected in prepared:
            try:
                audit = experiment.call(model + ":" + outlet, prompt, False, EvidenceAudit)
                assert isinstance(audit, EvidenceAudit)
                checked_evidence(evidence, audit, count)
                checks = sorted(audit.checks, key=lambda c: c.finding)
                print(
                    stable(
                        {
                            "benchmark": model,
                            "case": outlet,
                            "verdicts": [c.verdict for c in checks],
                            "expected_supported": expected,
                            "correct": sum(
                                c.verdict == ("supported" if gold else "unsupported")
                                for c, gold in zip(checks, expected, strict=True)
                            ),
                            "uncertain": sum(c.verdict == "uncertain" for c in checks),
                        }
                    ),
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 -- isolate models, never print provider credentials
                print(
                    stable({"benchmark": model, "case": outlet, "error_type": type(exc).__name__}),
                    flush=True,
                )
                # No automatic retries; cost reservations remain consumed.


if __name__ == "__main__":
    main()
