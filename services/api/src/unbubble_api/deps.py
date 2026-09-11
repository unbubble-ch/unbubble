"""FastAPI dependencies."""

from collections.abc import Iterator
from typing import Annotated

import structlog
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from unbubble_core.config import Settings, get_settings
from unbubble_core.db import get_session_factory
from unbubble_core.enums import Language

log = structlog.get_logger(__name__)


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_language(
    lang: str | None = None,
    accept_language: Annotated[str | None, Header()] = None,
) -> Language:
    """Resolve the response language: explicit ``?lang=`` wins, then the header.

    Note this only decides which *synthesis* is served. It deliberately does
    not filter the feed: the default feed shows the whole country, which is the
    product thesis (docs/product.md 8.1).
    """
    candidate = lang or (accept_language or "").split(",")[0].strip()[:2].lower()
    try:
        return Language(candidate)
    except ValueError:
        if lang is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unsupported language {lang!r}. Supported: de, fr, it.",
            ) from None
        log.info("language.fallback", accept_language=accept_language, served=Language.DE.value)
        return Language.DE


DbSession = Annotated[Session, Depends(get_db)]
CurrentLanguage = Annotated[Language, Depends(get_language)]
AppSettings = Annotated[Settings, Depends(get_settings)]
