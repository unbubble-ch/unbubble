"""Shared fixtures for the pipeline tests.

Two jobs. The first is the stand-ins below: a session, a reranker and a vector
store existed in three, two and no test modules respectively, each a private
copy that drifted from the others, and none of them reusable by a test that
wanted to run an asset body. The second is `_no_developer_dotenv`, which is the
reason a test can trust what it reads out of `Settings`.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.rerank import RerankResult
from unbubble_core.vectors import ArticlePoint, Neighbour

#: `KEY=value` at the start of a line, which is all a dotenv file is.
_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _repo_dotenv_names() -> frozenset[str]:
    """Variable names the repository's own `.env` would put in the environment."""
    root = Path(__file__).resolve().parents[3]
    path = root / ".env"
    if not path.is_file():
        return frozenset()
    return frozenset(
        match.group(1)
        for match in (_ASSIGNMENT.match(line) for line in path.read_text("utf-8").splitlines())
        if match
    )


_DOTENV_NAMES = _repo_dotenv_names()


@pytest.fixture(autouse=True)
def _no_developer_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test must not be able to read the maintainer's credentials.

    `Settings(_env_file=None)` looks like isolation and is not. Importing
    litellm calls `load_dotenv()`, which copies the whole of `.env` into
    `os.environ` for the rest of the process -- and the environment outranks
    the dotenv setting, so from then on every "isolated" Settings carries a
    real bot token, a real chat id and a real API key. One test did read the
    maintainer's actual chat id and failed on it; the more dangerous shape is
    the one that passes on a laptop and fails in CI, or the reverse.

    Both halves are closed: the names are removed from the environment, and
    `load_dotenv` is neutralised so an import during the test cannot put them
    back.
    """
    for name in _DOTENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    try:
        import dotenv
    except ImportError:  # a dependency of litellm, not of us
        return
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *_args, **_kwargs: False)


@pytest.fixture
def settings() -> Callable[..., Settings]:
    """Settings built from the defaults and the overrides a test names.

    Every value is the committed default unless the test says otherwise, which
    is what makes an assertion about a threshold an assertion about production.
    """

    def build(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]

    return build


class FakeSession:
    """Enough of a SQLAlchemy Session for code that only issues statements.

    Deliberately dumb: it records what it was asked and hands back what the
    test queued, so a test asserts on the statement the code built rather than
    on what a database made of it. `scalar` running out of queued answers
    returns None, the same shape as a query that matched nothing.

    It doubles as the `db` resource, so one fake serves both a bare function
    and an asset body.
    """

    def __init__(
        self,
        *scalar_results: object,
        rows: list[Any] | None = None,
        scalars: list[Any] | None = None,
    ) -> None:
        self.scalar_results = list(scalar_results)
        #: What `execute()` yields -- result rows.
        self.rows = list(rows or [])
        #: What `scalars()` yields -- ORM objects.
        self.scalar_rows = list(scalars or [])
        #: Every statement seen, in order, whichever method took it.
        self.statements: list[Any] = []
        #: Only the statements passed to `execute()`, so a test can prove a
        #: write happened rather than merely a read.
        self.executed: list[Any] = []
        self.added: list[Any] = []
        self.deleted: list[Any] = []
        self.commits = 0
        self.flushes = 0

    def scalar(self, statement: Any = None) -> Any:
        self.statements.append(statement)
        return self.scalar_results.pop(0) if self.scalar_results else None

    def scalars(self, statement: Any = None) -> _Rows:
        self.statements.append(statement)
        return _Rows(self.scalar_rows)

    def execute(self, statement: Any = None, *_args: Any, **_kwargs: Any) -> _Rows:
        self.statements.append(statement)
        self.executed.append(statement)
        return _Rows(self.rows)

    def add(self, value: Any) -> None:
        self.added.append(value)

    def add_all(self, values: Any) -> None:
        self.added.extend(values)

    def delete(self, value: Any) -> None:
        self.deleted.append(value)

    def flush(self) -> None:
        self.flushes += 1

    def commit(self) -> None:
        self.commits += 1

    @contextmanager
    def session(self) -> Iterator[FakeSession]:
        """The `db` resource's interface, so an asset can take this directly."""
        yield self


class _Rows:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows
        #: What a bulk DELETE/UPDATE reports; the fake never deletes anything.
        self.rowcount = 0

    def all(self) -> list[Any]:
        return list(self._rows)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._rows)


@pytest.fixture
def fake_session() -> type[FakeSession]:
    """The stand-in itself, because call sites need different queued answers."""
    return FakeSession


