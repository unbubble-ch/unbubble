"""`purge-orphans`: the publisher rows a dropped outlet leaves behind.

Database-backed, and skipped without Postgres, like the core package's
database tests. Every test runs inside a transaction that is rolled back.
"""

import uuid
from collections.abc import Iterator

import pytest
import yaml
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from unbubble_core.db import get_engine
from unbubble_core.enums import OwnershipType
from unbubble_core.models import Newsroom, Owner
from unbubble_core.seed.loader import seeds_dir
from unbubble_pipeline.ops import _drop_orphaned_publishers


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


def _publisher(session: Session, slug: str) -> tuple[Owner, Newsroom]:
    owner = Owner(
        id=uuid.uuid4(),
        slug=f"{slug}-owner",
        name=slug,
        ownership_type=OwnershipType.PRIVATE_COMPANY,
    )
    newsroom = Newsroom(id=uuid.uuid4(), slug=f"{slug}-newsroom", name=slug, owner=owner)
    session.add_all([owner, newsroom])
    session.flush()
    return owner, newsroom


def test_dry_run_names_the_owner_its_newsroom_would_orphan(session: Session) -> None:
    _publisher(session, f"dropped-{uuid.uuid4().hex[:8]}")

    dropped = _drop_orphaned_publishers(session, apply=False)

    assert any(label.startswith("newsroom dropped-") for label in dropped)
    assert any(label.startswith("owner dropped-") for label in dropped)


def test_apply_deletes_both_and_leaves_seeded_rows(session: Session) -> None:
    owner, newsroom = _publisher(session, f"dropped-{uuid.uuid4().hex[:8]}")
    seeded = {row["slug"] for row in yaml.safe_load((seeds_dir() / "owners.yaml").read_text())}
    present_before = seeded & set(session.scalars(select(Owner.slug)))

    _drop_orphaned_publishers(session, apply=True)

    assert session.get(Newsroom, newsroom.id) is None
    assert session.get(Owner, owner.id) is None
    assert present_before <= set(session.scalars(select(Owner.slug)))
