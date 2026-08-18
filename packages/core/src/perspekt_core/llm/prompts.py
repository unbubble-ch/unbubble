"""Prompt files are versioned artefacts, not string literals in code.

``prompt_version`` on a synthesis row is the sha256 of the prompt file, so a
prompt change is always visible as a new version and never silently rewrites
past output.
"""

from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path

from perspekt_core.paths import find_repo_data_root

PROMPTS_DIR_ENV = "PERSPEKT_PROMPTS_DIR"


def _prompts_dir() -> Path:
    override = os.environ.get(PROMPTS_DIR_ENV)
    if override:
        return Path(override)
    return find_repo_data_root() / "prompts"


@lru_cache(maxsize=32)
def load_prompt(name: str) -> tuple[str, str]:
    """Return ``(template, sha256_prefix)`` for ``prompts/<name>.md``."""
    path = _prompts_dir() / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return text, digest


def render(template: str, **values: object) -> str:
    """Minimal ``{placeholder}`` substitution -- no template engine needed."""
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    return rendered