class FakeReranker:
    """A cross-encoder that answers from a fixed score or a lookup table.

    The table form exists because a real cross-encoder is not symmetric and the
    disagreement can be total -- 0.025 one way and 0.983 the other on two
    unrelated fires -- which is the behaviour the min-of-directions rule is
    tested against.

    Records its calls, so a test can prove the pair cache prevented one, and
    doubles as the `reranker` resource.
    """

    model = "fake-reranker"
    parallel = 1
    cost_usd = 0.0

    def __init__(
        self,
        value: float = 0.9,
        *,
        table: dict[tuple[str, str], float] | None = None,
        healthy: bool = True,
    ) -> None:
        self.value = value
        self.table = table
        self.healthy = healthy
        self.total_tokens = 0
        self.calls: list[tuple[str, list[str]]] = []

    @property
    def requests(self) -> int:
        return len(self.calls)

    @property
    def documents(self) -> int:
        return sum(len(docs) for _, docs in self.calls)

    def score(
        self, query: str, candidates: list[str], relation: str = "same_event"
    ) -> list[RerankResult]:
        self.calls.append((query, candidates))
        return [
            RerankResult(
                index=i,
                score=self.table[(query, text)] if self.table is not None else self.value,
            )
            for i, text in enumerate(candidates)
        ]

    def health(self) -> bool:
        return self.healthy

    def reranker(self) -> FakeReranker:
        """The `reranker` resource's interface."""
        return self


@pytest.fixture
def fake_reranker() -> type[FakeReranker]:
    return FakeReranker


class FakePoint:
    """What Qdrant's client returns from `retrieve`."""

    def __init__(self, point_id: uuid.UUID, vector: list[float] | None = None) -> None:
        self.id = str(point_id)
        self.vector = vector


class FakeQdrantClient:
    def __init__(self, store: FakeVectorStore) -> None:
        self._store = store

    def retrieve(
        self,
        collection_name: str,
        ids: list[str],
        with_payload: bool = True,
        with_vectors: bool = False,
    ) -> list[FakePoint]:
        found = []
        for raw in ids:
            key = uuid.UUID(raw)
            if key not in self._store.vectors:
                continue
            found.append(FakePoint(key, self._store.vectors[key] if with_vectors else None))
        return found


class FakeVectorStore:
    """A Qdrant stand-in holding the vectors a test declares.

    The point payload is checked nowhere here on purpose: that rule belongs to
    the real ``VectorStore`` and is tested against it. What this fake is for is
    letting an asset body run at all.

    Doubles as the `vector_store` resource.
    """

    collection = "fake"

    def __init__(
        self,
        vectors: dict[uuid.UUID, list[float]] | None = None,
        neighbours: list[Neighbour] | None = None,
    ) -> None:
        self.vectors = dict(vectors or {})
        self._neighbours = list(neighbours or [])
        self.upserted: list[ArticlePoint] = []
        self.ensured = 0
        self.client = FakeQdrantClient(self)

    def ensure_collection(self, *, recreate: bool = False) -> None:
        self.ensured += 1

    def upsert(self, points: list[ArticlePoint]) -> int:
        self.upserted.extend(points)
        for point in points:
            self.vectors[point.article_id] = point.vector
        return len(points)

    def vector_of(self, article_id: uuid.UUID) -> list[float] | None:
        return self.vectors.get(article_id)

    def neighbours(
        self,
        vector: list[float],
        *,
        limit: int = 30,
        since: datetime | None = None,
        exclude_article_id: uuid.UUID | None = None,
        score_threshold: float | None = None,
    ) -> list[Neighbour]:
        found = [
            hit
            for hit in self._neighbours
            if hit.article_id != exclude_article_id
            and (score_threshold is None or hit.score >= score_threshold)
        ]
        return found[:limit]

    def count(self) -> int:
        return len(self.vectors)

    def store(self) -> FakeVectorStore:
        """The `vector_store` resource's interface."""
        return self


@pytest.fixture
def fake_vector_store() -> type[FakeVectorStore]:
    return FakeVectorStore


@pytest.fixture
def pg_session() -> Iterator[Any]:
    """A real Postgres session whose every write is rolled back afterwards.

    For code whose correctness lives in the SQL itself -- constraint conflicts,
    cascades -- where a stand-in could only confirm the statement was issued.
    Skipped when Postgres is not reachable, as the core suite's `session` is;
    CI runs one. The outer transaction is never committed, so a developer's
    database, often a copy of production, comes out as it went in.
    """
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    from unbubble_core.db import get_engine

    try:
        connection = get_engine().connect()
        connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("Postgres not reachable; run `make up` or set UNBUBBLE_DATABASE_URL")
    connection.rollback()  # the probe autobegan; the test's transaction starts clean
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def neighbour(
    article_id: uuid.UUID,
    score: float,
    *,
    outlet_id: uuid.UUID | None = None,
    language: Language = Language.DE,
) -> Neighbour:
    """A retrieval hit, for tests that care only about who and how close."""
    return Neighbour(
        article_id=article_id,
        outlet_id=outlet_id or uuid.uuid4(),
        language=language,
        score=score,
    )
