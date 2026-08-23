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


class Cadence(StrEnum):
    """How often an outlet publishes.

    WOZ and Weltwoche are weeklies: CLAUDE.md 3.2 notes they "enrich stories
    rather than trigger them". Monitoring has to expect their silence, and
    Phase 2 clustering will need the same distinction.
    """

    DAILY = "daily"
    WEEKLY = "weekly"


class RatingDimension(StrEnum):
    """What a published study measured about an outlet.

    Every value here must be backed by research with a citation: unbubble never
    says an outlet is accurate or biased in its own voice, the study does
    (CLAUDE.md 1.3).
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


class StoryStatus(StrEnum):
    CANDIDATE = "candidate"
    PUBLISHED = "published"
    HELD = "held"
    RETRACTED = "retracted"


class SynthesisStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    REJECTED = "rejected"


ALL_LANGUAGES: tuple[Language, ...] = (Language.DE, Language.FR, Language.IT)
