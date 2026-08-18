"""Dagster resources: the shared clients assets receive by injection."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from dagster import ConfigurableResource
from pydantic import PrivateAttr
from sqlalchemy.orm import Session

from perspekt_core.config import get_settings
from perspekt_core.db import session_scope
from perspekt_core.llm.client import LlmClient


class PostgresResource(ConfigurableResource[Any]):
    """Transactional session scope around an asset's database work."""

    @contextmanager
    def session(self) -> Iterator[Session]:
        with session_scope() as session:
            yield session


class HttpResource(ConfigurableResource[Any]):
    """Polite HTTP client: identified user agent, timeouts, redirect limits.

    perspekt identifies itself as PerspektBot with a contact URL and honours
    robots.txt and crawl delays. Lawful access is a hard requirement, not a
    nicety (CLAUDE.md 2.1).
    """

    _client: httpx.Client | None = PrivateAttr(default=None)

    @contextmanager
    def client(self) -> Iterator[httpx.Client]:
        settings = get_settings()
        with httpx.Client(
            headers={"User-Agent": settings.user_agent},
            timeout=settings.request_timeout_seconds,
            follow_redirects=True,
            max_redirects=5,
        ) as client:
            yield client


class LlmResource(ConfigurableResource[Any]):
    """litellm-backed gateway. Provider and model are config, never code."""

    def client(self) -> LlmClient:
        return LlmClient()


RESOURCES = {
    "db": PostgresResource(),
    "http": HttpResource(),
    "llm": LlmResource(),
}
