"""Outlet profiles: the transparency layer and the answer to "who are you to
call NZZ right-leaning" (answer: we do not, the study does)."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_api.coverage import outlet_read
from unbubble_api.deps import AppSettings, DbSession
from unbubble_core.models import Newsroom, Outlet
from unbubble_core.ratings import bucket_of
from unbubble_core.schemas import OutletDetail, OutletRead

router = APIRouter(prefix="/outlets", tags=["outlets"])


@router.get("", summary="All covered outlets")
def list_outlets(db: DbSession, settings: AppSettings) -> list[OutletRead]:
    stmt = (
        select(Outlet)
        .where(Outlet.active.is_(True))
        .options(
            selectinload(Outlet.ratings),
            selectinload(Outlet.newsroom).selectinload(Newsroom.owner),
        )
        .order_by(Outlet.name)
    )
    return [outlet_read(outlet, settings) for outlet in db.scalars(stmt)]


@router.get("/{slug}", summary="Outlet profile")
def get_outlet(slug: str, db: DbSession, settings: AppSettings) -> OutletDetail:
    outlet = db.scalar(
        select(Outlet)
        .where(Outlet.slug == slug)
        .options(
            selectinload(Outlet.ratings),
            selectinload(Outlet.newsroom).selectinload(Newsroom.owner),
        )
    )
    if outlet is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outlet not found")
    return OutletDetail.model_validate(outlet).model_copy(
        update={"lean": bucket_of(outlet, settings)}
    )
