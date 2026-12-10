"""Turning stored rows into the shapes the API serves.

Roughly two fifths of the stories router was this, with `home`, `balance`,
`methodology` and `capacity` reaching in through the underscore to reuse it.
Mapping is its own job: it decides what a reader sees, it is where the
display-safe boundary is actually drawn, and it is the part most likely to grow
a quiet inconsistency when two routes build the same card in two places.

Nothing here runs a query except `story_summary`, which takes what
`queries.released_sources` already loaded. Nothing here decides *which* rows to
load -- that is `queries`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping

from unbubble_api.coverage import describe
from unbubble_api.queries import release, released_sources
from unbubble_core.config import Settings
from unbubble_core.enums import Language, RatingDimension
from unbubble_core.frontpage import active_at
from unbubble_core.headlines import is_usable as is_usable_headline
from unbubble_core.models import Article, Outlet, Story, StoryReleaseSource, Synthesis
from unbubble_core.ratings import bucket_of
from unbubble_core.schemas import (
    ArticleTeaser,
    CardCoverage,
    CardOutlet,
    NewsroomRead,
    NewsroomRef,
    OutletRead,
    Perspective,
    PreviewImage,
    StoryCard,
    StoryCommentaryRead,
    StorySource,
    StorySummary,
    SynthesisRead,
)
from unbubble_core.sources import SourceGroup, count_articles, group_sources, shows_opinion_mark

__all__ = [
    "SUMMARY_CHARS",
    "article_teaser",
    "card_outlet",
    "card_outlets",
    "fallback_title",
    "heading",
    "outlet_fields",
    "outlet_read",
    "story_card",
    "story_commentary",
    "story_facts",
    "story_source",
    "story_summary",
    "synthesis_read",
    "translated_title",
    "trim",
]

#: Feed abstracts are trimmed to about this, at a sentence boundary.
SUMMARY_CHARS = 190

#: Fields on the outlet schemas that no ORM attribute can supply.
_DERIVED = frozenset({"lean", "lean_left_max", "lean_right_min", "publisher"})


def outlet_fields(model: type[OutletRead], outlet: Outlet, settings: Settings) -> dict[str, object]:
    """The ORM's own columns, plus the three values only config can supply.

    A dict rather than ``model_validate(outlet).model_copy(update=...)``,
    because the thresholds are required: a copy happens *after* validation, so
    validation would fail on the missing field before the update could fill it.
    That is the whole point of them being required -- a default here would be a
    second copy of the cut, sitting in the one place that must never guess it
    (docs/product.md 8.2b).
    """
    fields: dict[str, object] = {
        name: getattr(outlet, name) for name in model.model_fields if name not in _DERIVED
    }
    fields["lean"] = bucket_of(outlet, settings)
    fields["lean_left_max"] = settings.lean_left_max
    fields["lean_right_min"] = settings.lean_right_min
    return fields


def outlet_read(outlet: Outlet, settings: Settings) -> OutletRead:
    """An outlet as served, with its lean bucket filled in."""
    return OutletRead.model_validate(outlet_fields(OutletRead, outlet, settings))


def trim(text: str | None) -> str | None:
    """Cut to a sentence boundary rather than mid-word.

    A summary ending "the federal govern…" reads as broken; one ending at a
    full stop reads as deliberate.
    """
    if not text:
        return None
    cleaned = " ".join(text.split())
    if len(cleaned) <= SUMMARY_CHARS:
        return cleaned
    window = cleaned[: SUMMARY_CHARS + 60]
    cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if cut >= 80:
        return window[: cut + 1]
    space = cleaned.rfind(" ", 0, SUMMARY_CHARS)
    return cleaned[: space if space > 0 else SUMMARY_CHARS].rstrip(" ,;:") + "…"


def fallback_title(story: Story, language: Language) -> str:
    """A real headline when no synthesis exists in the reader's language yet.

    Not the slug: de-slugifying produced feed entries reading "britische
    medienberichte prinz harry und meghan ziehen zurueck", which is worse than
    borrowing a real headline. Prefers one already in the reader's language, so
    the fallback usually reads naturally.
    """
    reporting, _commentary = released_sources(story)
    articles = [source.article for source in reporting]
    if not articles:
        # The gate cannot promote a story with no members; this is a broken row,
        # and a de-slugified title would dress it up as content.
        raise RuntimeError(f"published story {story.slug} has no member articles")
    same_language = [a for a in articles if a.language == language]
    return (same_language or articles)[0].title


def _preview(articles: list[Article], settings: Settings) -> PreviewImage | None:
    """The first member photograph that can be attributed, with its credit.

    Not simply the first member with an image. A press photo is usually the
    agency's work rather than the outlet's, so showing one the publisher's page
    does not credit would put an unattributed photograph on a page about eight
    newsrooms -- which is the objection this whole path exists to answer. A
    story has several members, so preferring one that states a credit costs a
    picture far less often than refusing uncredited ones costs it per article
    (docs/evaluations/2026-09-12-image-credit-availability.md).

    The order is the members' own, so the choice is "the first that can be
    credited" rather than a ranking of publishers by how readable they are --
    that would decide whose photographs the front page shows by whose CMS we
    happen to parse best.
    """
    if not settings.display_preview_images:
        return None
    for article in articles:
        if article.preview_image_url and article.preview_image_credit:
            return PreviewImage(
                url=article.preview_image_url,
                credit=article.preview_image_credit,
                outlet_name=article.outlet.name,
                outlet_slug=article.outlet.slug,
                article_url=article.canonical_url or article.url,
            )
    return None


def _article_preview(article: Article, settings: Settings) -> PreviewImage | None:
    """One article's own photograph. Same rule: uncredited is not shown."""
    if not settings.display_preview_images:
        return None
    if not article.preview_image_url or not article.preview_image_credit:
        return None
    return PreviewImage(
        url=article.preview_image_url,
        credit=article.preview_image_credit,
        outlet_name=article.outlet.name,
        outlet_slug=article.outlet.slug,
        article_url=article.canonical_url or article.url,
    )


