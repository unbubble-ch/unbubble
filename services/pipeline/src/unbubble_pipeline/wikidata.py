"""``python -m unbubble_pipeline.wikidata`` -- portraits and facts for the people
named on publisher pages.

Two different licences are in play and conflating them would be a real mistake.

**Wikidata statements are CC0.** Dates, roles, identifiers -- free to use, no
attribution required (though the source is credited anyway, because that is what
this product does with every external claim).

**Commons images are not CC0.** Each file carries its own licence, and the ones
that matter here are CC BY and CC BY-SA, which permit reuse *only with
attribution*: the author's name, the licence, and a link. So a portrait is only
accepted when its licence is on `ALLOWED_LICENCES`, and it is stored together
with the credit that must be rendered beside it. A picture whose licence we
cannot read is not shown -- there is no such thing as a portrait worth a
copyright complaint.

Share-alike applies to *derivative* works. Displaying a photograph next to our
own text is a collective work, not a derivative, so it does not relicense the
site -- but the attribution obligation is unconditional and the renderer honours
it.

**QIDs are hand-verified in the seeds and never matched by name.** Searching
Wikidata for "Urs Berger" returns a racing cyclist first; the Mobiliar chairman
is four results down. Auto-matching would have put a cyclist's face on a board
member, which is exactly the kind of confident, plausible, wrong that this
codebase keeps learning to distrust.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from unbubble_core.paths import find_repo_data_root

WIKIDATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "UnbubbleBot/1.0 (https://unbubble.ch; kontakt@souverana.ch)"

#: Licences whose conditions we can actually satisfy on a web page: public
#: domain, and the Creative Commons families that ask only for credit. Anything
#: else -- non-free, fair use, "permission granted for Wikipedia only" -- is
#: skipped rather than guessed at.
ALLOWED_LICENCES = ("cc0", "public domain", "cc by", "cc-by", "pd-")

LANGUAGES = ("de", "fr", "it")


def _cache_path() -> Path:
    return find_repo_data_root() / "seeds" / "sources" / "wikidata-people.json"


def _get(client: httpx.Client, url: str, params: dict[str, str]) -> dict[str, Any]:
    response = client.get(url, params={**params, "format": "json"})
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    return data


def _licence_ok(short_name: str) -> bool:
    lowered = short_name.lower()
    return any(token in lowered for token in ALLOWED_LICENCES)


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value).strip()


def portrait(client: httpx.Client, filename: str) -> dict[str, str] | None:
    """A Commons thumbnail with the credit its licence requires, or None."""
    data = _get(
        client,
        COMMONS,
        {
            "action": "query",
            "titles": f"File:{filename}",
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": "320",
        },
    )
    pages = list(data.get("query", {}).get("pages", {}).values())
    if not pages or "imageinfo" not in pages[0]:
        return None
    info = pages[0]["imageinfo"][0]
    meta = info.get("extmetadata", {})
    licence = _strip_html(str((meta.get("LicenseShortName") or {}).get("value", "")))
    if not _licence_ok(licence):
        print(f"    skipped image: licence {licence!r} is not one we can satisfy")
        return None
    return {
        "url": info["thumburl"],
        "licence": licence,
        "licence_url": str((meta.get("LicenseUrl") or {}).get("value", "")),
        "author": _strip_html(str((meta.get("Artist") or {}).get("value", ""))) or "unbekannt",
        "source": f"https://commons.wikimedia.org/wiki/File:{filename.replace(' ', '_')}",
    }


def fetch(qids: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, timeout=30.0, follow_redirects=True) as client:
        for qid in qids:
            data = _get(
                client,
                WIKIDATA,
                {
                    "action": "wbgetentities",
                    "ids": qid,
                    "props": "labels|descriptions|claims",
                    "languages": "|".join(LANGUAGES),
                },
            )
            entity = data.get("entities", {}).get(qid)
            if not entity or "missing" in entity:
                print(f"  {qid}: not found")
                continue

            record: dict[str, Any] = {
                "qid": qid,
                "label": {
                    code: entity["labels"][code]["value"]
                    for code in LANGUAGES
                    if code in entity.get("labels", {})
                },
                "description": {
                    code: entity["descriptions"][code]["value"]
                    for code in LANGUAGES
                    if code in entity.get("descriptions", {})
                },
                "url": f"https://www.wikidata.org/wiki/{qid}",
            }
            images = entity.get("claims", {}).get("P18", [])
            if images:
                filename = images[0]["mainsnak"]["datavalue"]["value"]
                found = portrait(client, filename)
                if found:
                    record["image"] = found
            out[qid] = record
            print(
                f"  {qid}: {record['label'].get('de', '?')}"
                f"{' + portrait' if 'image' in record else ''}"
            )
            # Wikimedia asks for courtesy on automated access, and this runs
            # by hand a handful of times.
            time.sleep(0.5)
    return out


def seeded_qids() -> list[str]:
    """Every `wikidata_qid` a human put in the seeds. Nothing is discovered."""
    owners = yaml.safe_load((find_repo_data_root() / "seeds" / "owners.yaml").read_text("utf-8"))
    qids = []
    for owner in owners:
        for person in owner.get("key_people") or []:
            qid = person.get("wikidata_qid")
            if qid:
                qids.append(qid)
    return qids


def main() -> int:
    qids = seeded_qids()
    if not qids:
        print("no wikidata_qid in seeds/owners.yaml; nothing to fetch")
        return 0
    print(f"fetching {len(qids)} people from Wikidata")
    records = fetch(qids)
    path = _cache_path()
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    with_image = sum(1 for r in records.values() if "image" in r)
    print(
        f"\nwrote {path.relative_to(find_repo_data_root())}: "
        f"{len(records)} people, {with_image} portraits"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
