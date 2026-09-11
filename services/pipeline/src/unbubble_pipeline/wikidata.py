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
import urllib.parse
from pathlib import Path
from typing import Any

import httpx
import structlog
import yaml

from unbubble_core.config import get_settings
from unbubble_core.paths import find_repo_data_root

WIKIDATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"

#: Reference lookups are not article crawling, but they go out under the same
#: name as everything else: one honestly-identified agent, configured in one
#: place, is what makes the claim in docs/legal.md 2.1 checkable rather than a
#: promise repeated per module. Wikimedia's own policy wants a contact in it,
#: which `user_agent` carries as a URL.

log = structlog.get_logger(__name__)

#: Licences whose conditions we can actually satisfy on a web page: public
#: domain, and the Creative Commons families that ask only for credit. Anything
#: else -- non-free, fair use, "permission granted for Wikipedia only" -- is
#: skipped rather than guessed at.
ALLOWED_LICENCES = ("cc0", "public domain", "cc by", "cc-by", "pd-")

LANGUAGES = ("de", "fr", "it")

#: Wikidata's language-neutral label, used for names that are spelled the same
#: everywhere. Newer items -- especially the authority-control stubs imported
#: from GND -- carry only this and no per-language label, so a lookup restricted
#: to LANGUAGES reports them as unresolved when the name is right there.
ANY_LANGUAGE = "mul"


def seeds_sources() -> Path:
    return find_repo_data_root() / "seeds" / "sources"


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


def _any_label(record: dict[str, Any]) -> str:
    """A label in any of our languages. Le Temps and RTS have no German one."""
    labels = record.get("label", {})
    codes = (*LANGUAGES, ANY_LANGUAGE)
    return next((labels[code] for code in codes if code in labels), "?")


def fetch(qids: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    headers = {"User-Agent": get_settings().user_agent}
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
                    for code in (*LANGUAGES, ANY_LANGUAGE)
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
            print(f"  {qid}: {_any_label(record)}{' + portrait' if 'image' in record else ''}")
            # Wikimedia asks for courtesy on automated access, and this runs
            # by hand a handful of times.
            time.sleep(0.5)
    return out


#: Statements worth watching on an organisation. Not imported -- *diffed*.
#:
#: Our own values come from Zefix and the Art. 322 StGB Impressum, which are the
#: register and a legal obligation respectively. Wikidata is community-edited and
#: its coverage of Swiss media companies is uneven, so letting it overwrite a
#: register value would trade an authoritative source for a crowd-sourced one.
#: What it is genuinely good for is noticing that something changed: if Wikidata
#: says a company was renamed or acquired and our seed does not, that is a prompt
#: to go and check Zefix.
WATCHED = {
    "P1454": "legal form",
    "P127": "owned by",
    "P169": "chief executive",
    "P571": "inception",
    "P159": "headquarters",
    "P856": "official website",
}


def organisation(client: httpx.Client, qid: str) -> dict[str, Any] | None:
    """Label, description, logo and the watched statements, for one org."""
    data = _get(
        client,
        WIKIDATA,
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "labels|descriptions|claims|sitelinks",
            "languages": "|".join(LANGUAGES),
        },
    )
    entity = data.get("entities", {}).get(qid)
    if not entity or "missing" in entity:
        return None

    record: dict[str, Any] = {
        "qid": qid,
        "url": f"https://www.wikidata.org/wiki/{qid}",
        "label": {
            code: entity["labels"][code]["value"]
            for code in (*LANGUAGES, ANY_LANGUAGE)
            if code in entity.get("labels", {})
        },
        "description": {
            code: entity["descriptions"][code]["value"]
            for code in LANGUAGES
            if code in entity.get("descriptions", {})
        },
    }

    # P154 is the logo; same licence discipline as a portrait.
    logos = entity.get("claims", {}).get("P154", [])
    if logos:
        found = portrait(client, logos[0]["mainsnak"]["datavalue"]["value"])
        if found:
            record["logo"] = found

    record["summary"] = _summaries(client, entity.get("sitelinks", {}))

    watched: dict[str, list[str]] = {}
    for pid, name in WATCHED.items():
        values = []
        for claim in entity.get("claims", {}).get(pid, [])[:3]:
            value = claim["mainsnak"].get("datavalue", {}).get("value")
            if isinstance(value, dict):
                value = value.get("time") or value.get("id") or json.dumps(value)
            values.append(str(value))
        if values:
            watched[name] = values
    if watched:
        record["watched"] = watched
        # Resolved in place. The file is committed and read by a human when the
        # diff flags something; "Q72" tells that human nothing, "Zürich" tells
        # them whether the change matters.
        record["watched_labels"] = _resolve(client, watched)
    return record


