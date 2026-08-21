"""Liveness and readiness. Monitored externally (CLAUDE.md 5)."""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from unbubble_api.deps import DbSession

router = APIRouter(tags=["meta"])


class Health(BaseModel):
    status: str
    database: str


@router.get("/health", summary="Health check")
def health(db: DbSession) -> Health:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    return Health(status="ok" if database == "ok" else "degraded", database=database)
