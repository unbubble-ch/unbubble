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
    LEFT_RIGHT = "left_right"
    FACTUALITY = "factuality"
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
