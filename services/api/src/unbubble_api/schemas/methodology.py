"""What the methodology page reports about the pipeline itself.

The page's argument is "radical transparency": every threshold that decides
what a reader sees is read back from the running configuration rather than
typed into prose, and every claim about how well the pipeline behaves is a
count over the same tables the pipeline writes. Nothing here is a snapshot
taken once and forgotten: the counts are retaken every hour, the report says
when (`generated_at`), and the page prints that date.

The counts themselves are defined in `unbubble_core.schemas.methodology`, not
here, because the pipeline writes them and this API only reads them back. They
are re-exported below so a client of this package finds every part of the
report in one place.

Two things are deliberately excluded from `MethodologyParameters`: sampling
internals (temperature, top_p, thinking/reasoning mode) and anything naming an
endpoint, key or infrastructure detail. The first is a tuning knob, not a
methodological commitment; the second would turn a transparency page into a
map of the attack surface. Everything included here is a number that changes
what a story looks like or whether it is shown at all.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from unbubble_core.schemas.common import DisplaySchema
from unbubble_core.schemas.methodology import (
    CorpusStats,
    CostByPurpose,
    CostStats,
    GuardrailFailure,
    GuardrailStats,
    SourceStats,
    StoryStats,
    SynthesisStats,
    TriageStats,
)

__all__ = [
    "ClusteringParameters",
    "CommentaryParameters",
    "CorpusStats",
    "CostByPurpose",
    "CostStats",
    "DebateParameters",
    "EmbeddingMap",
    "EmbeddingParameters",
    "EmbeddingPoint",
    "FrontpageParameters",
    "GuardrailFailure",
    "GuardrailStats",
    "IngestionParameters",
    "MethodologyParameters",
    "MethodologyReport",
    "PairRelationship",
    "RelationshipSample",
    "SingletonParameters",
    "SourceStats",
    "StoryGateParameters",
    "StoryStats",
    "StoryTrackingParameters",
    "SynthesisParameters",
    "SynthesisStats",
    "TriageStats",
]


class IngestionParameters(DisplaySchema):
    """What "fetching an article" means, and its limits."""

    crawl_delay_seconds: float
    request_timeout_seconds: float
    fetch_batch_size: int
    teaser_max_chars: int
    #: Days the full article text is kept in the analysis store before the
    #: nightly retention job purges it. Named without the word this schema's
    #: own boundary test forbids (`services/api/tests/test_no_analysis_store_access.py`)
    #: -- the number is display-safe, the word it is named after is not.
    article_retention_days: int
    user_agent: str


class EmbeddingParameters(DisplaySchema):
    """The embedding space every story is found in."""

    model: str
    dimensions: int
    body_chars: int
    window_days: int
    backfill_days: int
    neighbours: int


class ClusteringParameters(DisplaySchema):
    """The two-stage decision: retrieval, then discrimination."""

    blob_threshold: float
    similarity_threshold: float
    reranker_model: str
    rerank_threshold: float
    rerank_batch: int
    distance_cut: float
    max_cluster_size: int
    syndication_similarity_threshold: float
    #: Who scores pairs: a cross-encoder, or a decision model answering a
    #: typed question (decision 0035). The thresholds above are on its scale.
    pair_scorer: Literal["cross_encoder", "decision_model"] = "cross_encoder"
    #: The decision model that answers the closed checks (kind, opinion,
    #: membership, subject), or None when the language model answers them.
    decision_model: str | None = None
    #: Below this confidence the article kind is asked of the language model
    #: instead; None when no decision model is in use.
    kind_min_confidence: float | None = None


class StoryTrackingParameters(DisplaySchema):
    """How a new article joins a story that is already running (decision 0011)."""

    #: Cross-encoder score against the story's founding reports, averaged over
    #: the closest three, at which an article joins.
    attach_threshold: float
    #: Days after its newest article during which a story still takes articles.
    open_days: int
    #: Days after its earliest article after which a story takes nothing more.
    max_age_days: int
    #: Hours after an occurrence during which what someone says about it still
    #: belongs to its story; later news is a story of its own, linked to this
    #: one as its follow-up (decisions 0022, 0028).
    news_cycle_hours: int


class StoryGateParameters(DisplaySchema):
    """When a cluster becomes a public story."""

    min_newsrooms: int
    one_sided_min_newsrooms: int
    sport_filtered: bool
    sport_share_threshold: float


class SingletonParameters(DisplaySchema):
    """When one newsroom's article stands alone as a story."""

    window_days: int
    max_cluster_rate: float
    min_articles: int
    min_connectedness: float
    max_per_run: int


class DebateParameters(DisplaySchema):
    """When opinion pieces with no event behind them become a story (decision 0012)."""

    min_newsrooms: int
    #: Two newsrooms suffice when they stand on different measured sides (decision 0014).
    two_sides_suffice: bool
    window_days: int
    open_days: int
    #: A debate closes later than an event story: weeklies argue slowly.
    max_age_days: int
    topic_min: float
    #: The model that labels every fetched article as report or opinion, and
    #: how much of the text it reads after headline and teaser.
    classifier_model: str
    classifier_lead_chars: int


class CommentaryParameters(DisplaySchema):
    """When an article is linked as commentary rather than counted as coverage."""

    window_days: int
    topic_min: float
    event_min: float
    per_story: int
    #: A commentary sits beside at most this many stories, never two of one
    #: occurrence (decision 0023).
    stories_per_article: int
    neighbours: int
    rerank_ceiling: int


