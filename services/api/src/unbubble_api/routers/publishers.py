"""Publisher profiles: who owns the newsrooms, and what else they own.

The outlet profile answers "who are you to call NZZ right-leaning"
(docs/product.md 8.3). This page answers a different question the product cares about just as
much: Swiss media is heavily concentrated, the same article is syndicated across
many mastheads, and surfacing that is itself a media-literacy feature
(docs/product.md 1.2). A reader who can see that four of the eleven titles we track
answer to private companies, and which ones, is better equipped than one who
only sees a lean badge.
"""

from typing import Any

import structlog
from fastapi import APIRouter
from sqlalchemy import Select, select
from sqlalchemy.orm import selectinload

from unbubble_api.deps import AppSettings, DbSession
from unbubble_api.errors import NOT_FOUND, not_found
from unbubble_api.mappers import outlet_read
from unbubble_core.models import Newsroom, Outlet, Owner
from unbubble_core.schemas import PublisherDetail, PublisherNewsroom

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/publishers", tags=["publishers"])


def publisher_detail(db: DbSession, owner: Owner, settings: AppSettings) -> PublisherDetail:
    """Public entry point, used by the outlet page to render the ownership chain."""
    return _detail(owner, settings, _names(db))


def _detail(
    owner: Owner, settings: AppSettings, names: dict[str, str] | None = None
) -> PublisherDetail:
    """One publisher, with tie slugs resolved to names.

    A tie is stored as the other owner's slug, because a slug is the stable key
    and a display name is not. But the page was rendering "ch-media" at a reader,
    which is a database identifier wearing a label's clothes, so the name is
    attached here where the lookup is one query rather than in the browser where
    it would be another round trip.
    """
    return PublisherDetail(
        id=owner.id,
        name=owner.name,
        slug=owner.slug,
        legal_form=owner.legal_form,
        ownership_type=owner.ownership_type,
        for_profit=owner.for_profit,
        publicly_traded=owner.publicly_traded,
        controlled_by=owner.controlled_by,
        logo=owner.logo,
        shareholders=owner.shareholders or [],
        key_people=owner.key_people or [],
        ties=[{**tie, "name": _tie_name(names, tie)} for tie in owner.ties or []],
        source_url=owner.source_url,
        notes_md=owner.notes_md,
        newsrooms=[
            PublisherNewsroom(
                id=newsroom.id,
                name=newsroom.name,
                slug=newsroom.slug,
                # Only outlets we actually track. A publisher owns far more than
                # unbubble covers, and listing titles we do not ingest would
                # promise coverage that does not exist.
                outlets=[
                    outlet_read(outlet, settings)
                    for outlet in sorted(newsroom.outlets, key=lambda o: o.name)
                    if outlet.active
                ],
            )
            for newsroom in sorted(owner.newsrooms, key=lambda n: n.name)
        ],
    )


def _loaded() -> Select[tuple[Owner]]:
    """The eager-load chain every publisher query needs.

    Owner -> newsrooms -> outlets -> ratings, in one statement: a profile page
    renders every masthead with its lean and quality badges, and lazy-loading
    that is a query per outlet.
    """
    return (
        select(Owner)
        .options(
            selectinload(Owner.newsrooms)
            .selectinload(Newsroom.outlets)
            .selectinload(Outlet.ratings),
            selectinload(Owner.newsrooms)
            .selectinload(Newsroom.outlets)
            .selectinload(Outlet.newsroom),
        )
        .order_by(Owner.name)
    )


def _names(db: DbSession) -> dict[str, str]:
    # A loop, because ruff wants dict() here and mypy rejects dict() over a
    # Sequence[Row]; the same standoff as in stage2.
    names: dict[str, str] = {}
    for slug, name in db.execute(select(Owner.slug, Owner.name)).all():
        names[slug] = name
    return names


@router.get("", summary="All publishers we track")
def list_publishers(db: DbSession, settings: AppSettings) -> list[PublisherDetail]:
    names = _names(db)
    owners = db.scalars(_loaded()).unique()
    return [_detail(owner, settings, names) for owner in owners]


@router.get("/{slug}", summary="Publisher profile", responses=NOT_FOUND)
def get_publisher(slug: str, db: DbSession, settings: AppSettings) -> PublisherDetail:
    owner = db.scalar(_loaded().where(Owner.slug == slug))
    if owner is None:
        raise not_found("publisher")
    return _detail(owner, settings, _names(db))


def _tie_name(names: dict[str, str] | None, tie: dict[str, Any]) -> Any:
    """The publisher's display name, or -- loudly -- its slug.

    A dangling `publisher` slug in `owner.ties` is a data bug; the slug is still
    rendered so the page stays whole, but never quietly.
    """
    slug = str(tie.get("publisher"))
    name = (names or {}).get(slug)
    if name is None:
        log.warning("publisher.tie_unresolved", slug=slug)
        return tie.get("publisher")
    return name
