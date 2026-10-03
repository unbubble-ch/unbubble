"""Story, article-teaser and synthesis schemas.

Note what is *absent*: there is no field anywhere in this module that can hold
article full text. That is the point (docs/legal.md 2.2).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from unbubble_core.enums import AnalysisScope, Language, StoryKind, StoryStatus
from unbubble_core.schemas.common import DisplaySchema
from unbubble_core.schemas.media import LeanSide, NewsroomRead, OutletRead, RatingRead


class ArticleTeaser(DisplaySchema):
    """A member article as it appears on the story page.

    ``title`` is always exactly what the publisher printed. ``title_translated``
    is the same headline in the reader's language, and it is what the page
    leads with: an untranslated French headline shown to a reader who does not
    read French keeps them inside precisely the bubble this product exists to
    open. The original stays on the page underneath it -- seeing that a French
    newsroom said this, in French, is the other half of the point -- but it is
    no longer the only thing offered.
    """

    id: uuid.UUID
    url: str
    title: str
    #: None when the article is already in the reader's language, or when
    #: Stage 1 has not extracted it yet. The UI falls back to ``title``.
    title_translated: str | None = None
    teaser: str | None = Field(default=None, max_length=400)
    language: Language
    published_at: datetime | None = None
    #: Whether the reader sees «Meinung»: a perspective the opinion label calls
    #: opinion, never a report or a discard (`unbubble_core.sources.
    #: shows_opinion_mark`). Not the stored label, which answers a wider question.
    is_opinion: bool = False
    paywalled: bool = False
    outlet: OutletRead
    gist: str | None = None
    #: The publisher's own nominated preview image. Absent when the publisher
    #: nominated none, when its credit could not be read, or when display is
    #: switched off -- we never substitute a stock image, which would
    #: misrepresent the source.
    preview_image: PreviewImage | None = None
    #: Copies of one newsroom's text under several mastheads share this key.
    #: The story page collapses them into a single entry that names the others,
    #: which is the syndication-transparency feature made visible per row: the
    #: alternative is listing the same article three times and calling it
    #: plural coverage (docs/product.md 1.2, 3.3).
    syndication_group: str | None = None
    is_syndication_primary: bool = True
    #: The same text from the same newsroom under a different headline and URL:
    #: the publisher re-ran this very piece. Not a second article, so it earns
    #: no card -- but it belongs to *this* article rather than to the newsroom.
    #: A newsroom can re-run two of its pieces in one story (SRF did), and a
    #: flat list on the newsroom put both alternate headlines under whichever
    #: card came first, so one card claimed the other's title.
    republished_as: list[ArticleTeaser] = []


class SynthesisClaim(DisplaySchema):
    """One claim from the synthesis, with the outlets backing it.

    Keyed by slug rather than id: that is what the model produces, what the
    guardrails validate, and what the story page matches against. Declaring
    ``outlet_ids`` here meant Pydantic silently dropped the attribution on the
    way out, so the source chips rendered with nothing behind them.
    """

    claim: str
    outlet_slugs: list[str] = []
    quote: str | None = None
    quote_outlet_slug: str | None = None


class Perspective(DisplaySchema):
    """One newsroom's framing, as data.

    The API deliberately does not serve the model's markdown. Rendering
    model-written markup in a browser is an XSS surface for no benefit, and the
    story page wants these as components anyway so a claim can link to the
    articles behind it.
    """

    outlet_slug: str
    text: str
    #: In its original language, with a translation in the paragraph.
    quote: str | None = None
    #: The language of the piece the quote comes from, for the page's `lang`.
    #: None where there is no quote, and on cards written before the field.
    quote_language: Language | None = None
    evidence_scope: AnalysisScope = AnalysisScope.FULL_TEXT
    #: Every piece the card reads is a commentary on the subject, not a report
    #: of the event. On releases from before one card covered all of a
    #: newsroom's pieces, a newsroom could carry one card of each kind.
    is_commentary: bool = False
    #: How many of the newsroom's pieces the card was written from; 1 on cards
    #: stored before the field, which were all written from one article.
    pieces_read: int = Field(default=1, ge=1)


class SynthesisRead(DisplaySchema):
    language: Language
    version: int
    #: Neutral, in the reader's language. Not any one outlet's headline.
    headline: str
    #: The lead text on the story page: what happened, then where the coverage
    #: divides. Empty for syntheses produced before this field existed, so the
    #: page falls back to ``shared_facts`` rather than rendering a blank slot.
    insight: str = ""
    shared_facts: str
    perspectives: list[Perspective] = []
    blind_spots: str
    claims: list[SynthesisClaim] = []
    model: str
    created_at: datetime


class LeanBucket(DisplaySchema):
    """How many newsrooms of one political position covered a story."""

    newsrooms: int = 0
    #: Outlet slugs, so the UI can name who is meant rather than assert a count.
    outlets: list[str] = []


class Coverage(DisplaySchema):
    """The shape of a story's coverage: political, linguistic, structural.

    This is unbubble's substitute for a photograph. A newspaper front page
    ranks stories by editorial judgement; this ranks them by who covered them,
    which is information no front page carries.

    ``unrated`` is displayed, never hidden. fög measured no Italian-language
    title and did not measure Watson under that name, so a story can be
    genuinely well covered and still have a large unrated share. Normalising
    that away would turn an honest gap into an implied claim.
    """

    left: LeanBucket = LeanBucket()
    centre: LeanBucket = LeanBucket()
    right: LeanBucket = LeanBucket()
    unrated: LeanBucket = LeanBucket()

    #: Newsrooms per language region that covered this story.
    by_language: dict[str, int] = {}
    #: How many newsrooms unbubble tracks in each region -- the denominator
    #: behind ``by_language``. Served because the map shades each region by the
    #: *share* of its newsrooms that covered the story, not by the raw count.
    #: unbubble follows seven German-language newsrooms but only two French and
    #: two Italian ones, so an absolute scale would paint the Romandie and the
    #: Svizzera italiana as indifferent even when every title we track there
    #: reported the story. That would be an artefact of our source list
    #: presented as a fact about Swiss media.
    newsrooms_tracked: dict[str, int] = {}
    #: SRG SSR versus everyone else. Complete for every outlet, unlike lean.
    public_newsrooms: int = 0
    private_newsrooms: int = 0

    #: Share of *rated* newsrooms in each bucket, as whole percents summing to
    #: 100. Computed over the rated subset on purpose: a percentage that
    #: silently included unmeasured outlets in its denominator would understate
    #: every position. The unrated count is displayed separately instead.
    left_share: int = 0
    centre_share: int = 0
    right_share: int = 0

    #: Widest gap between two covering outlets on the fög scale, or None when
    #: fewer than two are rated. High values mark contested stories.
    lean_spread: float | None = None
    #: Coverage-weighted mean position, for ordering rather than for display as
    #: a verdict.
    lean_mean: float | None = None

    #: Notable properties of this story's coverage, for badges on the tile:
    #: ``left_absent`` and ``right_absent`` mark an empty measured end of the
    #: spectrum on every story. ``for_the_left`` and ``for_the_right`` are the
    #: narrower, sample-gated blind-spot findings used for homepage placement.
    #: Other values include ``contested``, ``all_languages`` and ``public_only``.
    #: Facts about who covered it, never judgements about it.
    flags: list[str] = []

    @property
    def rated_newsrooms(self) -> int:
        return self.left.newsrooms + self.centre.newsrooms + self.right.newsrooms


class PreviewImage(DisplaySchema):
    """A publisher's photograph, with the attribution that permits showing it.

    Never a bare URL. A press photo is usually the agency's work rather than
    the outlet's, so the outlet cannot consent on its behalf and Art. 9 Abs. 1
    URG gives the photographer the right to be named; an unattributed picture
    on an aggregate page is the thing this product must not be doing. Making
    the credit non-optional here is what stops a caller rendering one without
    it -- an earlier shape returned the URL alone and the front page had no
    way to say whose photograph it was showing.
    """

    url: str
    #: As the publisher's own page states it, e.g. "keystone-sda.ch / Aaron
    #: Favila". Required: no credit, no image.
    credit: str
    #: The newsroom whose article nominated it. Displayed beside the credit,
    #: because a tile about several newsrooms otherwise shows one newsroom's
    #: photograph with nothing saying which.
    outlet_name: str
    #: The same newsroom as a key, so a click on the credit is counted against
    #: the outlet like every other outbound link rather than by display name.
    outlet_slug: str
    #: The article the photograph was published with. The credit links here, so
    #: the picture sends readers to the source rather than only inward
    #: (docs/product.md 1.3).
    article_url: str


class StorySummary(DisplaySchema):
    """Feed item. The default feed shows the whole country, not one language."""

    id: uuid.UUID
    slug: str
    status: StoryStatus
    #: Event reports gathered by the same-event gate, or opinion pieces on one
    #: subject with no event behind them (docs/decisions/0012). Decides the
    #: front-page section and how the synthesis is read; served so a card can
    #: say which it is.
    kind: StoryKind = StoryKind.EVENT
    #: Headline shown in the feed, in the reader's language, taken from the
    #: synthesis. Falls back to the most-covered member headline.
    title: str
    #: "7 Artikel, 3 Redaktionen" -- the syndication transparency feature.
    article_count: int
    newsroom_count: int
    language_coverage: list[str] = []
    topic_tags: list[str] = []
    first_published_at: datetime | None = None
    #: When the story last changed -- a newsroom joined, a member was added.
    #:
    #: Served because the sitemap needs it for `lastmod`: a story that gained a
    #: newsroom yesterday should be recrawled, and first publication does not
    #: say that. The pipeline has maintained this column all along; it simply
    #: was never exposed, so every `lastmod` silently fell back to
    #: `first_published_at`.
    last_activity_at: datetime | None = None
    #: Since when at least `story_gate_min_newsrooms` newsrooms have been
    #: writing about this, read off the public release
    #: (`unbubble_core.frontpage.active_at`). Every front-page time rule reads
    #: this instead of `first_published_at`, because a story that is still
    #: being covered is not old.
    #:
    #: Measured 2026-09-23: the White House press ban was first published on
    #: 09-18 and aged off the page at exactly 72 hours, while 32 of its 48
    #: articles arrived after that. Eighteen stories older than 72 hours had
    #: three or more titles writing within the last day, and none was shown
    #: (docs/decisions/0017).
    active_at: datetime | None = None
    outlets: list[OutletRead] = []
    coverage: Coverage = Coverage()
    #: A story carried by one newsroom and nobody else, promoted deliberately.
    #:
    #: Served rather than inferred from `newsroom_count == 1` in the browser: the
    #: reason the story exists is a pipeline decision -- this outlet's articles
    #: almost never share an event with anyone, so a solitary piece is the only
    #: form its perspective can take -- and a client re-deriving that from a count
    #: would be guessing at the same conclusion from thinner evidence.
    unique_perspective: bool = False
    #: Two or three sentences of what the sources agree on, in the reader's
    #: language, taken from the approved synthesis. A tile with only a headline
    #: tells a reader less than the headline alone would in a newspaper, where
    #: the photograph and the section carry context.
    summary: str | None = None
    #: Taken from the first member article whose photograph can be credited,
    #: which is not always the first member: see ``unbubble_api.mappers``.
    preview_image: PreviewImage | None = None
    #: How many pieces the story page lists labelled «Einordnung»: commentary,
    #: analysis, interviews and the reports check B placed as commentary.
    #: Counted from the same list the page renders
    #: (`unbubble_api.queries.released_sources`), so the card's «3
    #: Einordnungen» and the page cannot disagree. Members are not counted:
    #: a founding perspective is coverage and sits in `newsroom_count`.
    commentary_count: int = 0


class NewsroomRef(DisplaySchema):
    """Which newsroom a masthead belongs to, and nothing else about it.

    The card draws one dot per newsroom, so it needs the key that collapses
    Blick and Blick Romandie into one; the owner, the city and the editor are
    the outlet page's business.
    """

    id: uuid.UUID


class CardOutlet(DisplaySchema):
    """An outlet as a story card draws it: a name, a dot on the tally, a click.

    `OutletRead` rides along on the story page, where its Wikipedia summary,
    logo, owner and quality detail are read. A card reads none of them, and
    serving the full shape for every outlet on every card made the front page
    670 KB, 650 KB of it outlets (docs/evaluations/
    2026-10-02-frontpage-payload-and-methodology.md).

    The left-right rating stays whole, citation included: the dot's position is
    the study's number, and a number never travels without the study that
    measured it (`RatingRead`). Every other rating is left out because no card
    shows it.
    """

    id: uuid.UUID
    name: str
    slug: str
    #: Counted against an outbound click (the photo credit) as `outlet_lang`.
    language: Language
    #: The single-voice band shows the publisher's icon beside its name.
    favicon_url: str | None = None
    newsroom: NewsroomRef
    #: Only the `left_right` row, or none when no study measured the title.
    ratings: list[RatingRead] = []
    lean: LeanSide | None = None
    #: The served cut, for the same reason `OutletRead` carries it: the tally
    #: sorts dots into fields with the server's thresholds, never its own.
    lean_left_max: float
    lean_right_min: float


class CardCoverage(DisplaySchema):
    """The part of `Coverage` a card draws: the region map and the gap marks.

    The lean buckets are not here because the card's tally is drawn from the
    outlets themselves, one dot per newsroom, which is what keeps the number
    printed beside the dots equal to the dots.
    """

    #: `for_the_left` / `for_the_right` mark a side as a gap on the tally.
    flags: list[str] = []
    #: Newsrooms per language region that covered the story, and how many
    #: unbubble tracks there: the map shades each region by that share.
    by_language: dict[str, int] = {}
    newsrooms_tracked: dict[str, int] = {}


class StoryCard(DisplaySchema):
    """A story as a list shows it: the front page and the feed.

    Exactly what a card renders or links with, and nothing it does not, which
    is the whole reason it exists beside `StorySummary` (which the ranking
    reads and the story page extends). The fields are copied from that one
    summary, so a card cannot count or title a story differently from the page
    it links to; `newsroom_count` in particular is still `group_sources()`'s.

    `outlet_slugs` names the covering outlets in coverage order. Their shapes
    are served once per response where a page needs them (`HomePage.outlets`)
    or from `/v1/outlets`, because the same thirty-odd outlets appear on
    almost every card and repeating each one per card was most of the page.
    """

    id: uuid.UUID
    slug: str
    kind: StoryKind = StoryKind.EVENT
    title: str
    summary: str | None = None
    #: "X Artikel, Y Redaktionen" as the gate counted them (members only).
    article_count: int
    newsroom_count: int
    #: One newsroom, one article, promoted on purpose (see `StorySummary`).
    unique_perspective: bool = False
    first_published_at: datetime | None = None
    #: The sitemap's `lastmod`.
    last_activity_at: datetime | None = None
    #: What the card's age reads ("vor 3 Std."), as on the front page's rules.
    active_at: datetime | None = None
    outlet_slugs: list[str] = []
    coverage: CardCoverage = CardCoverage()
    preview_image: PreviewImage | None = None
    #: The pieces listed labelled «Einordnung», as `StorySummary` counts them.
    commentary_count: int = 0


class StorySource(DisplaySchema):
    """One counted newsroom's contribution to a story.

    The story page renders one row per entry, so the seven rows under
    "7 Redaktionen" are the same seven the gate counted -- by construction,
    not because two pieces of code agree. Grouping in the browser instead
    produced a list where Watson appeared twice and the filter counted eleven
    sources beside a sidebar saying seven.
    """

    newsroom: NewsroomRead
    #: The masthead representing this newsroom here, with its lean bucket.
    outlet: OutletRead
    lean: LeanSide | None = None
    #: Its earliest article: what the row shows, and who reported first.
    article: ArticleTeaser
    #: Follow-ups and later pieces from the same newsroom. Additional
    #: reporting, but not an additional voice.
    more_from_newsroom: list[ArticleTeaser] = []
    #: The same text under other mastheads. Not coverage at all, and naming
    #: them is the syndication-transparency feature (docs/product.md 1.2, 3.3).
    syndicated_copies: list[ArticleTeaser] = []
    #: The same text from this newsroom under a different headline and URL --
    #: the publisher re-ran its own piece. Not a second article, so it gets no
    #: card of its own, but it is stated rather than quietly dropped.
    republished_as: list[ArticleTeaser] = []


class StoryCommentaryRead(DisplaySchema):
    """An article about this story's subject that is not a report of its event.

    A **separate field from `sources`**, and the separation is the whole point:
    the gate counts newsrooms through `sources` and the page prints both counts as
    its transparency feature, so nothing here may touch either number
    (docs/ARCHITECTURE.md 6). It renders in the same list as the other articles, marked,
    because the reader should be able to see that this particular choice is less
    about getting informed and more about getting a perspective on the wider
    subject (docs/product.md 1.4).

    It carries a newsroom already counted under `sources` as readily as one that
    is not, because a newsroom that reported the event *and* argued about it has
    done two different things.
    """

    newsroom: NewsroomRead
    outlet: OutletRead
    lean: LeanSide | None = None
    article: ArticleTeaser
    #: Bi-encoder subject similarity. Served so the page can say *why* this is
    #: attached, and so a weak link is visible rather than silently equal to a
    #: strong one.
    topic_similarity: float | None = None


class RelatedStory(DisplaySchema):
    """Another story on the same subject, as the story page names it.

    The page names it with a link and nothing more: the headline, so a reader
    can tell where it leads, and a date, so the order is plain. Its outlets
    and counts are on its own page, and serving them here would make a link
    into a second card (docs/decisions/0028).
    """

    slug: str
    #: The neutral headline of its public release, in the reader's language.
    title: str
    #: When its occurrence was reported, read off its first release
    #: (`unbubble_core.follow_ups.reported_at`), not its earliest member.
    reported_at: datetime | None = None


class StoryDetail(StorySummary):
    #: Absent when the synthesis failed validation twice: the page still
    #: renders from extracts and shows "Zusammenfassung folgt" (docs/ARCHITECTURE.md 7.3).
    synthesis: SynthesisRead | None = None
    #: One entry per counted newsroom. Every member article appears exactly
    #: once across the three article fields, so nothing is hidden by grouping.
    sources: list[StorySource] = []
    #: Topically related non-coverage, counted towards nothing. See
    #: `StoryCommentaryRead` for why it is a separate list.
    commentary: list[StoryCommentaryRead] = []
    #: The earlier story this one is a new step of, when the founding reports
    #: were judged so (docs/decisions/0028). Additive: it changes neither
    #: story's articles, counts nor address.
    follows: RelatedStory | None = None
    #: Later stories that are new steps of this one, oldest first, at most
    #: three (`unbubble_core.follow_ups.MAX_FOLLOW_UPS`), the newest kept.
    followed_by: list[RelatedStory] = []
