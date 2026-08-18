"""Outlet profiles: the transparency layer and the answer to "who are you to
call NZZ right-leaning" (answer: we do not, the study does)."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from perspekt_api.deps import DbSession
from perspekt_core.models import Newsroom, Outlet
from perspekt_core.schemas import OutletDetail, OutletRead

router = APIRouter(prefix="/outlets", tags=["outlets"])


@router.get("", summary="All covered outlets")
def list_outlets(db: DbSession) -> list[OutletRead]:
    stmt = (
        select(Outlet)
        .where(Outlet.active.is_(True))
        .options(
            selectinload(Outlet.ratings),
            selectinload(Outlet.newsroom).selectinload(Newsroom.owner),
        )
        .order_by(Outlet.name)
    )
    return [OutletRead.model_validate(outlet) for outlet in db.scalars(stmt)]


@router.get("/{slug}", summary="Outlet profile")
def get_outlet(slug: str, db: DbSession) -> OutletDetail:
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
    return OutletDetail.model_validate(outlet)