def heading(
    published: tuple[str, str | None] | None, fallback: Callable[[], str]
) -> tuple[str, str | None]:
    """A story's title and abstract from its published synthesis.

    `fallback` is only called when there is no headline, because finding one
    raises on a story with no member to borrow it from, and a story that has
    its own headline never needs to ask.
    """
    headline, abstract = published if published else (None, None)
    return headline or fallback(), trim(abstract)


def story_summary(
    story: Story,
    published: tuple[str, str | None] | None,
    language: Language,
    settings: Settings,
    tracked: Mapping[str, int],
) -> StorySummary:
    """One feed card, and the base every story detail is built on."""
    title, abstract = heading(published, lambda: fallback_title(story, language))
    return story_facts(story, settings, tracked, title=title, summary=abstract)


def story_facts(
    story: Story,
    settings: Settings,
    tracked: Mapping[str, int],
    *,
    title: str,
    summary: str | None,
) -> StorySummary:
    """Everything a summary says that is the same in every language.

    Apart from `story_summary` so the front page can derive this once per story
    and add the reader's headline to the few it shows (`unbubble_api.corpus`):
    coverage, counts and dates are what ranking reads, and they cost a story's
    whole release to derive.
    """
    # Commentary is a perspective, so it belongs in the coverage picture.
    #
    # It used to be excluded here, and the page contradicted itself in front of
    # the reader: the Neutralitätsinitiative story rendered Watson and SRF cards
    # under "Mitte" and a Corriere del Ticino card in Italian, while the panel
    # beside them read "Rechts: nzz, weltwoche · R 100%" and the region list
    # said `0/2 Svizzera italiana`. Both halves were computed correctly from
    # different sets, which is the failure mode `unbubble_core.sources` was
    # written to end -- one rule, read by everyone.
    #
    # An argument about a story reveals a newsroom's position at least as well
    # as another report of the event does, and the outlets that write mostly
    # commentary are the measured poles -- exactly the voices a lean bucket that
    # ignored them would systematically miss.
    #
    # `article_count` and `newsroom_count` below are deliberately untouched.
    # They answer "how many newsrooms reported this event", which is the
    # syndication-transparency figure and the gate's own arithmetic
    # (docs/ARCHITECTURE.md 6); a commentary genuinely did not report the event.
    reporting_links, commentary_links = released_sources(story)
    reporting = [link.article for link in reporting_links]
    covering = reporting + [link.article for link in commentary_links]
    outlets: dict[str, Outlet] = {}
    for article in covering:
        outlets.setdefault(article.outlet.slug, article.outlet)
    # One newsroom and one article. Bound before the call rather than inside the
    # argument list: it is read again by `describe` below, and a walrus in an
    # argument reads as a value being passed rather than one being kept.
    alone = len({a.outlet.newsroom_id for a in covering}) == 1 and len(covering) == 1
    return StorySummary(
        id=story.id,
        slug=story.slug,
        status=story.status,
        kind=story.kind,
        title=title,
        summary=summary,
        # Derived at read time from the members, not the denormalised columns:
        # a stale 0 beside a populated source list is the contradiction
        # `unbubble_core.sources` exists to end. Members only, on purpose -- this
        # is the gate's "X Artikel, Y Redaktionen", and a commentary did not report.
        article_count=count_articles(reporting),
        newsroom_count=len(group_sources(reporting)),
        # One newsroom and one article, which the gate only ever promotes on
        # purpose: `group()` never emits a single-member cluster, so this shape
        # exists because `clustering.singletons` chose it.
        #
        # Counted over `covering`, so a commentary breaks it. The badge claims
        # nobody else went near the subject, and once commentary renders as
        # coverage that claim is checkable by eye: a story with one Republik
        # article and one NZZ commentary was still labelled "Einzigartige
        # Perspektive" with the NZZ card sitting directly beneath it. The gate's
        # own arithmetic is untouched -- `newsroom_count` and `article_count`
        # above still count members, because they answer how many newsrooms
        # *reported the event*. This answers a different question: whether the
        # reader is looking at a lone voice.
        unique_perspective=alone,
        language_coverage=list(release(story).language_coverage),
        topic_tags=list(release(story).topic_tags),
        first_published_at=story.first_published_at,
        last_activity_at=story.last_activity_at,
        # From the release, like everything else a reader sees: the working
        # membership may already hold articles no reader can see yet
        # (docs/ARCHITECTURE.md 6). Over `covering`, because a commentary from
        # a newsroom that has not reported is still a newsroom writing about it.
        active_at=active_at(
            story.first_published_at,
            ((article.published_at, article.outlet.newsroom_id) for article in covering),
            newsrooms=settings.story_gate_min_newsrooms,
        ),
        outlets=[outlet_read(outlet, settings) for outlet in outlets.values()],
        coverage=describe(covering, settings, tracked, unique_perspective=alone),
        preview_image=_preview(covering, settings),
        commentary_count=len(commentary_links),
    )


