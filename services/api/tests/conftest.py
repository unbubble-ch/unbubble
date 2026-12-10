"""Shared fixtures.

Database-backed tests take the ``session`` fixture, which skips the test when
Postgres is not reachable and rolls everything back afterwards, so a test can
load the seeds and publish stories without leaving them in the database the
next test reads.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from unbubble_core.db import get_engine


@pytest.fixture
def session() -> Iterator[Session]:
    try:
        connection = get_engine().connect()
        connection.execute(text("SELECT 1"))
        connection.rollback()
    except Exception:  # absence is the answer here, not an error
        pytest.skip("Postgres not reachable; run `make up` or set UNBUBBLE_DATABASE_URL")
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db_session
    finally:
        db_session.close()
        transaction.rollback()
        connection.close()
