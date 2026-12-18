"""Check an Umami version against the statistics page before it ships.

docs/analytics.md ("How the numbers were checked") asks for this before every
Umami upgrade: the statistics page trusts numbers that Umami computes, and a
release can change a route, a filter syntax or a counting rule without
anything in this repository changing.

It seeds a throwaway Umami with visitors whose every step is known, reads them
back through `unbubble_pipeline.umami.Umami` (the client `reader_stats` uses),
and compares 21 figures with the seed. Two runs, each on its own database:

- fresh: the target version, seeded and read;
- upgrade: the version production runs now, seeded, then replaced by the
  target on the same database, so the target's migrations run over real rows,
  then read.

Only Docker is needed; nothing touches the local stack or production. Exits
non-zero when any figure differs, or when a run cannot complete.

    make umami-check TO=3.6.0
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from unbubble_pipeline.reader_stats import FUNNEL, FUNNEL_WINDOW_MINUTES
from unbubble_pipeline.umami import Umami

COMPOSE_FILE = Path(__file__).resolve().parents[4] / "docker-compose.yml"
UMAMI_IMAGE = "ghcr.io/umami-software/umami"
POSTGRES_IMAGE = "postgres:17-alpine"
#: A fresh Umami's administrator, which exists only in the throwaway database.
ADMIN = ("admin", "umami")
#: A browser user agent: Umami drops events from anything it takes for a bot.
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
VISITORS = 60
OUTLETS = {  # slug -> (language, zone)
    "nzz": ("de", "right"),
    "tagi": ("de", "centre"),
    "letemps": ("fr", "centre"),
    "rsi": ("it", "centre"),
    "woz": ("de", "left"),
    "watson": ("de", "left"),
}
SITE_LANGUAGES = ("de", "fr", "it")


def production_version() -> str:
    """The Umami tag docker-compose.yml pins, which is what production runs."""
    match = re.search(rf"image: {re.escape(UMAMI_IMAGE)}:(\S+)", COMPOSE_FILE.read_text())
    if not match:
        raise SystemExit(f"no {UMAMI_IMAGE} image in {COMPOSE_FILE}")
    return match.group(1)


# --- a throwaway Umami -------------------------------------------------------


def _docker(*args: str) -> str:
    result = subprocess.run(  # noqa: S603  # fixed argv, no shell
        ["docker", *args],  # noqa: S607  # docker from PATH, as every make target uses it
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@dataclass
class Sandbox:
    """A Postgres and an Umami on their own Docker network, removed on exit."""

    tag: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    started: list[str] = field(default_factory=list)

    @property
    def network(self) -> str:
        return f"umami-check-{self.tag}"

    @property
    def database(self) -> str:
        return f"umami-check-pg-{self.tag}"

    @property
    def app(self) -> str:
        return f"umami-check-app-{self.tag}"

    def __enter__(self) -> Sandbox:
        _docker("network", "create", self.network)
        _docker(
            "run", "-d", "--name", self.database, "--network", self.network,
            "-e", "POSTGRES_USER=umami", "-e", "POSTGRES_PASSWORD=umami",
            "-e", "POSTGRES_DB=umami", POSTGRES_IMAGE,
        )  # fmt: skip
        self.started.append(self.database)
        deadline = time.monotonic() + 60
        while subprocess.run(  # noqa: S603  # fixed argv, no shell
            ["docker", "exec", self.database, "pg_isready", "-U", "umami"],  # noqa: S607
            capture_output=True,
            check=False,
        ).returncode:
            if time.monotonic() > deadline:
                raise RuntimeError("Postgres did not become ready within 60 s")
            time.sleep(1)
        return self

    def start_umami(self, version: str) -> str:
        """Start (or replace) Umami at `version`; return its base URL once healthy."""
        if self.app in self.started:
            _docker("rm", "-f", self.app)
            self.started.remove(self.app)
        _docker(
            "run", "-d", "--name", self.app, "--network", self.network,
            "-p", "127.0.0.1::3000",
            "-e", f"DATABASE_URL=postgresql://umami:umami@{self.database}:5432/umami",
            "-e", "APP_SECRET=umami-check", "-e", "DISABLE_TELEMETRY=1",
            f"{UMAMI_IMAGE}:{version}",
        )  # fmt: skip
        self.started.append(self.app)
        base = "http://" + _docker("port", self.app, "3000/tcp").splitlines()[0]
        # Migrations run before the server listens, so a large upgrade is slow.
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base}/api/heartbeat", timeout=5).is_success:
                    return base
            except httpx.TransportError:
                pass
            time.sleep(2)
        raise RuntimeError(
            f"Umami {version} did not answer within 300 s:\n"
            + _docker("logs", "--tail", "40", self.app)
        )

    def __exit__(self, *_: object) -> None:
        for name in reversed(self.started):
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)  # noqa: S603, S607
        subprocess.run(  # noqa: S603  # fixed argv, no shell
            ["docker", "network", "rm", self.network],  # noqa: S607
            capture_output=True,
            check=False,
        )


# --- the seed and what it must read back as -----------------------------------


@dataclass
class Seed:
    website_id: str
    start_ms: int
    end_ms: int
    expected: dict[str, Any]


def _admin_client(base: str) -> httpx.Client:
    client = httpx.Client(base_url=base, timeout=30)
    login = client.post("/api/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]})
    login.raise_for_status()
    client.headers["Authorization"] = f"Bearer {login.json()['token']}"
    return client


def seed(base: str) -> Seed:
    """Send a known set of visits, and compute every figure they must produce."""
    admin = _admin_client(base)
    try:
        created = admin.post("/api/websites", json={"name": "check", "domain": "unbubble.ch"})
        created.raise_for_status()
        website_id = created.json()["id"]
    finally:
        admin.close()

    def send(
        ip: str, url: str, name: str | None = None, data: dict[str, Any] | None = None
    ) -> None:
        payload: dict[str, Any] = {
            "website": website_id, "hostname": "unbubble.ch", "url": url, "title": "check",
            "language": "de-CH", "screen": "1920x1080", "referrer": "",
        }  # fmt: skip
        if name:
            payload["name"] = name
        if data:
            payload["data"] = data
        # Every visitor shares one user agent and differs only by address, as
        # behind Caddy, so a change in how Umami picks the client IP shows up
        # as collapsed visitors.
        response = httpx.post(
            f"{base}/api/send",
            json={"type": "event", "payload": payload},
            headers={"User-Agent": USER_AGENT, "X-Forwarded-For": ip},
            timeout=30,
        )
        response.raise_for_status()
        if "beep" in response.json():
            raise RuntimeError(f"Umami dropped a seeded event as a bot: {response.text}")

    # Fixed, so a failure reproduces with the same visitors.
    rng = random.Random(7)  # noqa: S311  # test data, not a secret
    start_ms = int(time.time() * 1000) - 60_000
    steps = [event for _, event in FUNNEL]
    reached: Counter[int] = Counter()
    by_language: Counter[str] = Counter()
    clicks: Counter[str] = Counter()
    clicks_by_zone: Counter[str] = Counter()
    crossing: Counter[str] = Counter()
    readers_out: set[str] = set()
    readers: defaultdict[str, set[str]] = defaultdict(set)
    site_languages: defaultdict[str, Counter[str]] = defaultdict(Counter)

    for visitor in range(VISITORS):
        ip = f"203.0.113.{visitor + 1}"
        site_lang = rng.choice(SITE_LANGUAGES)
        depth = rng.choice([0, 1, 2, 3, 4, 4])  # funnel steps this visitor completes
        send(ip, f"/{site_lang}/")
        by_language[site_lang] += 1
        for step in range(min(depth, 3)):
            send(ip, f"/{site_lang}/", steps[step], {"section": "top"} if step == 0 else None)
            reached[step] += 1
        if depth < 4:
            continue
        reached[3] += 1
        outlet = rng.choice(list(OUTLETS))
        outlet_lang, zone = OUTLETS[outlet]
        cross = outlet_lang != site_lang
        for _ in range(rng.choice([1, 1, 2])):  # some readers click the same outlet twice
            send(ip, f"/{site_lang}/story/check", "outbound", {
                "outlet": outlet, "outlet_lang": outlet_lang, "article_lang": outlet_lang,
                "site_lang": site_lang, "cross_language": cross, "zone": zone,
                "placement": "source-list", "paywalled": False,
            })  # fmt: skip
            clicks[outlet] += 1
            clicks_by_zone[zone] += 1
            crossing[str(cross).lower()] += 1
            site_languages[outlet][site_lang] += 1
        readers_out.add(ip)
        readers[outlet].add(ip)

    expected: dict[str, Any] = {
        "stats": {"pageviews": VISITORS, "visitors": VISITORS, "visits": VISITORS},
        **{f"visitors_{lang}": by_language[lang] for lang in SITE_LANGUAGES},
        "funnel": [reached[step] for step in range(len(steps))],
        "clicks_by_outlet": dict(clicks),
        "clicks_by_zone": dict(clicks_by_zone),
        "cross_language": dict(crossing),
        "readers_out": len(readers_out),
        **{f"readers_{slug}": len(readers[slug]) for slug in OUTLETS},
        **{f"site_lang_{slug}": dict(site_languages[slug]) for slug in OUTLETS},
    }
    # Umami attributes events to the second they arrive; leave room on both sides.
    return Seed(website_id, start_ms, int(time.time() * 1000) + 60_000, expected)


def read(base: str, s: Seed) -> dict[str, Any]:
    """The same figures, as the statistics asset's client reads them."""
    umami = Umami(base, s.website_id, ADMIN[0], SecretStr(ADMIN[1]))
    a, b = s.start_ms, s.end_ms
    with umami:
        got: dict[str, Any] = {
            "stats": umami.stats(a, b),
            **{
                f"visitors_{lang}": umami.stats(a, b, path_regex=f"^/{lang}(/|$)")["visitors"]
                for lang in SITE_LANGUAGES
            },
            "funnel": umami.funnel(a, b, [event for _, event in FUNNEL], FUNNEL_WINDOW_MINUTES),
            "clicks_by_outlet": umami.values(a, b, "outbound", "outlet"),
            "clicks_by_zone": umami.values(a, b, "outbound", "zone"),
            "cross_language": umami.values(a, b, "outbound", "cross_language"),
            "readers_out": umami.goal(a, b, "outbound"),
        }
        for slug in OUTLETS:
            got[f"readers_{slug}"] = umami.goal(a, b, "outbound", where=("outlet", slug))
            got[f"site_lang_{slug}"] = umami.values(
                a, b, "outbound", "site_lang", where=("outlet", slug)
            )
    return got


