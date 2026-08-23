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

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy.orm import selectinload

from unbubble_api.coverage import tracked_newsrooms
from unbubble_api.deps import AppSettings, CurrentLanguage, DbSession
from unbubble_api.routers.stories import _headlines, _published_stories, _summary
from unbubble_core.enums import ALL_LANGUAGES
from unbubble_core.models import Article, Newsroom, Outlet, Story, StoryArticle
from unbubble_core.schemas import DisplaySchema, StorySummary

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
    #: Carried in all three language regions -- the thing only unbubble sees.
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
    tracked = tracked_newsrooms(db)
    summaries = [
        _summary(story, headlines.get(story.id), language, settings, tracked) for story in stories
    ]

    by_coverage = sorted(
        summaries, key=lambda s: (-s.newsroom_count, -s.article_count, _age_key(s))
    )
    newest = sorted(summaries, key=_age_key)

    # A story appears once on the front page. Sections are filled in priority
    # order and later ones skip what earlier ones already took, because eight
    # copies of the same headline is not a front page -- it is the same story
    # with eight labels on it.
    placed: set[uuid.UUID] = set()

    # Also deduped by headline. Clustering leans towards splitting, so one
    # event can legitimately produce two story records; if both are published
    # the front page would otherwise carry the same headline twice, which reads
    # as a bug whatever the data says. Merging them is a human decision
    # (story_merge), so the front page simply declines to print it twice.
    seen_titles: set[str] = set()

    def take(candidates: list[StorySummary], count: int) -> list[StorySummary]:
        chosen: list[StorySummary] = []
        for summary in candidates:
            title = " ".join(summary.title.casefold().split())
            if summary.id in placed or title in seen_titles:
                continue
            chosen.append(summary)
            placed.add(summary.id)
            seen_titles.add(title)
            if len(chosen) >= count:
                break
        return chosen

    # Every section claims exclusively, and the order below *is* the rule: a
    # story is shown once, in the section that says the most specific true thing
    # about it.
    #
    # This replaced a deliberate split between "rankings", which deduped against
    # each other, and "facets" -- "which stories crossed all three languages",
    # "what is Romandie reading" -- which deduped only within themselves. The
    # reasoning was that a facet excluding a story merely because a ranking had
    # used it answers its own question wrongly, and in the abstract that holds.
    # In practice it put one story on the page three times: 21 slots holding 13
    # distinct stories, the lead reappearing under both "latest" and "all three
    # languages". A reader scrolling past the same headline three times does not
    # read it as a thorough facet; they read it as a page that cannot count.
    #
    # The facets are therefore entry points rather than exhaustive lists, and
    # the cost is worth stating plainly: "all three languages" no longer shows
    # every trilingual story, only the trilingual ones no more specific section
    # claimed. On a small corpus the later sections run empty, which is the
    # better failure -- an empty section says "nothing more to show", a repeated
    # story says the page cannot count.
    lead = take(by_coverage, 1)

    # Blind spots first among the rest. "The left is not covering this" is the
    # least replaceable claim on the page and the rarest, so anything generic
    # placed above it would starve it.
    for_the_left = _section("for_the_left", take(_missing_side(summaries, "left"), per_section))
    for_the_right = _section("for_the_right", take(_missing_side(summaries, "right"), per_section))
    # Widest measured gap between two covering outlets: specific, and sourced.
    most_contested = _section("most_contested", take(_contested(summaries), per_section))
    # The cross-language dimension is the one no competitor offers (CLAUDE.md
    # 1.1), so it outranks every recency-based section below it.
    all_three = take([s for s in by_coverage if len(s.language_coverage) == 3], per_section)
    public_only = _section(
        "public_only",
        take(
            [
                s
                for s in by_coverage
                if s.coverage.public_newsrooms and not s.coverage.private_newsrooms
            ],
            per_section,
        ),
    )
    # Ranked by how much of the coverage comes from that region, not by whether
    # the region covered it at all. Presence alone made all three columns
    # identical, because a big Swiss story is carried everywhere -- which
    # answers "what is Romandie reading" with "the same as everyone".
    by_region = {
        code.value: take(_regional(summaries, code.value), per_section) for code in ALL_LANGUAGES
    }
    # Best-covered of whatever is left.
    breaking = take(by_coverage, per_section)
    # The overflow, deliberately last: "newest" becomes true of every story
    # eventually, so it earns a slot only when nothing more specific applies.
    latest = take(newest, per_section)

    return HomePage(
        lead=lead[0] if lead else None,
        breaking=breaking,
        for_the_left=for_the_left,
        for_the_right=for_the_right,
        most_contested=most_contested,
        latest=latest,
        by_region=by_region,
        all_three_languages=all_three,
        public_only=public_only,
    )


def _section(key: str, stories: list[StorySummary]) -> Section:
    return Section(
        key=key,
        stories=stories,
        rated_newsrooms=sum(s.coverage.rated_newsrooms for s in stories) or None,
    )


def _regional(summaries: list[StorySummary], code: str) -> list[StorySummary]:
    """Stories a language region covered most heavily, that region first.

    Sorted by the share of covering newsrooms from that region, then by the
    absolute count, so a story carried by four Romandie newsrooms and one
    German one outranks one carried everywhere.
    """
    scored: list[tuple[float, int, StorySummary]] = []
    for summary in summaries:
        counts = summary.coverage.by_language
        here = counts.get(code, 0)
        if not here:
            continue
        total = sum(counts.values()) or 1
        scored.append((here / total, here, summary))
    scored.sort(key=lambda row: (-row[0], -row[1]))
    return [summary for _, _, summary in scored]


def _age_key(summary: StorySummary) -> float:
    published = summary.first_published_at
    return -published.timestamp() if published else 0.0


def _missing_side(summaries: list[StorySummary], side: str) -> list[StorySummary]:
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
    return selected


def _contested(summaries: list[StorySummary]) -> list[StorySummary]:
    """Widest measured gap between covering outlets.

    Not "most controversial": we measure the spread of the outlets' positions,
    not the tone of the coverage. A story carried by WOZ and Weltwoche scores
    high because those two sit at the poles of the study's scale.
    """
    rated = [s for s in summaries if s.coverage.lean_spread is not None]
    rated.sort(key=lambda s: -(s.coverage.lean_spread or 0.0))
    return rated


__all__ = ["HomePage", "Section", "router"]
