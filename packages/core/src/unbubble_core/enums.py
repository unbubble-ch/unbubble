"""Enumerations shared across models, schemas and pipeline code."""

from enum import StrEnum


class Language(StrEnum):
    """The three Swiss language regions unbubble covers. No English at launch."""

    DE = "de"
    FR = "fr"
    IT = "it"


class PaywallModel(StrEnum):
    FREE = "free"
    METERED = "metered"
    HARD = "hard"


class FeedKind(StrEnum):
    RSS = "rss"
    SITEMAP = "sitemap"


class FulltextStatus(StrEnum):
    """Lifecycle of the analysis-store copy of an article.

    ``PURGED`` is terminal and set by the nightly retention job.
    """

    PENDING = "pending"
    FETCHED = "fetched"
    TEASER_ONLY = "teaser_only"
    PURGED = "purged"


class AnalysisScope(StrEnum):
    """How much publisher text supported a reader-facing assessment."""

    FULL_TEXT = "full_text"
    PUBLIC_PREVIEW = "public_preview"
    TRUNCATED_TEXT = "truncated_text"


class Cadence(StrEnum):
    """How often an outlet publishes.

    WOZ and Weltwoche are weeklies: docs/sources.md 3.2 notes they "enrich stories
    rather than trigger them". Monitoring has to expect their silence, and
    Phase 2 clustering will need the same distinction.
    """

    DAILY = "daily"
    WEEKLY = "weekly"


class RatingDimension(StrEnum):
    """What a published study measured about an outlet.

    Every value here must be backed by research with a citation: unbubble never
    says an outlet is accurate or biased in its own voice, the study does
    (docs/product.md 1.3).
    """

    #: fög's positioning study, -100..+100. Eight of eleven outlets; the
    #: Italian-language titles were not measured and carry nothing.
    LEFT_RIGHT = "left_right"
    #: **No study backs this and no outlet carries it.** Kept so a future source
    #: has somewhere to go, and named here so the absence is deliberate rather
    #: than forgotten.
    #:
    #: MQR is the obvious place to look and does not have it: its dashboard
    #: publishes Berichterstattungsqualität, Gesamtqualität and
    #: Qualitätswahrnehmung, and Gesamtqualität is already seeded as `QUALITY`.
    #: The foreign alternatives (NewsGuard, Media Bias/Fact Check) have thin
    #: Swiss coverage and would import a methodology wholesale, which is exactly
    #: the fuzzy third-party rating the product positions itself against.
    #:
    #: Nothing reads this value today -- no filter, no sort, no badge. Adding one
    #: before a source exists would ship an unsourced judgement, which is the one
    #: thing this product must never do.
    FACTUALITY = "factuality"
    #: MQR 2024 Gesamtqualität (0-100) for nine outlets, and the fög Jahrbuch
    #: Qualitätsscore (0-10) for Corriere del Ticino, which MQR has no row for.
    #: Never blended: each rating states its own scale.
    QUALITY = "quality"


class OwnershipType(StrEnum):
    """How a publisher is owned, in the terms a reader can act on.

    Free text was not enough. `legal_form` already held the research -- strings
    like "Aktiengesellschaft (SIX-listed)" and "Verein / oeffentlich-rechtliche
    Konzession" -- and it reads well on a profile page and cannot be filtered on.
    This is the same fact in a form a reader can select.

    The distinction that matters to a reader is not the legal instrument but who
    can be leaned on: a listed company answers to a share price, a family firm to
    a family, a cooperative to its members, a foundation to a charter, and a
    public broadcaster to a licence and a fee. `legal_form` keeps the exact
    Swiss term alongside, because "private_company" is a bucket and
    "Aktiengesellschaft (Familienbesitz)" is the fact.
    """

    PUBLIC_BROADCASTER = "public_broadcaster"
    LISTED_COMPANY = "listed_company"
    PRIVATE_COMPANY = "private_company"
    FOUNDATION = "foundation"
    COOPERATIVE = "cooperative"


class StoryStatus(StrEnum):
    CANDIDATE = "candidate"
    PUBLISHED = "published"
    HELD = "held"
    RETRACTED = "retracted"
    #: Folded into an older story of the same event by an operator. The slug
    #: stays a working URL that leads to the keeper; nothing else is served.
    MERGED = "merged"


class StoryKind(StrEnum):
    """What a story's members have in common (docs/decisions/0012).

    An *event* story holds reports of one thing that happened, gathered by the
    same-event gate. A *debate* holds opinion pieces from several newsrooms on
    one subject with no event behind them, which the same-event gate can never
    form. The kind decides the synthesis prompt and the front-page section;
    counts, releases and URLs work the same for both.
    """

    EVENT = "event"
    DEBATE = "debate"


class ArticleKind(StrEnum):
    """What an article is, which decides where it can go (docs/decisions/0023).

    Separate from ``Article.is_opinion`` on purpose. That label answers "is
    this an argued position?", and the commentary linker used it to answer a
    different question, "does this belong beside a story?". Analysis, essays,
    explainers and interviews are not opinion and report no occurrence, so
    they were neither members nor commentary: 41 of 47 Republik and 23 of 36
    WOZ articles of one fortnight were linked nowhere.
    """

    #: Reports an occurrence with its own time and actors, including an
    #: interview whose statement is the news and a ticker on one occurrence.
    REPORT = "report"
    #: Argues about, explains or analyses something and reports no new
    #: occurrence of its own: commentary, analysis, essay, explainer,
    #: portrait, review, an interview about a subject.
    PERSPECTIVE = "perspective"
    #: Comparable with nothing: newsletter and briefing entries, multi-topic
    #: tickers and digests, service pieces, promotions, the site's own pages.
    DISCARD = "discard"


class SynthesisStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    REJECTED = "rejected"


ALL_LANGUAGES: tuple[Language, ...] = (Language.DE, Language.FR, Language.IT)
