"""Every explicit environment name Settings reads must be forwarded by compose.

`OPENAI_MODEL_NAME` was not, so containers resolved a different model from the
host for a full day (docs/ARCHITECTURE.md 5, Deployment). Pydantic's UNBUBBLE_-prefixed
fields are all optional tuning knobs and are not required here; the explicit
aliases are the ones that select a provider, a model or a database, and a
container that lacks one of those silently does something else.
"""

from pathlib import Path

import yaml
from pydantic import AliasChoices

from unbubble_core.config import Settings

COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"
DAGSTER = Path(__file__).resolve().parents[3] / "deploy/dagster/dagster.yaml"

PIPELINE_CONTROLS = {
    "UNBUBBLE_EXTRACT_BATCH_SIZE",
    "UNBUBBLE_HEADLINE_BATCH_SIZE",
    "UNBUBBLE_SYNTHESIS_BATCH_SIZE",
    "UNBUBBLE_LLM_CONCURRENCY",
    "UNBUBBLE_LLM_MIN_INTERVAL_SECONDS",
    "UNBUBBLE_LLM_RATE_LIMIT_BACKOFF_SECONDS",
    "UNBUBBLE_LLM_RATE_LIMIT_RETRIES",
    "UNBUBBLE_RERANKER_MIN_INTERVAL_SECONDS",
    "UNBUBBLE_RERANKER_RATE_LIMIT_BACKOFF_SECONDS",
    "UNBUBBLE_RERANKER_RATE_LIMIT_RETRIES",
    "UNBUBBLE_RERANK_BATCH",
    # The language-model checks' off switches: an outage switch the container
    # never receives is documented but cannot be thrown.
    "UNBUBBLE_DISCOVERY_EVENT_CHECK",
    "UNBUBBLE_TRACKING_ATTACHMENT_CHECK",
    "UNBUBBLE_CLASSIFY_KIND",
}


def _explicit_aliases() -> set[str]:
    names: set[str] = set()
    for field in Settings.model_fields.values():
        alias = field.validation_alias
        if isinstance(alias, AliasChoices):
            names.update(str(choice) for choice in alias.choices)
        elif isinstance(alias, str):
            names.add(alias)
    return names


def test_every_explicit_alias_is_forwarded_by_the_compose_anchor() -> None:
    compose = yaml.safe_load(COMPOSE.read_text())
    anchor = compose["x-python-env"]
    missing = sorted(_explicit_aliases() - set(anchor))
    assert not missing, f"add to x-python-env in docker-compose.yml: {missing}"


def test_public_api_does_not_receive_inference_or_publishing_secrets() -> None:
    compose = yaml.safe_load(COMPOSE.read_text())
    api_environment = set(compose["services"]["api"]["environment"])
    forbidden = {
        "UNBUBBLE_LLM_API_KEY",
        "OPENAI_API_KEY",
        "UNBUBBLE_LLM_FALLBACK_API_KEY",
        "UNBUBBLE_EMBEDDINGS_API_KEY",
        "UNBUBBLE_RERANKER_API_KEY",
        "UNBUBBLE_TELEGRAM_BOT_TOKEN",
    }
    assert api_environment.isdisjoint(forbidden)


def test_pipeline_cost_and_rate_controls_reach_dagster_run_containers() -> None:
    compose = yaml.safe_load(COMPOSE.read_text())
    anchor = set(compose["x-python-env"])
    launcher = set(yaml.safe_load(DAGSTER.read_text())["run_launcher"]["config"]["env_vars"])
    assert anchor >= PIPELINE_CONTROLS
    assert launcher >= PIPELINE_CONTROLS


def test_publication_requires_explicit_opt_in() -> None:
    assert Settings(_env_file=None).review_auto_publish is False
