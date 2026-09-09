"""``python -m unbubble_pipeline.zefix_diff`` -- where the seeds disagree with
the Swiss commercial register.

Unlike :mod:`unbubble_pipeline.wikidata_diff`, Zefix is not a crowd-sourced
alarm -- it *is* the primary source CLAUDE.md 8.3 already names first
("Impressum for the newsroom, investor relations or the annual report for the
ownership"). So this checks the one register-backed fact every owner seed
asserts, `legal_form`, against the register itself, for every owner that
carries a `zefix_uid`.

That field is opt-in and hand-populated, the same discipline `wikidata_qid`
already follows: a UID is only added here once a human has looked at the
company and confirmed it is the right one, never guessed from a name search.
Company-name search returns near-misses too easily -- the Ringier company
tree alone contains "c c v freddy ringier" and three separate family
foundations beside the operating AG.

**What this can and cannot check.** The Zefix Public REST API
(zefix.admin.ch/ZefixPublicREST, registration via zefix@bj.admin.ch, Swagger
at .../swagger-ui/index.html) exposes `legalForm`, `address`, `purpose` and a
link to the cantonal excerpt -- register facts, machine-readable, official.
It does **not** expose registered persons or signature authority: those
still come only from the SHAB publication history or the cantonal excerpt
itself, neither of which is structured data, so `key_people` and
`controlled_by` stay a human-reads-the-register task, same as before this
script existed. Checking `legal_form` mechanically is still worth doing on
its own: it is the fact every `ownership_type` bucket is derived from, and it
is the one CLAUDE.md 8.3 flags as already having drifted once (Republik AG
was researched down to the wrong layer of its own structure).

For local use, missing `ZEFIX_API_USER` / `ZEFIX_API_PASSWORD` prints where to
get them and exits 0. The scheduled GitHub workflow has a separate credential
preflight that fails loudly, so a green automated run always means the register
was actually checked.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

import httpx
import yaml

from unbubble_core.paths import find_repo_data_root

BASE_URL = "https://www.zefix.admin.ch/ZefixPublicREST/api/v1"
USER_AGENT = "UnbubbleBot/1.0 (https://unbubble.ch; kontakt@souverana.ch)"


def _load(name: str) -> list[dict[str, Any]]:
    path = find_repo_data_root() / "seeds" / name
    loaded: list[dict[str, Any]] = yaml.safe_load(path.read_text("utf-8"))
    return loaded


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _agrees(ours: str, register_label: str) -> bool:
    """Containment, not equality: our field carries annotations the register
    does not model, e.g. "Aktiengesellschaft (kotiert an der SIX Swiss
    Exchange)" agrees with "Société anonyme" / "Corporation" once compared on
    a shared vocabulary of legal-form words rather than the whole string."""
    if not register_label:
        return False
    ours_normalized = _norm(ours)
    register_normalized = _norm(register_label)
    if register_normalized in ours_normalized:
        return True
    # Owner labels follow the newsroom's language, while the API comparison
    # deliberately reads Zefix's German label. Treat the official language
    # variants as the same legal form instead of reporting false drift.
    equivalents = (
        {"verein", "association", "associazione"},
        {"stiftung", "fondation", "fondazione"},
        {"genossenschaft", "societecooperative", "societacooperativa"},
        {"aktiengesellschaft", "societeanonyme", "societaanonima"},
    )
    return any(
        register_normalized in forms and any(form in ours_normalized for form in forms)
        for forms in equivalents
    )


def fetch(client: httpx.Client, uid: str) -> dict[str, Any] | None:
    response = client.get(f"{BASE_URL}/company/uid/{uid}")
    if response.status_code == 404:
        return None
    response.raise_for_status()
    results: list[dict[str, Any]] = response.json()
    return results[0] if results else None


def main() -> int:
    user, password = os.environ.get("ZEFIX_API_USER"), os.environ.get("ZEFIX_API_PASSWORD")
    if not user or not password:
        print(
            "ZEFIX_API_USER / ZEFIX_API_PASSWORD not set -- nothing checked.\n"
            "Register for free access at zefix@bj.admin.ch, then set both "
            "and re-run. See services/pipeline/src/unbubble_pipeline/zefix_diff.py "
            "for what this checks and why."
        )
        return 0

    owners = [row for row in _load("owners.yaml") if row.get("zefix_uid")]
    if not owners:
        print("no owner in seeds/owners.yaml carries a zefix_uid; nothing to check")
        return 0

    findings: list[str] = []
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(
        auth=(user, password), headers=headers, timeout=30.0, follow_redirects=True
    ) as client:
        for row in owners:
            uid = row["zefix_uid"]
            record = fetch(client, uid)
            if record is None:
                findings.append(f"{row['slug']}: {uid} returned no result from Zefix")
                continue
            if record.get("status") != "ACTIVE":
                findings.append(
                    f"{row['slug']}: Zefix marks {uid} as {record.get('status')}, "
                    f"not ACTIVE ({record.get('cantonalExcerptWeb')})"
                )
            register_form = ((record.get("legalForm") or {}).get("name") or {}).get("de", "")
            ours = row.get("legal_form") or ""
            if ours and register_form and not _agrees(ours, register_form):
                findings.append(
                    f"{row['slug']}: legal_form is {ours!r} here, Zefix says "
                    f"{register_form!r} ({record.get('cantonalExcerptWeb')})"
                )
            print(f"  {row['slug']}: {record.get('name')} -- {register_form or '?'}")

    if not findings:
        print("\nno divergence between the seeds and the commercial register")
        return 0

    print(f"\n{len(findings)} divergences -- check the register before changing a seed:\n")
    for finding in findings:
        print(f"  - {finding}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
