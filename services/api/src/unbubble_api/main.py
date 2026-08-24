"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import sentry_sdk
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from unbubble_api.routers import balance, health, home, outlets, publishers, stories
from unbubble_core.config import get_settings

log = structlog.get_logger(__name__)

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


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    log.info("api.startup", environment=settings.environment)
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(home.router)
    app.include_router(balance.router)
    app.include_router(stories.router)
    app.include_router(outlets.router)
    app.include_router(publishers.router)
    return app


app = create_app()
