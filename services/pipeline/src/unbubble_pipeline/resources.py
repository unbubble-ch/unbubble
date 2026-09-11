"""Dagster resources: the shared clients assets receive by injection.

Everything an asset talks to across a process boundary arrives here, so a test
can hand the asset a stand-in and a run can swap a provider without touching
the asset body.

Outbound HTTP is the one exception, on purpose. `crawl.polite_client` already
is that seam and it carries what a bare client cannot -- robots.txt, per-host
crawl delays, the identified user agent and the refusal to resolve a private
address (docs/legal.md 2.1). A second, plainer HTTP resource beside it would be a
lawful-access rule with a hole in it, and the backfill scripts that also crawl
are not assets and could not receive it anyway.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from dagster import ConfigurableResource
from sqlalchemy.orm import Session

from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.llm.client import LlmClient
from unbubble_core.rerank import Reranker
from unbubble_core.vectors import VectorStore


class PostgresResource(ConfigurableResource[Any]):
    """Transactional session scope around an asset's database work."""

    @contextmanager
    def session(self) -> Iterator[Session]:
        with session_scope() as session:
            yield session


class LlmResource(ConfigurableResource[Any]):
    """litellm-backed gateway. Provider and model are config, never code."""

    def client(self) -> LlmClient:
        return LlmClient()


class VectorStoreResource(ConfigurableResource[Any]):
    """Qdrant access, the one store that holds no display data."""

    def store(self) -> VectorStore:
        return VectorStore(get_settings())


class RerankerResource(ConfigurableResource[Any]):
    """The cross-encoder that decides which candidate pairs are one event.

    A fresh instance per call because a `Reranker` counts the tokens it has
    spent, and that counter is what an asset reports. An asset wanting one
    whole number therefore takes one instance and keeps it for the run rather
    than asking twice.
    """

    def reranker(self) -> Reranker:
        return Reranker(get_settings())


RESOURCES = {
    "db": PostgresResource(),
    "llm": LlmResource(),
    "vector_store": VectorStoreResource(),
    "reranker": RerankerResource(),
}
