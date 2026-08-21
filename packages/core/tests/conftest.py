"""Shared fixtures.

Database-backed tests take the ``session`` fixture, which skips the test when
Postgres is not reachable. That keeps ``pytest`` useful on a laptop with
nothing running while CI, which does run Postgres, executes them for real.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from unbubble_core.db import get_engine, session_scope


def _database_available() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:  # absence is the answer here, not an error
        return False
    return True


@pytest.fixture(scope="session")
def database_available() -> bool:
    return _database_available()


@pytest.fixture
def session(database_available: bool) -> Iterator[Session]:
    if not database_available:
        pytest.skip("Postgres not reachable; run `make up` or set UNBUBBLE_DATABASE_URL")
    with session_scope() as db_session:
        yield db_session
