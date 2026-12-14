"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import sentry_sdk
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from unbubble_api.caching import add_cache_headers
from unbubble_api.routers import (
    ai,
    archive,
    balance,
    health,
    home,
    methodology,
    outlets,
    publishers,
    sitemap,
    statistics,
    stories,
)
from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus
from unbubble_core.models import Outlet, OutletRating, Story

log = structlog.get_logger(__name__)

#: Everything the frontend reads sits under one version prefix. The alternative
#: -- renaming paths once there are consumers -- is a migration for every one of
#: them, so the prefix is cheap now and expensive later.
API_PREFIX = "/v1"

DESCRIPTION = """
Read API for unbubble.ch.

Serves stories, comparative syntheses and outlet metadata. It cannot serve
article full text: that lives in a separate table with no schema and no code
path into this service (see the project's two-store architecture).
""".strip()


def _operation_id(route: APIRoute) -> str:
    """Stable, readable operation ids -- these become the generated SDK's
    function names on the TypeScript side, so they must not churn."""
    return route.name


def _migration_head() -> str:
    """The newest Alembic revision the code knows about."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    import unbubble_core

    core_root = Path(unbubble_core.__file__).resolve().parents[2]
    cfg = Config(str(core_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(core_root / "migrations"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    if head is None:
        raise RuntimeError("no Alembic head found; the migrations directory is missing")
    return head


def assert_ready(session: Session) -> dict[str, str]:
    """Raise unless the API can actually serve current data.

    Checked at startup (so a misconfigured deployment refuses to boot) and by
    `/ready` (so an orchestrator can tell). Each clause is a way the API has been
    "up" while serving nothing: an unreachable database behind a lazy engine, a
    schema behind the code, an empty story table rendered as a blank front page
    with a 200, reference tables never seeded so every outlet reads as unrated.
    """
    session.execute(text("SELECT 1"))
    head = _migration_head()
    current = session.execute(text("select version_num from alembic_version")).scalar()
    if current != head:
        raise RuntimeError(f"database at migration {current!r}, code expects {head!r}")
    published = session.scalar(
        select(func.count()).select_from(Story).where(Story.status == StoryStatus.PUBLISHED)
    )
    if not published and get_settings().release_policy != "private_alpha":
        raise RuntimeError("zero published stories; the front page would be empty")
    outlets = session.scalar(
        select(func.count()).select_from(Outlet).where(Outlet.active.is_(True))
    )
    ratings = session.scalar(select(func.count()).select_from(OutletRating))
    if not outlets or not ratings:
        raise RuntimeError(f"reference data missing: {outlets} active outlets, {ratings} ratings")
    return {"database": "ok", "migration": head, "published_stories": str(published)}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # Refuse to start rather than start and 500: `make deploy` verifies the SHA,
    # and this verifies that the SHA can serve. A failure here is a failed deploy.
    with session_scope() as session:
        ready = assert_ready(session)
    log.info("api.startup", environment=settings.environment, git_sha=settings.git_sha, **ready)
    yield
    log.info("api.shutdown")


def create_app() -> FastAPI:
    settings = get_settings()

    if settings.sentry_dsn is not None:
        sentry_sdk.init(
            dsn=settings.sentry_dsn.get_secret_value(),
            environment=settings.environment,
            traces_sample_rate=0.1,
        )

    app = FastAPI(
        title="unbubble.ch API",
        description=DESCRIPTION,
        version="0.1.0",
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        docs_url="/docs" if settings.environment != "production" else None,
    )

    # Read by the caching middleware, which has no dependency-injection scope
    # of its own.
    app.state.settings = settings

    app.middleware("http")(add_cache_headers)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    # Liveness and readiness stay unversioned: they answer "is this process
    # serving" rather than "what does it serve", external monitoring points at
    # them by URL, and they must keep working across a future /v2.
    app.include_router(health.router)

    for router in (
        home.router,
        balance.router,
        methodology.router,
        ai.router,
        stories.router,
        archive.router,
        sitemap.router,
        outlets.router,
        publishers.router,
        statistics.router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    return app


app = create_app()
