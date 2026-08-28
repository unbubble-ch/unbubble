"""Every explicit environment name Settings reads must be forwarded by compose.

`OPENAI_MODEL_NAME` was not, so containers resolved a different model from the
host for a full day (CLAUDE.md 5, Deployment). Pydantic's UNBUBBLE_-prefixed
fields are all optional tuning knobs and are not required here; the explicit
aliases are the ones that select a provider, a model or a database, and a
container that lacks one of those silently does something else.
"""

from pathlib import Path

import yaml
from pydantic import AliasChoices

from unbubble_core.config import Settings

COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"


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