def compare(label: str, s: Seed, got: dict[str, Any]) -> bool:
    mismatches = [key for key in s.expected if got.get(key) != s.expected[key]]
    for key in s.expected:
        mark = "BAD" if key in mismatches else "ok "
        line = f"  {mark} {key} {json.dumps(got.get(key), sort_keys=True)}"
        if key in mismatches:
            line += f"  expected {json.dumps(s.expected[key], sort_keys=True)}"
        print(line)
    print(f"{label}: {len(s.expected) - len(mismatches)}/{len(s.expected)} figures match")
    return not mismatches


def run(label: str, steps: Callable[[Sandbox], tuple[Seed, str]]) -> bool:
    print(f"== {label}")
    with Sandbox() as sandbox:
        s, base = steps(sandbox)
        return compare(label, s, read(base, s))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check an Umami version against the statistics page before it ships."
    )
    parser.add_argument("--to", required=True, help="the Umami version to check, e.g. 3.6.0")
    parser.add_argument(
        "--from", dest="source", help="default: the version docker-compose.yml pins"
    )
    args = parser.parse_args()
    target: str = args.to
    source: str = args.source or production_version()

    def fresh(sandbox: Sandbox) -> tuple[Seed, str]:
        base = sandbox.start_umami(target)
        return seed(base), base

    def upgrade(sandbox: Sandbox) -> tuple[Seed, str]:
        s = seed(sandbox.start_umami(source))
        return s, sandbox.start_umami(target)

    ok = run(f"fresh {target}", fresh)
    if source != target:
        ok = run(f"{source} migrated to {target}", upgrade) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
