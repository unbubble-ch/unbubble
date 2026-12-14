"""Run containers get only the variables `dagster.yaml` names. That is a second
list beside the compose anchor, and it drifted: on 2026-08-28 the provider
exclusion, the review-triage switch and the sport-filter settings were all
forwarded to the long-lived containers and to none of the runs that actually
call the model. Every key the anchor forwards must be forwarded to runs too."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_run_launcher_forwards_every_anchor_variable() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    anchor = set(compose["x-python-env"])
    dagster_yaml = (ROOT / "deploy" / "dagster" / "dagster.yaml").read_text()
    block = re.search(r"    env_vars:\n((?:      - [A-Z0-9_]+\n)+)", dagster_yaml)
    assert block, "run_launcher.config.env_vars list not found"
    forwarded = set(re.findall(r"      - ([A-Z0-9_]+)", block.group(1)))
    missing = sorted(anchor - forwarded)
    assert not missing, f"dagster.yaml env_vars lacks anchor variables: {missing}"
