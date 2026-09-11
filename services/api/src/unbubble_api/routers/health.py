"""Liveness and readiness. Monitored externally (CLAUDE.md 5)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from unbubble_api.deps import DbSession

router = APIRouter(tags=["meta"])


class Health(BaseModel):
    status: str
    database: str


@router.get("/health", summary="Health check")
def get_health(db: DbSession) -> Health:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:  # noqa: BLE001  # the whole point of a health probe is to report, not raise
        database = "unavailable"
    if database != "ok":
        # 503, not a 200 that says "degraded" in the body. An uptime monitor
        # reads the status code; a cheerful 200 over a dead database is a
        # health endpoint that hides the one thing it exists to show.
        raise HTTPException(status_code=503, detail={"status": "degraded", "database": database})
    return Health(status="ok", database=database)


@router.get("/ready", response_model=dict[str, str])
def get_readiness(db: DbSession) -> dict[str, str]:
    """Readiness: can this process serve *current* data right now.

    503 on any failure, with the reason. `/health` stays a cheap liveness probe;
    this is what the compose healthcheck and any uptime monitor should hit.
    """
    from unbubble_api.main import assert_ready

    try:
        return assert_ready(db)
    except Exception as exc:  # the whole point: turn any failure into a 503 with its reason
        raise HTTPException(status_code=503, detail=str(exc)) from exc
