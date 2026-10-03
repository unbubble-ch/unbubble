"""What `/ai` reports about our own use of language models.

The methodology page answers "how does the pipeline work". This answers a
different question -- "what did the machine write, at what cost, under which
instructions" -- and the two must not drift apart, so everything here is read
from the same running configuration, the same `llm_call` ledger and the same
`prompts/` directory the pipeline actually loads.

Two shapes carry a warning in their own field names. `FootprintEstimate` is a
range because it is the only thing on this page we cannot measure, and
`CostComparison` names its currency on both sides because one is billed in USD
and the other quoted in CHF, and inventing a conversion would put a guess in
the middle of a transparency page.
"""

from __future__ import annotations

from datetime import datetime

from unbubble_core.schemas.common import DisplaySchema


class ModelUse(DisplaySchema):
    """One pipeline job and the model that does it, from the live settings."""

    #: A key the page translates: 'extraction', 'synthesis', 'review',
    #: 'embedding', 'reranker'.
    job: str
    #: The identifier we send the provider, verbatim from `Settings`.
    model: str
    #: What that identifier actually resolves to at the provider, when the two
    #: differ. `deepseek-v4-flash` is an alias DeepSeek serves with V4.1 Flash,
    #: so the page names the model that ran and keeps the alias beside it.
    #: `None` when the identifier is already the model's own name.
    served_as: str | None = None


class CorpusScale(DisplaySchema):
    """How much there is to read, which is the argument for using a model at all.

    Served here rather than read from the methodology report so the page makes
    its own case from its own request: a sentence claiming the work is beyond a
    person should carry a number fetched at the moment it is read.
    """

    outlets: int = 0
    newsrooms: int = 0
    articles_last_7d: int = 0
    #: Stories first published inside the *cost* window, so the page can give a
    #: cost and a footprint per story. A total with no denominator is the thing
    #: a reader cannot use: "87 dollars" answers nothing until it is 87 dollars
    #: for this many stories over this many days.
    stories_in_window: int = 0


class TokenUsage(DisplaySchema):
    """Exactly what we sent and received over the window.

    The only numbers on this page that are counted rather than estimated, and
    the ones every other figure here is derived from.
    """

    window_days: int
    calls: int
    prompt_tokens: int
    #: Of `prompt_tokens`, those the provider served from its own cache at a
    #: fraction of the rate. The reason DeepSeek's own API is the cheapest
    #: endpoint for this workload rather than merely a cheap one.
    cached_prompt_tokens: int
    completion_tokens: int


class CostComparison(DisplaySchema):
    """What we paid, and what one named alternative would have cost."""

    paid_usd: float
    #: The model priced as the counterfactual, and its published rates.
    alternative_model: str
    alternative_chf: float
    alternative_input_rate_chf: float
    alternative_output_rate_chf: float


class FootprintEstimate(DisplaySchema):
    """Energy, water and carbon behind the window.

    Single figures, not ranges. The published spans they are drawn from run
    about a factor of ten wide; `unbubble_core.llm.footprint` takes the middle
    of each and the page says so in a sentence, because a reader cannot use
    "12 to 850 litres" and the range tempted the page into talking about its
    own uncertainty instead of giving a number.
    """

    #: Prompt tokens the provider actually computed. Cache hits are excluded:
    #: they are read back rather than recomputed, and they are 72 % of ours.
    billed_prompt_tokens: int = 0
    kwh: float = 0.0
    litres: float = 0.0
    grams_co2: float = 0.0
    #: The same energy and water against a yardstick a reader already holds.
    #: Most of the beef figure is rain that fell on pasture and feed crops,
    #: while a datacentre draws from a supply with other uses, so the page
    #: prints that caveat beside it.
    streaming_hours: float = 0.0
    beef_grams: float = 0.0


class PromptFile(DisplaySchema):
    """One prompt, in full, as the pipeline loads it."""

    name: str
    #: The sha256 prefix `synthesis.prompt_version` records -- the same string
    #: that lets a published paragraph be traced back to this exact wording.
    digest: str
    #: Pipeline stage, as a key the page translates.
    stage: str
    #: Whether text this prompt produced reaches a reader.
    reader_facing: bool
    #: The file, verbatim. English, by the rule in docs/decisions/0015.
    text: str


class AiReport(DisplaySchema):
    """Everything `/ai` needs that is a fact about the running system."""

    corpus: CorpusScale = CorpusScale()
    models: list[ModelUse] = []
    usage: TokenUsage
    cost: CostComparison
    footprint: FootprintEstimate
    prompts: list[PromptFile] = []
    #: True when a person approves every published text; false when an
    #: approved triage verdict publishes on its own. The page states which,
    #: rather than describing the arrangement it would prefer to have.
    human_approves_every_text: bool
    #: How long an article's full text is kept before it is purged -- the
    #: answer to "what do you do with what you fetched".
    fulltext_retention_days: int
    quote_max_words: int
    #: The most pieces one newsroom's reading is written from (decision 0030).
    perspective_max_pieces: int
    generated_at: datetime
