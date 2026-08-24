"""Outlet profiles: the transparency layer and the answer to "who are you to
call NZZ right-leaning" (answer: we do not, the study does)."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_api.coverage import outlet_read
from unbubble_api.deps import AppSettings, DbSession
from unbubble_api.routers.publishers import publisher_detail
from unbubble_core.models import Newsroom, Outlet
from unbubble_core.ratings import band_of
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
    # The full publisher, not just the owner's name. "Who has power over this
    # title" is the question the page exists to answer, and answering it takes
    # the ownership structure, not a label -- and it is what the reader's
    # ownership filters will eventually traverse.
    publisher = publisher_detail(db, outlet.newsroom.owner, settings)
    return OutletDetail.model_validate(outlet).model_copy(
        update={
            "lean": band_of(outlet, settings),
            "publisher": publisher,
            "lean_left_max": settings.lean_left_max,
            "lean_moderate_left_max": settings.lean_moderate_left_max,
            "lean_moderate_right_min": settings.lean_moderate_right_min,
            "lean_right_min": settings.lean_right_min,
        }
    )
