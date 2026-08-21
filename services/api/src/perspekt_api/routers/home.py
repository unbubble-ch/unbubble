"""The front page, assembled server-side.

One request rather than eight, and the ranking logic lives in Python where it
can be read and tested instead of being scattered across components.

The sections deliberately are not "editor's picks". Each one is a factual
question about coverage that the data can answer:

* what did the most newsrooms cover
* what is the left not covering, and what is the right not covering
* where do the covering outlets disagree most about framing
* what does each language region care about
* what did the public broadcaster carry that private publishers did not

That last group is worth noting: language region and public-versus-private are
complete for every outlet, while left-right is not -- fög measured no
Italian-language title. So the region and ownership sections are always sound,
and the political ones say how many newsrooms they rest on.
"""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy.orm import selectinload

from perspekt_api.deps import AppSettings, CurrentLanguage, DbSession
from perspekt_api.routers.stories import _headlines, _published_stories, _summary
from perspekt_core.enums import ALL_LANGUAGES
from perspekt_core.models import Article, Newsroom, Outlet, Story, StoryArticle
from perspekt_core.schemas import DisplaySchema, StorySummary

router = APIRouter(prefix="/home", tags=["home"])

#: A section needs at least this many rated newsrooms before a claim about
#: political coverage is worth making at all.
MIN_RATED_FOR_LEAN_CLAIM = 2


class Section(DisplaySchema):
    """A titled list of stories, plus why these stories are in it."""

    key: str
    stories: list[StorySummary] = []
    #: Populated only for sections that depend on fög ratings, so the UI can
    #: say what the claim rests on instead of implying completeness.
    rated_newsrooms: int | None = None


class HomePage(DisplaySchema):
    #: The single most-covered story. Null when nothing is published yet.
    lead: StorySummary | None = None
    #: The next few by newsroom count.
    breaking: list[StorySummary] = []
    #: Covered across the centre and right, but not by the left.
    for_the_left: Section = Field(default_factory=lambda: Section(key="for_the_left"))
    #: The mirror image.
    for_the_right: Section = Field(default_factory=lambda: Section(key="for_the_right"))
    #: Widest measured disagreement between covering outlets.
    most_contested: Section = Field(default_factory=lambda: Section(key="most_contested"))
    #: Newest, regardless of how many newsrooms covered it.
    latest: list[StorySummary] = []
    #: Keyed by language code: what each region is covering.
    by_region: dict[str, list[StorySummary]] = {}
    #: Carried in all three language regions -- the thing only perspekt sees.
    all_three_languages: list[StorySummary] = []
    #: Covered by the public broadcaster and by no private publisher.
    public_only: Section = Field(default_factory=lambda: Section(key="public_only"))


@router.get("", summary="Front page")
def home(
    db: DbSession,
    language: CurrentLanguage,
    settings: AppSettings,
    per_section: Annotated[int, Query(ge=1, le=12)] = 4,
) -> HomePage:
    stories = list(
        db.scalars(
            _published_stories().options(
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
        )
    )
    if not stories:
        return HomePage()

    headlines = _headlines(db, [story.id for story in stories], language)
    summaries = [_summary(story, headlines.get(story.id), language, settings) for story in stories]

    by_coverage = sorted(
        summaries, key=lambda s: (-s.newsroom_count, -s.article_count, _age_key(s))
    )
    newest = sorted(summaries, key=_age_key)

    lead = by_coverage[0]
    breaking = by_coverage[1 : 1 + per_section]

    return HomePage(
        lead=lead,
        breaking=breaking,
        for_the_left=_missing_side(summaries, "left", per_section),
        for_the_right=_missing_side(summaries, "right", per_section),
        most_contested=_contested(summaries, per_section),
        latest=newest[:per_section],
        by_region={
            code.value: [
                summary for summary in by_coverage if summary.coverage.by_language.get(code.value)
            ][:per_section]
            for code in ALL_LANGUAGES
        },
        all_three_languages=[s for s in by_coverage if len(s.language_coverage) == 3][:per_section],
        public_only=Section(
            key="public_only",
            stories=[
                s
                for s in by_coverage
                if s.coverage.public_newsrooms and not s.coverage.private_newsrooms
            ][:per_section],
        ),
    )


def _age_key(summary: StorySummary) -> float:
    published = summary.first_published_at
    return -published.timestamp() if published else 0.0


def _missing_side(summaries: list[StorySummary], side: str, limit: int) -> Section:
    """Stories the given side of the spectrum did not cover.

    Requires at least two *rated* newsrooms on the other side before saying
    anything: "the left is not covering this" inferred from one measured outlet
    would be an unsourced claim, which is the one thing this product must not
    make (CLAUDE.md 1.3).
    """
    other = "right" if side == "left" else "left"
    selected: list[StorySummary] = []
    for summary in summaries:
        coverage = summary.coverage
        missing = getattr(coverage, side).newsrooms == 0
        opposite = getattr(coverage, other).newsrooms
        if not missing:
            continue
        if opposite + coverage.centre.newsrooms < MIN_RATED_FOR_LEAN_CLAIM:
            continue
        selected.append(summary)

    selected.sort(key=lambda s: (-(getattr(s.coverage, other).newsrooms), -s.newsroom_count))
    chosen = selected[:limit]
    return Section(
        key=f"for_the_{side}",
        stories=chosen,
        rated_newsrooms=sum(s.coverage.rated_newsrooms for s in chosen),
    )


def _contested(summaries: list[StorySummary], limit: int) -> Section:
    """Widest measured gap between covering outlets.

    Not "most controversial": we measure the spread of the outlets' positions,
    not the tone of the coverage. A story carried by WOZ and Weltwoche scores
    high because those two sit at the poles of the study's scale.
    """
    rated = [s for s in summaries if s.coverage.lean_spread is not None]
    rated.sort(key=lambda s: -(s.coverage.lean_spread or 0.0))
    chosen = rated[:limit]
    return Section(
        key="most_contested",
        stories=chosen,
        rated_newsrooms=sum(s.coverage.rated_newsrooms for s in chosen),
    )


__all__ = ["HomePage", "Section", "router"]