class FrontpageParameters(DisplaySchema):
    """How the front page is assembled and balanced."""

    section_cap: int
    lean_ratio: float
    lead_max_age_hours: float
    recency_half_life_hours: float
    reach_full_at: int
    weight_recency: float
    weight_quality: float
    weight_reach: float
    #: Within a row, a story with commentary labelled «Einordnung» counts its fit
    #: `1 + commentary_lift` times, in `lifted_sections` only
    #: (docs/decisions/0029).
    commentary_lift: float
    lifted_sections: list[str]
    quality_when_unrated: float
    lean_left_max: float
    lean_right_min: float
    contested_spread: float
    #: The freshness window and the daily jitter (owner's decision
    #: 2026-09-02): stories compete for the page only while young, and a
    #: day-seeded jitter rotates comparable candidates. All sections render
    #: every day (reverted the one-facet-per-day rotation, owner's decision
    #: 2026-09-10). A scarce section short of its floor may reach past the
    #: window, up to the longer limit below (docs/decisions/0036, 0037).
    max_age_hours: float
    scarce_max_age_days: float
    min_pool: int
    fresh_min: int
    fresh_max_age_hours: float
    daily_jitter: float
    #: The blind-spot guarantee and how many always-visible section blocks
    #: the skeleton plus facets make up, so the methodology page reads them
    #: live instead of hard-coding prose that drifts when the constants move.
    blind_spot_floor: int
    section_count: int
    #: Stories the whole page holds at most: the sum of the section caps plus
    #: the lead. Served so the Methodik page never hand-types a number the
    #: cap table can change.
    story_cap: int


class SynthesisParameters(DisplaySchema):
    """The models and rules behind the written comparison."""

    model_extraction: str
    model_synthesis: str
    model_review: str | None
    auto_publish: bool
    batch_size: int
    story_concurrency: int
    #: Hours a released story is left alone after a re-write, once its first
    #: release is older than `resynthesis_first_day_hours`; before that the
    #: shorter `resynthesis_cooldown_first_day_hours` applies (decision 0027).
    resynthesis_cooldown_hours: int
    resynthesis_cooldown_first_day_hours: int
    resynthesis_first_day_hours: int
    #: How often a raised story is revised by the writer before a person is asked (decision 0013).
    revision_rounds: int
    quote_max_words: int
    #: The most pieces one newsroom's reading is written from (decision 0030).
    perspective_max_pieces: int
    daily_spend_cap_usd: float


class MethodologyParameters(DisplaySchema):
    """Every threshold this page's prose refers to, read from the running config.

    Grouped by pipeline stage rather than alphabetically, so a reader can find
    a value next to the paragraph that explains it. If a number in the text
    and a number here ever disagree, this one is right -- it is not retyped by
    hand.
    """

    ingestion: IngestionParameters
    embedding: EmbeddingParameters
    clustering: ClusteringParameters
    tracking: StoryTrackingParameters
    story_gate: StoryGateParameters
    debates: DebateParameters
    singletons: SingletonParameters
    commentary: CommentaryParameters
    frontpage: FrontpageParameters
    synthesis: SynthesisParameters


class MethodologyReport(DisplaySchema):
    """Everything the methodology page needs.

    `parameters` is the configuration of the process answering this request.
    The four count groups are the latest stored set, and `generated_at` is when
    that set was taken -- not when this response was built -- so the date the
    page prints is the date the numbers are true for.
    """

    parameters: MethodologyParameters
    corpus: CorpusStats = CorpusStats()
    guardrails: GuardrailStats
    triage: TriageStats
    cost: CostStats
    generated_at: datetime


class EmbeddingPoint(DisplaySchema):
    """One article's position in the projected embedding space.

    Named `EmbeddingPoint` rather than `EmbeddingMapPoint` -- the table it is
    read from is `unbubble_core.models.exports.EmbeddingMapPoint`, and a schema
    module and a model module defining the identical name is exactly what the
    model/schema naming convention elsewhere avoids (`Story` vs `StorySummary`).
    """

    x: float
    y: float
    language: str
    title: str
    outlet_slug: str
    #: Set only when the article belongs to a published or candidate story --
    #: never a claim stronger than the gate itself has made.
    story_slug: str | None = None


class EmbeddingMap(DisplaySchema):
    """A dated sample of the embedding space, for the methodology page's figure."""

    points: list[EmbeddingPoint] = []
    generated_at: datetime | None = None
    window_days: int = 0


class PairRelationship(DisplaySchema):
    """One scored pair: what cosine says, what the reranker says, and the truth."""

    cosine: float
    reranker_score: float
    same_story: bool
    cross_language: bool


class RelationshipSample(DisplaySchema):
    """A dated sample of scored pairs, for the cosine-vs-reranker figure.

    Named without "Pair...Sample" on purpose: `unbubble_core.models.exports`
    already has a `PairRelationshipSample` table, and a schema module and a
    model module both defining that exact name is the kind of near-collision
    the model/schema naming convention elsewhere in this package exists to
    avoid (`Story` vs `StorySummary`, `Outlet` vs `OutletRead`).
    """

    pairs: list[PairRelationship] = []
    generated_at: datetime | None = None
    window_days: int = 0