def story_card(summary: StorySummary) -> StoryCard:
    """The card a list shows, cut from the summary rather than built beside it.

    Built from the one `StorySummary` the ranking already read, so the card's
    title, counts and coverage are the summary's by construction; a second
    mapper from the rows would be a second place to count newsrooms.
    """
    coverage = summary.coverage
    return StoryCard(
        id=summary.id,
        slug=summary.slug,
        kind=summary.kind,
        title=summary.title,
        summary=summary.summary,
        article_count=summary.article_count,
        newsroom_count=summary.newsroom_count,
        unique_perspective=summary.unique_perspective,
        first_published_at=summary.first_published_at,
        last_activity_at=summary.last_activity_at,
        active_at=summary.active_at,
        outlet_slugs=[outlet.slug for outlet in summary.outlets],
        coverage=CardCoverage(
            flags=coverage.flags,
            by_language=coverage.by_language,
            newsrooms_tracked=coverage.newsrooms_tracked,
        ),
        preview_image=summary.preview_image,
        commentary_count=summary.commentary_count,
    )


def card_outlet(outlet: OutletRead) -> CardOutlet:
    """An outlet as a card draws it: identity, newsroom key, and the lean study."""
    return CardOutlet(
        id=outlet.id,
        name=outlet.name,
        slug=outlet.slug,
        language=outlet.language,
        favicon_url=outlet.favicon_url,
        newsroom=NewsroomRef(id=outlet.newsroom.id),
        ratings=[r for r in outlet.ratings if r.dimension == RatingDimension.LEFT_RIGHT],
        lean=outlet.lean,
        lean_left_max=outlet.lean_left_max,
        lean_right_min=outlet.lean_right_min,
    )


def card_outlets(summaries: list[StorySummary]) -> list[CardOutlet]:
    """Every outlet the given cards name, once, in order of first appearance."""
    seen: dict[str, CardOutlet] = {}
    for summary in summaries:
        for outlet in summary.outlets:
            if outlet.slug not in seen:
                seen[outlet.slug] = card_outlet(outlet)
    return list(seen.values())


