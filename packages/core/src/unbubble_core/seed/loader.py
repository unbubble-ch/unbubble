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
from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.enums import (
    Cadence,
    FeedKind,
    Language,
    OwnershipType,
    PaywallModel,
    RatingDimension,
)
from unbubble_core.models import Feed, Newsroom, Outlet, OutletRating, Owner
from unbubble_core.paths import find_repo_data_root

log = structlog.get_logger(__name__)

SEEDS_DIR_ENV = "UNBUBBLE_SEEDS_DIR"


def seeds_dir() -> Path:
    override = os.environ.get(SEEDS_DIR_ENV)
    if override:
        return Path(override)
    return find_repo_data_root() / "seeds"


def _load_yaml(name: str) -> list[dict[str, Any]]:
    path = seeds_dir() / name
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a YAML list")
    return data


def load_seeds(session: Session, *, directory: Path | None = None) -> dict[str, int]:
    """Load owners, newsrooms and outlets. Returns per-entity upsert counts."""
    if directory is not None:
        os.environ[SEEDS_DIR_ENV] = str(directory)

    counts = {"owners": 0, "newsrooms": 0, "outlets": 0, "feeds": 0, "ratings": 0}

    owners_by_slug: dict[str, Owner] = {}
    for row in _load_yaml("owners.yaml"):
        owner = session.scalar(select(Owner).where(Owner.slug == row["slug"]))
        if owner is None:
            owner = Owner(slug=row["slug"])
            session.add(owner)
        owner.name = row["name"]
        owner.legal_form = row.get("legal_form")
        kind = row.get("ownership_type")
        owner.ownership_type = OwnershipType(kind) if kind else None
        owner.for_profit = row.get("for_profit")
        owner.publicly_traded = row.get("publicly_traded")
        owner.controlled_by = row.get("controlled_by")
        owner.shareholders = row.get("shareholders")
        owner.key_people = _with_wikidata(row.get("key_people"))
        owner.ties = row.get("ties")
        owner.source_url = row.get("source_url")
        owner.notes_md = row.get("notes_md")
        owner.wikidata_qid = row.get("wikidata_qid")
        owner.logo = _wikidata_logo("wikidata-owners.json", row.get("wikidata_qid"))
        owners_by_slug[row["slug"]] = owner
        counts["owners"] += 1
    session.flush()

    newsrooms_by_slug: dict[str, Newsroom] = {}
    for row in _load_yaml("newsrooms.yaml"):
        newsroom = session.scalar(select(Newsroom).where(Newsroom.slug == row["slug"]))
        if newsroom is None:
            newsroom = Newsroom(slug=row["slug"])
            session.add(newsroom)
        newsroom.name = row["name"]
        newsroom.notes_md = row.get("notes_md")
        newsroom.city = row.get("city")
        newsroom.editor_in_chief = row.get("editor_in_chief")
        newsroom.source_url = row.get("source_url")
        newsroom.owner = owners_by_slug[row["owner"]]
        newsrooms_by_slug[row["slug"]] = newsroom
        counts["newsrooms"] += 1
    session.flush()

    for row in _load_yaml("outlets.yaml"):
        outlet = session.scalar(select(Outlet).where(Outlet.slug == row["slug"]))
        if outlet is None:
            outlet = Outlet(slug=row["slug"])
            session.add(outlet)
        outlet.name = row["name"]
        outlet.url = row["url"]
        outlet.language = Language(row["language"])
        outlet.region = row.get("region")
        outlet.paywall_model = PaywallModel(row["paywall_model"])
        outlet.cadence = Cadence(row["cadence"])
        outlet.description_md = row.get("description_md")
        outlet.newsroom = newsrooms_by_slug[row["newsroom"]]
        outlet.active = bool(row["active"])
        outlet.favicon_url = row.get("favicon_url")
        outlet.wikidata_qid = row.get("wikidata_qid")
        # Imported, not diffed: neither figure exists in the register or an
        # Impressum, so there is no authoritative value to protect here.
        derived = _wikidata_record("wikidata-outlets.json", row.get("wikidata_qid"))
        outlet.founded_year = _year(derived)
        outlet.headquarters = _first(derived, "headquarters")
        outlet.logo = (derived or {}).get("logo")
        outlet.summary = (derived or {}).get("summary") or None
        outlet.quality_detail = _mqr_detail(row.get("ratings"))
        session.flush()
        counts["outlets"] += 1

        counts["feeds"] += _sync_feeds(session, outlet, row.get("feeds", []))
        counts["ratings"] += _sync_ratings(session, outlet, row.get("ratings", []))

    log.info("seed.loaded", **counts)
    return counts


