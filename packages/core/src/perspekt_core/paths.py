"""Locating the repo's data directories from any entry point.

``prompts/`` and ``seeds/`` are data, not package resources: they sit at the
repo root in development and at ``/app`` inside the images. Both are found by
walking up from the current directory, with an env override for anything
unusual.
"""

import os
from pathlib import Path

_MARKERS = ("prompts", "seeds")


def find_repo_data_root(env_var: str | None = None) -> Path:
    """Return the directory containing ``prompts/`` and ``seeds/``."""
    if env_var:
        override = os.environ.get(env_var)
        if override:
            return Path(override)

    candidates = [Path.cwd(), Path(__file__).resolve()]
    for candidate in candidates:
        for directory in [candidate, *candidate.parents]:
            if all((directory / marker).is_dir() for marker in _MARKERS):
                return directory

    raise FileNotFoundError(
        "Could not locate the prompts/ and seeds/ directories. Set "
        "PERSPEKT_PROMPTS_DIR / PERSPEKT_SEEDS_DIR explicitly."
    )
