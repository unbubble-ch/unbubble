"""Render the real front page under several relevance weightings, blind.

The three relevance weights and the recency half-life are not derivable: there is
no label for "was this a good front page", and the metric CLAUDE.md actually names
-- outbound clicks on the original article -- needs traffic we do not have.

What can be done is a controlled comparison. Each variant is rendered from the
live corpus with the real selection and placement code, then written out with no
parameters attached and a letter for a name, so a reader cannot tell which
setting produced which page. Judge order is rotated per output file so position
carries no information either.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.routers.stories import _headlines, _summary
from unbubble_core.config import get_settings
from unbubble_core.db import session_scope
from unbubble_core.enums import Language, StoryStatus
from unbubble_core.frontpage import SECTIONS, balance_class, distribute, fits, relevance
from unbubble_core.frontpage import select as select_pool
from unbubble_core.models import Article, Newsroom, Outlet, Story, StoryArticle
from unbubble_core.schemas.story import StorySummary

OUT = Path(__file__).parent / "variants"

#: Deliberately spread rather than nudged around the current value, so the
#: comparison can show a direction rather than only a local preference.
VARIANTS = {
    "recency-led": {"recency": 1.0, "quality": 0.7, "reach": 0.8, "half_life": 36.0},
    "quality-led": {"recency": 0.6, "quality": 1.4, "reach": 0.8, "half_life": 60.0},
    "reach-led": {"recency": 0.6, "quality": 0.7, "reach": 1.6, "half_life": 60.0},
    "slow-turnover": {"recency": 1.0, "quality": 1.0, "reach": 1.0, "half_life": 96.0},
    "fast-turnover": {"recency": 1.6, "quality": 0.7, "reach": 0.6, "half_life": 18.0},
}


def build(name: str, knobs: dict[str, float]) -> dict:
    settings = get_settings().model_copy(
        update={
            "frontpage_weight_recency": knobs["recency"],
            "frontpage_weight_quality": knobs["quality"],
            "frontpage_weight_reach": knobs["reach"],
            "frontpage_recency_half_life_hours": knobs["half_life"],
        }
    )
    now = datetime.now(UTC)
    cap = settings.frontpage_section_cap

    with session_scope() as db:
        stories = list(
            db.scalars(
                select(Story)
                .where(Story.status.in_([StoryStatus.PUBLISHED, StoryStatus.CANDIDATE]))
                .options(
                    selectinload(Story.story_articles)
                    .selectinload(StoryArticle.article)
                    .selectinload(Article.outlet)
                    .selectinload(Outlet.newsroom)
                    .selectinload(Newsroom.owner),
                    selectinload(Story.story_articles)
                    .selectinload(StoryArticle.article)
                    .selectinload(Article.outlet)
                    .selectinload(Outlet.ratings),
                )
            ).unique()
        )
        heads = _headlines(db, [s.id for s in stories], Language.DE)
        tracked = tracked_newsrooms(db)
        summaries = [_summary(s, heads.get(s.id), Language.DE, settings, tracked) for s in stories]

    pool = select_pool(summaries, limit=len(SECTIONS) * cap + 1, now=now, settings=settings)
    ranked = sorted(pool, key=lambda s: -relevance(s, now=now, settings=settings))
    lead = ranked[0] if ranked else None
    by_id = {s.id: s for s in ranked[1:]}
    matrix = {s.id: fits(s, now=now, settings=settings) for s in ranked[1:]}
    placed = distribute(matrix, order=lambda i: 0.0)

    def describe(s: StorySummary) -> str:
        age = (now - s.first_published_at).total_seconds() / 3600 if s.first_published_at else -1
        outlets = ", ".join(sorted({o.name for o in s.outlets})[:4])
        return (
            f"{s.title[:78]}\n"
            f"        {s.newsroom_count} newsrooms, {s.article_count} articles, "
            f"{age:.0f}h old, languages {'/'.join(s.language_coverage)}\n"
            f"        {outlets}"
        )

    return {
        "internal_name": name,
        "knobs": knobs,
        "lead": describe(lead) if lead else None,
        "balance": {
            c: sum(1 for s in pool if balance_class(s) == c)
            for c in ("left_only", "right_only", "mixed", "unrated")
        },
        "sections": {
            key: [describe(by_id[row.story_id]) for row in placed.get(key, [])[:6]]
            for key in SECTIONS
        },
    }


def main() -> int:
    OUT.mkdir(exist_ok=True)
    built = [build(name, knobs) for name, knobs in VARIANTS.items()]
    (OUT / "_key.json").write_text(
        json.dumps({chr(65 + i): v["internal_name"] for i, v in enumerate(built)}, indent=2)
    )
    for i, variant in enumerate(built):
        letter = chr(65 + i)
        lines = [f"# Front page {letter}", ""]
        lines += ["## Lead story", "", f"    {variant['lead']}", ""]
        for key, rows in variant["sections"].items():
            lines.append(f"## {key}  ({len(rows)} shown)")
            lines.append("")
            for row in rows:
                lines.append(f"    - {row}")
            if not rows:
                lines.append("    (empty)")
            lines.append("")
        (OUT / f"page_{letter}.md").write_text("\n".join(lines))
        print(f"wrote page_{letter}.md  ({variant['internal_name']})")
    print(f"\nkey written to {OUT / '_key.json'} -- judges must not read it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