def _summaries(client: httpx.Client, sitelinks: dict[str, Any]) -> dict[str, Any]:
    """The opening paragraph of the Wikipedia article, in each of our languages.

    Wikipedia text is CC BY-SA, exactly like a Commons photograph: reusable, and
    only with attribution and a link back. So each summary is stored with the
    article URL it came from and the page renders that credit -- the same rule
    the portraits follow, for the same reason.

    Only the intro, and plain text: the lead paragraph is a definition of the
    subject, which is what an outlet page needs, and taking more would drift
    from "a short description" towards republishing an encyclopaedia article.
    """
    out: dict[str, Any] = {}
    for code in LANGUAGES:
        link = sitelinks.get(f"{code}wiki")
        if not link:
            continue
        title = link["title"]
        try:
            data = _get(
                client,
                f"https://{code}.wikipedia.org/w/api.php",
                {
                    "action": "query",
                    "prop": "extracts",
                    "exintro": "1",
                    "explaintext": "1",
                    "redirects": "1",
                    "titles": title,
                },
            )
        except Exception as exc:  # noqa: BLE001  # a missing Wikipedia language edition is normal and logged
            # One language missing its article is normal -- WOZ and watson have
            # no Italian page -- and must not cost the other two.
            log.warning(
                "wikipedia.extract_failed", language=code, title=title, error=str(exc)[:120]
            )
            continue
        pages = list(data.get("query", {}).get("pages", {}).values())
        text = (pages[0].get("extract") or "").strip() if pages else ""
        if not text:
            continue
        # One paragraph. The intro can run to four on a big subject, and this is
        # a card on an outlet page, not an article.
        first = text.split("\n\n")[0].strip()
        slug = urllib.parse.quote(title.replace(" ", "_"))
        out[code] = {
            "text": first,
            "title": title,
            "url": f"https://{code}.wikipedia.org/wiki/{slug}",
        }
        time.sleep(0.2)
    return out


def _resolve(client: httpx.Client, watched: dict[str, list[str]]) -> dict[str, list[str]]:
    """The same watched values with any entity id replaced by its label."""
    ids = sorted({v for values in watched.values() for v in values if re.fullmatch(r"Q\d+", v)})
    if not ids:
        return {}
    labels: dict[str, str] = {}
    for start in range(0, len(ids), 50):
        data = _get(
            client,
            WIKIDATA,
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[start : start + 50]),
                "props": "labels",
                "languages": "de|fr|it|en",
            },
        )
        for qid, entity in data.get("entities", {}).items():
            names = entity.get("labels", {})
            for code in ("de", "fr", "it", "en"):
                if code in names:
                    labels[qid] = names[code]["value"]
                    break
    return {
        name: [labels.get(value, value) for value in values] for name, values in watched.items()
    }


def _seeds(name: str) -> list[dict[str, Any]]:
    loaded: list[dict[str, Any]] = yaml.safe_load(
        (find_repo_data_root() / "seeds" / name).read_text("utf-8")
    )
    return loaded


def seeded_qids() -> dict[str, list[str]]:
    """Every `wikidata_qid` a human put in the seeds, by kind.

    Nothing is discovered. Searching Wikidata by name returned a racing cyclist
    for a board member, a defunct 1861 French newspaper for Le Temps, a surname
    for Blick and a disambiguation page for another -- four confident, plausible,
    wrong answers in about twenty lookups. Every id here was checked by a human
    against the entity's own description.
    """
    owners = _seeds("owners.yaml")
    return {
        "people": [
            person["wikidata_qid"]
            for owner in owners
            for person in owner.get("key_people") or []
            if person.get("wikidata_qid")
        ],
        "owners": [o["wikidata_qid"] for o in owners if o.get("wikidata_qid")],
        "outlets": [o["wikidata_qid"] for o in _seeds("outlets.yaml") if o.get("wikidata_qid")],
    }


def fetch_organisations(qids: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with httpx.Client(
        headers={"User-Agent": get_settings().user_agent}, timeout=30.0, follow_redirects=True
    ) as c:
        for qid in qids:
            record = organisation(c, qid)
            if record is None:
                print(f"  {qid}: not found")
                continue
            out[qid] = record
            watched = len(record.get("watched", {}))
            print(
                f"  {qid}: {_any_label(record)}"
                f"{' + logo' if 'logo' in record else ''}  [{watched} watched]"
            )
            time.sleep(0.5)
    return out


def _write(name: str, records: dict[str, Any], noun: str, image_key: str) -> None:
    path = seeds_sources() / name
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    with_image = sum(1 for r in records.values() if image_key in r)
    print(f"  -> {path.name}: {len(records)} {noun}, {with_image} images\n")


def main() -> int:
    qids = seeded_qids()
    if not any(qids.values()):
        print("no wikidata_qid in the seeds; nothing to fetch")
        return 0

    print(f"people ({len(qids['people'])})")
    _write("wikidata-people.json", fetch(qids["people"]), "people", "image")

    print(f"publishers ({len(qids['owners'])})")
    _write("wikidata-owners.json", fetch_organisations(qids["owners"]), "publishers", "logo")

    print(f"outlets ({len(qids['outlets'])})")
    _write("wikidata-outlets.json", fetch_organisations(qids["outlets"]), "outlets", "logo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