def synthesis_read(synthesis: Synthesis) -> SynthesisRead:
    """The comparative text, as served."""
    sections = synthesis.sections
    # A *published* synthesis passed validation and review; a missing section is
    # schema drift or a partial write, not a display case. Rendering it as an
    # empty paragraph would be indistinguishable from a legitimately short one.
    required = ("insight", "shared_facts", "perspectives", "blind_spots")
    if not sections or any(key not in sections for key in required):
        raise RuntimeError(
            f"published synthesis {synthesis.id} is missing sections: {sorted(sections or {})}"
        )
    return SynthesisRead(
        language=synthesis.language,
        version=synthesis.version,
        headline=synthesis.headline,
        insight=str(sections["insight"]),
        shared_facts=str(sections["shared_facts"]),
        # The pipeline keeps bookkeeping on a stored card (the digest of the
        # prompt it came from) that is not part of what is served; only the
        # display schema's own fields pass, and `extra="forbid"` still guards
        # against anything reaching the wire by accident.
        perspectives=[
            Perspective.model_validate(
                {key: value for key, value in item.items() if key in Perspective.model_fields}
            )
            for item in sections["perspectives"]
        ],
        blind_spots=str(sections["blind_spots"]),
        claims=synthesis.claims,
        model=synthesis.model,
        created_at=synthesis.created_at,
    )


def story_source(group: SourceGroup, language: Language, settings: Settings) -> StorySource:
    """One row of the source list, from the same grouping the counts use."""
    return StorySource(
        newsroom=NewsroomRead.model_validate(group.outlet.newsroom),
        outlet=outlet_read(group.outlet, settings),
        lean=bucket_of(group.outlet, settings),
        article=article_teaser(group.article, language, settings, reruns=group.republished),
        more_from_newsroom=[
            article_teaser(a, language, settings, reruns=group.republished) for a in group.more
        ],
        syndicated_copies=[article_teaser(a, language, settings) for a in group.syndicated],
    )


def story_commentary(
    link: StoryReleaseSource, language: Language, settings: Settings
) -> StoryCommentaryRead:
    """One commentary row. Deliberately shaped like `story_source` minus counts.

    No `more_from_newsroom`, no syndication fields and no republication: those
    exist to make a newsroom's *coverage* legible as one voice, and a commentary
    is not coverage. What it needs is the same identity and lean information, so
    the page can render it in the article list under its own marker.
    """
    return StoryCommentaryRead(
        newsroom=NewsroomRead.model_validate(link.article.outlet.newsroom),
        outlet=outlet_read(link.article.outlet, settings),
        lean=bucket_of(link.article.outlet, settings),
        article=article_teaser(link.article, language, settings),
        topic_similarity=link.topic_similarity,
    )


def translated_title(article: Article, language: Language) -> str | None:
    """The headline in the reader's language, or None to fall back.

    None for an article already in that language: sending the same string twice
    would have the page render the headline over itself. None also while Stage 1
    has not run yet, which is why the field is optional rather than the page
    waiting on an extraction to show a headline at all.

    The usability test is shared with the pipeline (`unbubble_core.headlines`).
    Filtering on read as well as on write is deliberate: rows written before a
    rule existed keep whatever the model said, and serving a French string as
    the German headline is worse than serving none.
    """
    if article.language == language:
        return None
    stored = (article.title_translations or {}).get(language.value)
    if stored is None or not is_usable_headline(stored, original=article.title, target=language):
        return None
    return stored.strip()


def article_teaser(
    article: Article,
    language: Language,
    settings: Settings,
    reruns: dict[uuid.UUID, list[Article]] | None = None,
) -> ArticleTeaser:
    """The article as shown: original headline, plus the reader's language."""
    gists = article.gists or {}
    return ArticleTeaser(
        id=article.id,
        # canonical_url is where a redirector actually landed, so it is the
        # address a reader should be sent to.
        url=article.canonical_url or article.url,
        title=article.title,
        title_translated=translated_title(article, language),
        teaser=article.teaser,
        language=article.language,
        published_at=article.published_at,
        is_opinion=shows_opinion_mark(article),
        paywalled=article.paywalled,
        outlet=outlet_read(article.outlet, settings),
        republished_as=[
            article_teaser(other, language, settings)
            for other in (reruns or {}).get(article.id, [])
        ],
        gist=gists.get(language.value),
        preview_image=_article_preview(article, settings),
        syndication_group=(
            str(article.syndication_group_id) if article.syndication_group_id else None
        ),
        is_syndication_primary=article.is_syndication_primary,
    )
