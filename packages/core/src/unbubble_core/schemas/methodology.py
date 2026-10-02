"""The methodology page's measured figures: corpus, guardrails, triage, cost.

These are core vocabulary rather than an API view because two services must
agree on them. The pipeline computes them on a schedule and stores them
(`unbubble_core.methodology`, `MethodologySnapshot`); the API reads the stored
set back through these same classes. A shape defined once on each side would
let the writer and the reader drift apart with nothing to say so, and
`extra="forbid"` on the read is what turns any drift into an error.

The running configuration (`MethodologyParameters`) is not here: the API reads
it from its own `Settings` on every request, which costs nothing and describes
the process that is actually serving.
"""

from __future__ import annotations

from unbubble_core.schemas.common import DisplaySchema


class SourceStats(DisplaySchema):
    """The launch set, in numbers rather than a claim."""

    outlets_active: int = 0
    newsrooms: int = 0
    owners: int = 0


class StoryStats(DisplaySchema):
    """Stories by what stage of the pipeline they are at."""

    published: int = 0
    candidate: int = 0
    held: int = 0
    retracted: int = 0
    #: Folded into another story by an operator; the slug redirects there.
    merged: int = 0
    #: Published *and* complete: a synthesis with a non-empty insight in every
    #: language. This is what `published_stories` actually serves -- the
    #: number a reader sees is this one, not `published`.
    served: int = 0


class SynthesisStats(DisplaySchema):
    """Syntheses -- one row per story, per language, per version -- by status."""

    published: int = 0
    draft: int = 0
    rejected: int = 0


class CorpusStats(DisplaySchema):
    """The corpus when the figures were taken, and what arrived in the 24 hours before."""

    outlets: SourceStats = SourceStats()
    articles_total: int = 0
    articles_last_24h: int = 0
    stories: StoryStats = StoryStats()
    syntheses: SynthesisStats = SynthesisStats()


class GuardrailFailure(DisplaySchema):
    """One recurring shape of mechanical guardrail failure.

    `shape` has its quoted literals (outlet slugs, language codes) replaced
    with `X`, which is what turns two hundred one-off messages into a ranked
    list of real causes (see `unbubble_core.llm.validation.shape_of`).
    """

    bucket: str
    shape: str
    count: int
    share: float = 0.0


class GuardrailStats(DisplaySchema):
    """Guardrail failures over the reporting window, ranked."""

    window_days: int
    syntheses_checked: int = 0
    total_failures: int = 0
    top: list[GuardrailFailure] = []


class TriageStats(DisplaySchema):
    """What the LLM triage decided over the reporting window."""

    window_days: int
    approved: int = 0
    raised: int = 0
    #: `raised / (approved + raised)`, precomputed so a client never has to
    #: guess whether an empty window means "nothing raised" or "nothing judged".
    raise_rate: float = 0.0


class CostByPurpose(DisplaySchema):
    """One call type's cost and cache behaviour."""

    purpose: str
    calls: int = 0
    ok_calls: int = 0
    cost_usd: float = 0.0
    #: Share of prompt tokens the provider served from its own cache. Only
    #: meaningful once the prompt-cache-friendly ordering shipped (2026-08-28);
    #: earlier calls carry no cached-token figure and are excluded here.
    cache_hit_share: float | None = None


class CostStats(DisplaySchema):
    """What the models have cost, over the window and on the day the figures were taken."""

    window_days: int
    spend_usd: float = 0.0
    spend_today_usd: float = 0.0
    daily_cap_usd: float = 0.0
    by_purpose: list[CostByPurpose] = []


class MethodologyFigures(DisplaySchema):
    """One computed set of figures, as the pipeline stores it.

    Every part covers the same `window_days`, so a reader setting the
    guardrail count beside the triage count is comparing the same weeks.
    """

    window_days: int
    corpus: CorpusStats = CorpusStats()
    guardrails: GuardrailStats
    triage: TriageStats
    cost: CostStats
