"""``python -m unbubble_pipeline.wikidata_diff`` -- where Wikidata disagrees with us.

Deliberately a *report*, never an import.

Our own ownership facts come from Zefix, which is the commercial register, and
from the Art. 322 StGB Impressum, which every Swiss publisher is legally obliged
to keep current. Wikidata is community-edited and its coverage of Swiss media
companies is uneven -- it lists no entity at all for the Corriere del Ticino
foundation or the WOZ cooperative. Letting it overwrite a register value would
trade an authoritative source for a crowd-sourced one, which is the opposite of
what this product is for.

What it is genuinely good at is *noticing*. A house gets renamed, acquired,
merged; someone updates Wikidata within days; our seed sits unchanged for a year.
This command surfaces exactly that gap, so a human goes and checks the register.

It exits non-zero when something diverges, so it can run on a schedule and be
noticed rather than read.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from unbubble_core.config import get_settings
from unbubble_core.paths import find_repo_data_root

#: Comparisons worth making, and *how* to make each one. Anything not listed is
#: fetched for display (logos, descriptions) and never compared: a Wikidata
#: description is prose, and differing from ours is not news.
#:
#: The comparison method matters more than the field list. The first version
#: compared both fields as raw strings and reported eleven divergences out of
#: eleven -- every single one a false positive. A report that is wrong every time
#: is worse than no report, because it trains you to close it.
COMPARABLE = {
    # Our `url` is the *section* we ingest (srf.ch/news); Wikidata holds the
    # organisation's homepage (srf.ch). Comparing full URLs flagged all six
    # broadcasters and every http/https and trailing-slash difference besides.
    # The host is the part where a real change -- a rebrand, a new domain --
    # would actually show up.
    "official website": ("url", "host"),
    # Wikidata stores this as an entity id (Q693737), not a label, so a string
    # comparison could never match. Resolved to its label, then compared by
    # containment, because our value carries an annotation Wikidata does not
    # model: "Aktiengesellschaft (SIX-listed)" agrees with "Aktiengesellschaft".
    "legal form": ("legal_form", "contains"),
}


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _host(value: str) -> str:
    """The registrable host, without scheme, www or path."""
    stripped = re.sub(r"^https?://", "", value.strip().lower())
    return _norm(re.sub(r"^www\.", "", stripped).split("/")[0])


def _labels_for(qids: set[str]) -> dict[str, str]:
    """Resolve entity ids to German labels, so a legal form can be compared."""
    if not qids:
        return {}
    import httpx

    out: dict[str, str] = {}
    with httpx.Client(headers={"User-Agent": get_settings().user_agent}, timeout=30) as c:
        ids = sorted(qids)
        for start in range(0, len(ids), 50):
            response = c.get(
                "https://www.wikidata.org/w/api.php",
                params={
                    "action": "wbgetentities",
                    "ids": "|".join(ids[start : start + 50]),
                    "props": "labels",
                    "languages": "de",
                    "format": "json",
                },
            )
            response.raise_for_status()
            for qid, entity in response.json().get("entities", {}).items():
                label = entity.get("labels", {}).get("de", {}).get("value")
                if label:
                    out[qid] = label
    return out


def _load(name: str) -> Any:
    path = find_repo_data_root() / "seeds" / name
    return yaml.safe_load(path.read_text("utf-8"))


def _cache(name: str) -> dict[str, Any]:
    path: Path = find_repo_data_root() / "seeds" / "sources" / name
    if not path.exists():
        return {}
    loaded: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return loaded


def _agrees(method: str, ours: str, theirs: list[str], labels: dict[str, str]) -> bool:
    """Wikidata often holds several values; agreement with any of them is agreement."""
    for raw in theirs:
        value = labels.get(str(raw), str(raw))
        if method == "host" and _host(value) == _host(ours):
            return True
        if method == "contains" and _norm(value) and _norm(value) in _norm(ours):
            return True
        if method == "exact" and _norm(value) == _norm(ours):
            return True
    return False


def _compare(
    kind: str, rows: list[dict[str, Any]], cache: dict[str, Any], labels: dict[str, str]
) -> list[str]:
    findings: list[str] = []
    for row in rows:
        qid = row.get("wikidata_qid")
        if not qid:
            continue
        record = cache.get(qid)
        if record is None:
            findings.append(f"{kind} {row['slug']}: {qid} is seeded but absent from the cache")
            continue
        watched = record.get("watched", {})
        for label, (field, method) in COMPARABLE.items():
            ours = row.get(field)
            theirs = watched.get(label)
            if not ours or not theirs:
                continue
            if not _agrees(method, str(ours), theirs, labels):
                shown = [labels.get(str(v), str(v)) for v in theirs]
                findings.append(
                    f"{kind} {row['slug']}: {field} is {ours!r} here, "
                    f"Wikidata says {shown} ({record['url']})"
                )
    return findings


def _entity_values(caches: list[dict[str, Any]]) -> set[str]:
    """Every watched value that looks like an entity id and so needs resolving."""
    found: set[str] = set()
    for cache in caches:
        for record in cache.values():
            for values in record.get("watched", {}).values():
                found.update(v for v in values if re.fullmatch(r"Q\d+", str(v)))
    return found


def main() -> int:
    owners_cache = _cache("wikidata-owners.json")
    outlets_cache = _cache("wikidata-outlets.json")
    labels = _labels_for(_entity_values([owners_cache, outlets_cache]))

    findings = _compare("publisher", _load("owners.yaml"), owners_cache, labels)
    findings += _compare("outlet", _load("outlets.yaml"), outlets_cache, labels)

    if not findings:
        print("no divergence between the seeds and Wikidata")
        return 0

    print(f"{len(findings)} divergences — check the register before changing a seed:\n")
    for finding in findings:
        print(f"  - {finding}")
    print(
        "\nWikidata is the alarm, not the source. Confirm against Zefix or the "
        "outlet's Impressum before editing anything."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
