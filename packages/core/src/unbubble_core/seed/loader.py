"""Idempotent loader for the YAML reference data in ``seeds/``.

Seeds are the system of record for owners, newsrooms, outlets, feeds and
ratings. Re-running the loader updates existing rows by slug and inserts new
ones; it never deletes, because an outlet row is referenced by every article
ever ingested from it.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import structlog
import yaml
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.enums import (
    RatingDimension,
)
from unbubble_core.models import Feed, Newsroom, Outlet, OutletRating, Owner
from unbubble_core.paths import find_repo_data_root
from unbubble_core.seed.schema import (
    FeedSeed,
    KeyPersonSeed,
    NewsroomSeed,
    OutletSeed,
    OwnerSeed,
    RatingSeed,
)

log = structlog.get_logger(__name__)

SEEDS_DIR_ENV = "UNBUBBLE_SEEDS_DIR"


def seeds_dir() -> Path:
    override = os.environ.get(SEEDS_DIR_ENV)
    if override:
        return Path(override)
    return find_repo_data_root() / "seeds"


def _load_rows[S: BaseModel](name: str, model: type[S]) -> list[S]:
    """Parse one seed file into typed rows, or fail naming the offending row.

    Validation happens here rather than at each use site so that a bad file is
    rejected before a single row is written. A half-applied seed run is worse
    than a refused one: the outlets that parsed are already in the database and
    the next run has no way to tell them from the ones that were always there.
    """
    path = seeds_dir() / name
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a YAML list")
    rows: list[S] = []
    problems: list[str] = []
    for index, raw in enumerate(data):
        try:
            rows.append(model.model_validate(raw))
        except ValidationError as error:
            identity = raw.get("slug", f"entry {index}") if isinstance(raw, dict) else index
            for detail in error.errors():
                where = ".".join(str(part) for part in detail["loc"])
                problems.append(f"  {name}: {identity}: {where}: {detail['msg']}")
    if problems:
        raise ValueError(f"{path} has invalid rows:\n" + "\n".join(problems))
    return rows


def _as_json(rows: list[Any] | None) -> list[dict[str, Any]] | None:
    """Seed models on their way into a jsonb column.

    ``exclude_none`` so an optional a researcher left blank -- an undisclosed
    share, a person with no Wikidata entry -- is absent from the stored document
    rather than present as null. The renderer distinguishes the two: a hatched
    bar segment says "not disclosed", and a null percent would draw a zero.
    """
    if rows is None:
        return None
    return [row.model_dump(exclude_none=True) for row in rows]


def load_seeds(session: Session, *, directory: Path | None = None) -> dict[str, int]:
    """Load owners, newsrooms and outlets. Returns per-entity upsert counts."""
    if directory is not None:
        os.environ[SEEDS_DIR_ENV] = str(directory)

    counts = {"owners": 0, "newsrooms": 0, "outlets": 0, "feeds": 0, "ratings": 0}

    owners_by_slug: dict[str, Owner] = {}
    for owner_row in _load_rows("owners.yaml", OwnerSeed):
        owner = session.scalar(select(Owner).where(Owner.slug == owner_row.slug))
        if owner is None:
            owner = Owner(slug=owner_row.slug)
            session.add(owner)
        owner.name = owner_row.name
        owner.legal_form = owner_row.legal_form
        owner.ownership_type = owner_row.ownership_type
        owner.for_profit = owner_row.for_profit
        owner.publicly_traded = owner_row.publicly_traded
        owner.controlled_by = owner_row.controlled_by
        owner.shareholders = _as_json(owner_row.shareholders)
        owner.key_people = _with_wikidata(owner_row.key_people)
        owner.ties = _as_json(owner_row.ties)
        owner.source_url = owner_row.source_url
        owner.notes_md = owner_row.notes_md
        owner.wikidata_qid = owner_row.wikidata_qid
        owner.logo = _wikidata_logo("wikidata-owners.json", owner_row.wikidata_qid)
        owners_by_slug[owner_row.slug] = owner
        counts["owners"] += 1
    session.flush()

    newsrooms_by_slug: dict[str, Newsroom] = {}
    for newsroom_row in _load_rows("newsrooms.yaml", NewsroomSeed):
        newsroom = session.scalar(select(Newsroom).where(Newsroom.slug == newsroom_row.slug))
        if newsroom is None:
            newsroom = Newsroom(slug=newsroom_row.slug)
            session.add(newsroom)
        newsroom.name = newsroom_row.name
        newsroom.notes_md = newsroom_row.notes_md
        newsroom.city = newsroom_row.city
        newsroom.editor_in_chief = newsroom_row.editor_in_chief
        newsroom.source_url = newsroom_row.source_url
        newsroom.owner = owners_by_slug[newsroom_row.owner]
        newsrooms_by_slug[newsroom_row.slug] = newsroom
        counts["newsrooms"] += 1
    session.flush()

    for outlet_row in _load_rows("outlets.yaml", OutletSeed):
        outlet = session.scalar(select(Outlet).where(Outlet.slug == outlet_row.slug))
        if outlet is None:
            outlet = Outlet(slug=outlet_row.slug)
            session.add(outlet)
        outlet.name = outlet_row.name
        outlet.url = outlet_row.url
        outlet.language = outlet_row.language
        outlet.region = outlet_row.region
        outlet.paywall_model = outlet_row.paywall_model
        outlet.cadence = outlet_row.cadence
        outlet.description_md = outlet_row.description_md
        outlet.newsroom = newsrooms_by_slug[outlet_row.newsroom]
        outlet.active = outlet_row.active
        outlet.favicon_url = outlet_row.favicon_url
        outlet.wikidata_qid = outlet_row.wikidata_qid
        # Imported, not diffed: neither figure exists in the register or an
        # Impressum, so there is no authoritative value to protect here.
        derived = _wikidata_record("wikidata-outlets.json", outlet_row.wikidata_qid)
        # Blick Romandie and watson Romandie share their German sibling's item,
        # which dates and seats the brand: shown on the French masthead,
        # "1959, Zürich" reads as a fact about a newsroom in Lausanne.
        own = outlet_row.wikidata_founding_facts
        outlet.founded_year = outlet_row.founded_year or (_year(derived) if own else None)
        outlet.headquarters = outlet_row.headquarters or (
            _first(derived, "headquarters") if own else None
        )
        outlet.logo = (derived or {}).get("logo")
        outlet.summary = (derived or {}).get("summary") or None
        outlet.quality_detail = _mqr_detail(outlet_row.ratings)
        session.flush()
        counts["outlets"] += 1

        counts["feeds"] += _sync_feeds(session, outlet, outlet_row.feeds)
        counts["ratings"] += _sync_ratings(session, outlet, outlet_row.ratings)

    log.info("seed.loaded", **counts)
    return counts


#: Column order in `seeds/sources/mqr-gesamtscores-nach-medienmarken.tsv`.
_MQR_COLUMNS = ("brand", "rank", "reporting", "overall", "perception", "d_reporting", "d_overall")


def _mqr_detail(ratings: list[RatingSeed]) -> dict[str, Any] | None:
    """Everything MQR published about this brand, read from the committed table.

    Keyed off the `measured_title` already recorded on the quality rating, so the
    dashboard and the star rating can never end up describing different rows --
    the same pairing the seed tests assert against the raw file.
    """
    title = next(
        (
            r.citation.measured_title
            for r in ratings
            if r.dimension is RatingDimension.QUALITY and r.scale == "mqr_0_100"
        ),
        None,
    )
    if not title:
        return None
    path = seeds_dir() / "sources" / "mqr-gesamtscores-nach-medienmarken.tsv"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} is missing but an outlet carries an MQR rating for {title!r}"
        )
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        fields = line.split("\t")
        if fields[0].strip() != title:
            continue
        if len(fields) < len(_MQR_COLUMNS):
            raise ValueError(
                f"MQR row for {title!r} has {len(fields)} fields, expected {len(_MQR_COLUMNS)}"
            )
        row = dict(zip(_MQR_COLUMNS, (f.strip() for f in fields[: len(_MQR_COLUMNS)]), strict=True))
        return {
            "measured_title": title,
            "rank": _as_int(row["rank"]),
            "reporting": _as_float(row["reporting"]),
            "overall": _as_float(row["overall"]),
            "perception": _as_float(row["perception"]),
            "change_reporting": _as_float(row["d_reporting"]),
            "change_overall": _as_float(row["d_overall"]),
        }
    raise ValueError(
        f"MQR table has no row for measured_title {title!r}; the seed and the table disagree"
    )


def _as_int(value: str | None) -> int:
    # A committed reference file with an unparsable number is a bad file.
    return int(str(value).strip())


def _as_float(value: str | None) -> float:
    return float(str(value).replace(",", ".").strip())


def _wikidata_record(filename: str, qid: str | None) -> dict[str, Any] | None:
    if not qid:
        return None
    path = seeds_dir() / "sources" / filename
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing but a seed row carries wikidata_qid {qid}")
    cache: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if qid not in cache:
        # Would otherwise blank the outlet's logo, founding year, HQ and summary
        # on the next seed run with nothing to show for it.
        raise KeyError(f"{qid} is seeded but absent from {path.name}; run `make people`")
    record: dict[str, Any] = cache[qid]
    return record


def _wikidata_logo(filename: str, qid: str | None) -> dict[str, Any] | None:
    record = _wikidata_record(filename, qid)
    return (record or {}).get("logo")


def _first(record: dict[str, Any] | None, key: str) -> str | None:
    """The first resolved label for a watched statement, if there is one."""
    values = ((record or {}).get("watched_labels") or {}).get(key) or []
    return str(values[0]) if values else None


def _year(record: dict[str, Any] | None) -> int | None:
    """Wikidata times look like "+1780-00-00T00:00:00Z"; we want 1780."""
    raw = _first(record, "inception")
    if not raw:
        return None
    match = re.search(r"(\d{4})", raw)
    return int(match.group(1)) if match else None


def _wikidata_cache() -> dict[str, Any]:
    """The committed Wikidata payload, or nothing if it has never been fetched.

    Committed rather than fetched at seed time on purpose. It is derived data,
    but it is derived data with a *licence* attached: a portrait's credit can
    change when someone re-uploads a file, and a change of licence must show up
    in a diff that a human reads rather than appearing silently on the site.
    `make people` refreshes it.
    """
    path = seeds_dir() / "sources" / "wikidata-people.json"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} is missing; every seeded person would lose portrait and licence"
        )
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def _with_wikidata(people: list[KeyPersonSeed] | None) -> list[dict[str, Any]] | None:
    """Merge the fetched portrait and description onto each seeded person.

    The seed stays authoritative for name and role -- those are our research and
    describe the person's relationship to *this* publisher, which Wikidata does
    not model. Wikidata contributes what it is good at: a portrait with its
    licence, and a one-line description in three languages.
    """
    if not people:
        return None
    cache = _wikidata_cache()
    merged = []
    for person in people:
        entry = person.model_dump(exclude_none=True)
        record = cache.get(str(person.wikidata_qid))
        if record:
            entry["wikidata_url"] = record.get("url")
            entry["description"] = record.get("description")
            if "image" in record:
                entry["image"] = record["image"]
        merged.append(entry)
    return merged


def _sync_feeds(session: Session, outlet: Outlet, rows: list[FeedSeed]) -> int:
    count = 0
    seen_urls: set[str] = set()
    for row in rows:
        feed = session.scalar(select(Feed).where(Feed.url == row.url))
        if feed is None:
            feed = Feed(url=row.url)
            session.add(feed)
        feed.outlet = outlet
        feed.kind = row.kind
        # `verified: false` marks a feed URL that has not been confirmed to
        # resolve *and* to be permitted by robots.txt. Unverified feeds are
        # seeded inactive, so an unattended run never depends on a guess.
        feed.active = row.should_poll
        feed.crawl_delay_seconds = row.crawl_delay_seconds
        feed.config = row.config
        seen_urls.add(row.url)
        count += 1

    # A feed removed from the seed file is retired, not deleted: articles still
    # reference it, but nothing polls it again.
    for stale in session.scalars(select(Feed).where(Feed.outlet_id == outlet.id)):
        if stale.url not in seen_urls and stale.active:
            stale.active = False
            stale.last_error = "retired: no longer present in seeds/outlets.yaml"
            log.info("seed.feed_retired", url=stale.url)
    return count


def _sync_ratings(session: Session, outlet: Outlet, rows: list[RatingSeed]) -> int:
    count = 0
    seen: set[tuple[RatingDimension, str, date]] = set()
    for row in rows:
        dimension = row.dimension
        valid_from = row.valid_from
        rating = session.scalar(
            select(OutletRating).where(
                OutletRating.outlet_id == outlet.id,
                OutletRating.dimension == dimension,
                OutletRating.scale == row.scale,
                OutletRating.valid_from == valid_from,
            )
        )
        if rating is None:
            rating = OutletRating(
                outlet=outlet, dimension=dimension, scale=row.scale, valid_from=valid_from
            )
            session.add(rating)
        # `value` or `side`, never both. A study measures a position and the side
        # is derived from it; unbubble's own classification states a side and no
        # number, because a number would be invented precision and would read as
        # a measurement in every query that touches this table (docs/product.md 1.3).
        if row.value is not None:
            rating.value = row.value
            rating.side = None
        else:
            rating.value = None
            rating.side = row.side
        rating.source_citation = {
            key: str(value) for key, value in row.citation.model_dump(exclude_none=True).items()
        }
        rating.valid_to = row.valid_to
        seen.add((dimension, row.scale, valid_from))
        count += 1

    # A rating removed from the seed file is deleted, not left behind.
    #
    # Unlike a feed -- which is retired rather than deleted because articles
    # reference it -- a rating is pure reference data with nothing pointing at
    # it. And a stale one is actively dangerous: switching the quality source
    # from the fög Jahrbuch to MQR left every outlet holding *both*, on two
    # different scales, so "the quality rating" became whichever row the query
    # happened to return first and the stars were a coin flip between 7.9/10
    # and 79/100.
    for stale in session.scalars(
        select(OutletRating).where(OutletRating.outlet_id == outlet.id)
    ).all():
        if (stale.dimension, stale.scale, stale.valid_from) not in seen:
            log.info(
                "seed.rating_removed",
                outlet=outlet.slug,
                dimension=stale.dimension.value,
                scale=stale.scale,
            )
            session.delete(stale)
    return count


def _as_date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))