#: Column order in `seeds/sources/mqr-gesamtscores-nach-medienmarken.tsv`.
_MQR_COLUMNS = ("brand", "rank", "reporting", "overall", "perception", "d_reporting", "d_overall")


def _mqr_detail(ratings: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """Everything MQR published about this brand, read from the committed table.

    Keyed off the `measured_title` already recorded on the quality rating, so the
    dashboard and the star rating can never end up describing different rows --
    the same pairing the seed tests assert against the raw file.
    """
    title = next(
        (
            (r.get("citation") or {}).get("measured_title")
            for r in ratings or []
            if r.get("dimension") == "quality" and r.get("scale") == "mqr_0_100"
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
            "rank": _as_int(row.get("rank")),
            "reporting": _as_float(row.get("reporting")),
            "overall": _as_float(row.get("overall")),
            "perception": _as_float(row.get("perception")),
            "change_reporting": _as_float(row.get("d_reporting")),
            "change_overall": _as_float(row.get("d_overall")),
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


def _with_wikidata(people: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """Merge the fetched portrait and description onto each seeded person.

    The seed stays authoritative for name and role -- those are our research and
    describe the person's relationship to *this* publisher, which Wikidata does
    not model. Wikidata contributes what it is good at: a portrait with its
    licence, and a one-line description in three languages.
    """
    if not people:
        return people
    cache = _wikidata_cache()
    merged = []
    for person in people:
        entry = dict(person)
        record = cache.get(str(person.get("wikidata_qid")))
        if record:
            entry["wikidata_url"] = record.get("url")
            entry["description"] = record.get("description")
            if "image" in record:
                entry["image"] = record["image"]
        merged.append(entry)
    return merged


def _sync_feeds(session: Session, outlet: Outlet, rows: list[dict[str, Any]]) -> int:
    count = 0
    seen_urls: set[str] = set()
    for row in rows:
        feed = session.scalar(select(Feed).where(Feed.url == row["url"]))
        if feed is None:
            feed = Feed(url=row["url"])
            session.add(feed)
        feed.outlet = outlet
        feed.kind = FeedKind(row.get("kind", "rss"))
        # `verified: false` marks a feed URL that has not been confirmed to
        # resolve *and* to be permitted by robots.txt. Unverified feeds are
        # seeded inactive, so an unattended run never depends on a guess.
        feed.active = bool(row.get("verified", False)) and row.get("active", True)
        feed.crawl_delay_seconds = float(row.get("crawl_delay_seconds", 2.0))
        feed.config = row.get("config")
        seen_urls.add(row["url"])
        count += 1

    # A feed removed from the seed file is retired, not deleted: articles still
    # reference it, but nothing polls it again.
    for stale in session.scalars(select(Feed).where(Feed.outlet_id == outlet.id)):
        if stale.url not in seen_urls and stale.active:
            stale.active = False
            stale.last_error = "retired: no longer present in seeds/outlets.yaml"
            log.info("seed.feed_retired", url=stale.url)
    return count


def _sync_ratings(session: Session, outlet: Outlet, rows: list[dict[str, Any]]) -> int:
    count = 0
    seen: set[tuple[RatingDimension, str, date]] = set()
    for row in rows:
        dimension = RatingDimension(row["dimension"])
        valid_from = _as_date(row["valid_from"])
        rating = session.scalar(
            select(OutletRating).where(
                OutletRating.outlet_id == outlet.id,
                OutletRating.dimension == dimension,
                OutletRating.scale == row["scale"],
                OutletRating.valid_from == valid_from,
            )
        )
        if rating is None:
            rating = OutletRating(
                outlet=outlet, dimension=dimension, scale=row["scale"], valid_from=valid_from
            )
            session.add(rating)
        # `value` or `side`, never both. A study measures a position and the side
        # is derived from it; unbubble's own classification states a side and no
        # number, because a number would be invented precision and would read as
        # a measurement in every query that touches this table (CLAUDE.md 1.3).
        if "value" in row and row["value"] is not None:
            rating.value = float(row["value"])
            rating.side = None
        else:
            rating.value = None
            rating.side = str(row["side"])
        rating.source_citation = {
            key: str(value) for key, value in row["citation"].items() if value is not None
        }
        rating.valid_to = _as_date(row["valid_to"]) if row.get("valid_to") else None
        seen.add((dimension, str(row["scale"]), valid_from))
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
