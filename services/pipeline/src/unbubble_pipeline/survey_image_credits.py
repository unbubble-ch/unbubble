"""``python -m unbubble_pipeline.survey_image_credits`` -- can we credit a photo?

Front-page tiles show a publisher's nominated preview image. Whether that is a
link preview or an appropriation turns on whether the photograph is attributed,
and attribution is only possible if the publisher states the credit somewhere a
machine can read (`crawl.credit` explains why the outlet's own name is not an
answer). Nobody knows which publishers do, so this measures it before the
pipeline is built to depend on it.

It samples articles that already carry a preview image -- the exact population
that would be displayed -- fetches each page through the ordinary polite path,
and records only which credit mechanisms fired and what they said. The HTML is
read in memory and dropped: this measurement creates no second store of full
text (docs/legal.md 2.2).

Output is a JSON file plus a table ready for `docs/evaluations/`.

`--targets=PATH` reads the sample from a file instead of the database, so the
measurement can be taken against a corpus that lives somewhere the machine
running it cannot reach -- production, typically, which is the only population
whose answer matters.
"""

import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_core.db import session_scope
from unbubble_core.models import Article, Outlet, StoryArticle
from unbubble_pipeline.crawl import DisallowedByRobotsError, polite_client
from unbubble_pipeline.crawl.credit import PREFERENCE, agencies_mentioned, candidates, find
from unbubble_pipeline.crawl.preview import find as find_preview_image

log = structlog.get_logger(__name__)

DEFAULT_PER_OUTLET = 10


@dataclass(slots=True)
class OutletReport:
    """One outlet's row. A record rather than a dict so that the totals below
    add up numbers the type checker has agreed are numbers."""

    sampled: int
    fetched: int = 0
    robots_blocked: int = 0
    failed: int = 0
    creditable: int = 0
    by_source: dict[str, int] = field(default_factory=dict)
    examples: dict[str, list[str]] = field(default_factory=dict)
    agencies_named_on_page: dict[str, int] = field(default_factory=dict)


def _targets_from_file(path: Path) -> dict[str, list[tuple[str, str]]]:
    """A sample prepared elsewhere: `{outlet_slug: [[article_id, url], ...]}`."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        slug: [(str(article_id), str(url)) for article_id, url in rows]
        for slug, rows in raw.items()
    }


def _targets(per_outlet: int) -> dict[str, list[tuple[str, str]]]:
    """Up to `per_outlet` recent displayable articles for each active outlet.

    Story members first and newest first, because the question is about what a
    reader sees on the front page today, not about the archive. An outlet whose
    stories are older than the sample window still gets rows, so the table can
    say "measured" for every outlet rather than leaving a silent gap.
    """
    by_outlet: dict[str, list[tuple[str, str]]] = {}
    with session_scope() as session:
        outlets = session.scalars(select(Outlet).where(Outlet.active.is_(True))).all()
        members = set(session.scalars(select(StoryArticle.article_id)).all())
        for outlet in outlets:
            rows = session.scalars(
                select(Article)
                .options(selectinload(Article.outlet))
                .where(
                    Article.outlet_id == outlet.id,
                    Article.preview_image_url.is_not(None),
                )
                .order_by(Article.published_at.desc().nullslast())
                .limit(per_outlet * 5)
            ).all()
            ranked = sorted(rows, key=lambda a: a.id not in members)
            by_outlet[outlet.slug] = [
                (str(article.id), article.canonical_url or article.url)
                for article in ranked[:per_outlet]
            ]
    return by_outlet


def _examples(seen: list[str], limit: int = 3) -> list[str]:
    """A few distinct values, so a reader can judge whether they are usable."""
    out: list[str] = []
    for value in seen:
        if value not in out:
            out.append(value)
        if len(out) == limit:
            break
    return out


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    per_outlet = int(args[0]) if args else DEFAULT_PER_OUTLET
    out_path = Path(
        next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--out=")), "")
        or f"image-credit-survey-{datetime.now(UTC):%Y-%m-%d}.json"
    )

    targets_file = next(
        (a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--targets=")), ""
    )
    targets = _targets_from_file(Path(targets_file)) if targets_file else _targets(per_outlet)
    total = sum(len(rows) for rows in targets.values())
    widest = max((len(rows) for rows in targets.values()), default=0)
    print(f"sampling {total} articles across {len(targets)} outlets, {widest} each at most")

    report: dict[str, OutletReport] = {}
    with polite_client() as fetcher:
        for slug, rows in sorted(targets.items()):
            sources: Counter[str] = Counter()
            examples: dict[str, list[str]] = defaultdict(list)
            agencies: Counter[str] = Counter()
            row = OutletReport(sampled=len(rows))

            for _article_id, url in rows:
                try:
                    result = fetcher.get(url)
                except DisallowedByRobotsError:
                    row.robots_blocked += 1
                    continue
                except Exception as exc:  # noqa: BLE001  # survey script; failures are counted and printed
                    log.warning("credit.fetch_failed", url=url, error=str(exc)[:120])
                    row.failed += 1
                    continue
                if not result.ok:
                    row.failed += 1
                    continue

                row.fetched += 1
                # Re-read the nominated image rather than trusting the stored
                # one: the payload reading binds the credit to this URL, and a
                # stored URL from an earlier crawl may no longer be the picture
                # the page is serving.
                image = find_preview_image(result.text, result.final_url or url)
                for credit in candidates(result.text, image):
                    sources[credit.source] += 1
                    examples[credit.source].append(credit.text)
                if find(result.text, image) is not None:
                    row.creditable += 1
                for agency in agencies_mentioned(result.text):
                    agencies[agency] += 1

            row.by_source = {source: sources[source] for source in PREFERENCE if sources[source]}
            row.examples = {source: _examples(values) for source, values in examples.items()}
            row.agencies_named_on_page = dict(agencies.most_common())
            report[slug] = row
            print(
                f"  {slug:<20} fetched {row.fetched:>3}/{len(rows):<3} "
                f"creditable {row.creditable:>3}  "
                f"sources {', '.join(sorted(sources)) or '-'}"
            )

    serialised = {slug: asdict(row) for slug, row in report.items()}
    out_path.write_text(json.dumps(serialised, indent=2, ensure_ascii=False), encoding="utf-8")

    fetched_all = sum(row.fetched for row in report.values())
    creditable_all = sum(row.creditable for row in report.values())
    print(f"\n{creditable_all} of {fetched_all} fetched pages state a readable photo credit")
    print(f"written to {out_path}\n")

    print("| Outlet | Fetched | Creditable | Mechanisms that fired |")
    print("| --- | ---: | ---: | --- |")
    for slug, row in sorted(report.items()):
        mechanisms = (
            ", ".join(f"{name} ({count})" for name, count in row.by_source.items()) or "none"
        )
        print(f"| {slug} | {row.fetched} | {row.creditable} | {mechanisms} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
