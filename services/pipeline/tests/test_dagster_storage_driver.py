"""Dagster's run storage must reach Postgres through the driver it was built for.

`dagster-postgres` issues `NOTIFY run_events, :notify_id` on every run event.
psycopg2 interpolates the parameter on the client; psycopg 3 binds it on the
server, where `NOTIFY` takes no parameters. SQLAlchemy 2.1 resolves a bare
`postgresql://` to psycopg 3, and on 2026-10-03 that left the production daemon
launching no run for hours while every unit test passed, because none of them
touches Dagster's storage. This test issues the same statement through the
scheme `deploy/dagster/dagster.yaml` configures.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

DAGSTER_YAML = Path(__file__).resolve().parents[3] / "deploy" / "dagster" / "dagster.yaml"


def _storage_scheme() -> str:
    config: dict[str, Any] = yaml.safe_load(DAGSTER_YAML.read_text())
    return str(config["storage"]["postgres"]["postgres_db"].get("scheme", "postgresql"))


def test_the_configured_driver_accepts_dagsters_notify() -> None:
    from unbubble_core.db import get_engine

    url = get_engine().url.set(drivername=_storage_scheme())
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            connection.execute(text("NOTIFY run_events, :notify_id; "), {"notify_id": "probe"})
    except OperationalError:
        pytest.skip("Postgres not reachable; run `make up` or set UNBUBBLE_DATABASE_URL")
    finally:
        engine.dispose()
