"""Runtime configuration. Every value comes from the environment or ``.env``."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: The local development database, spelled once so the default below and the
#: guard that refuses it in production cannot drift apart. The *password* is
#: what the guard compares, because changing the host and keeping the
#: password is the mistake that actually happens. It is committed on
#: purpose: `make bootstrap` has to work from a fresh clone with no secrets,
#: and a credential that is published is only dangerous where it is accepted.
DEV_DATABASE_PASSWORD = "unbubble"  # noqa: S105  # the dev credential, by design
DEV_DATABASE_URL = f"postgresql+psycopg://unbubble:{DEV_DATABASE_PASSWORD}@localhost:5432/unbubble"


def _password_of(dsn: PostgresDsn) -> str | None:
    """The password out of a DSN. `PostgresDsn` exposes hosts but not credentials."""
    return urlsplit(dsn.unicode_string()).password


class Settings(BaseSettings):
    """Process-wide settings shared by the API and the pipeline."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="UNBUBBLE_",
        extra="ignore",
        # A variable that is set but blank means "not configured", not "".
        #
        # Compose passes every optional variable as `${NAME:-}`, so an entry
        # absent from .env still arrives in the container as an empty string.
        # Where a field takes AliasChoices, the blank first choice *won*:
        # `UNBUBBLE_LLM_API_KEY=""` shadowed a perfectly good `OPENAI_API_KEY`,
        # so the pipeline ran for over a day with no credential, failing every
        # extract call with "authentication token is not from a valid issuer"
        # while the key sat right there in the environment.
        env_ignore_empty=True,
    )

    environment: Literal["local", "staging", "production"] = "local"
    debug: bool = False

    # --- Storage -----------------------------------------------------------
    #: The development database, and only that. A deployment that never sets
    #: this is refused below rather than quietly running on a password printed
    #: in a public repository.
    database_url: PostgresDsn = Field(default=PostgresDsn(DEV_DATABASE_URL))
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "articles"

    # --- Inference ---------------------------------------------------------
    #: Also accepts the plain OPENAI_* names, because that is what an
    #: OpenAI-compatible gateway hands you and what ends up in .env.
    llm_api_base: str = Field(
        default="https://api.infomaniak.com/1/ai",
        validation_alias=AliasChoices("UNBUBBLE_LLM_API_BASE", "OPENAI_API_BASE_URL"),
    )
    #: Exact OpenAI-compatible base URL (including ``/v1``). Production uses
    #: OVHcloud; local development can opt into the TEI Compose profile.
    embeddings_api_base: str = "http://localhost:8080/v1"
    embeddings_api_key: SecretStr | None = None
    embeddings_api_format: Literal["openai", "ovh_text2vec"] = "openai"
    #: Cross-encoder that decides "same event?" for retrieved candidate pairs.
    #: The base excludes the final ``/rerank`` path for both supported APIs.
    reranker_api_base: str = "http://localhost:8081"
    reranker_api_key: SecretStr | None = None
    reranker_api_format: Literal["tei", "cohere_v2", "jev"] = "tei"
    #: Who answers the closed questions of the pipeline: whether an article is
    #: opinion, which kind it is, how a candidate relates to a story, which
    #: articles of a cluster report one occurrence, whether two stories share a
    #: subject. ``llm`` asks the extraction model with the prompts in
    #: `prompts/`; ``jev`` asks a TypeSafe decision model, which answers typed
    #: questions with probabilities and writes no text. Pair scoring follows
    #: ``reranker_api_format`` instead, so the two can be measured apart.
    decisions_backend: Literal["llm", "jev"] = "llm"
    #: OpenRouter's decisions endpoint, which serves TypeSafe's Jev models.
    jev_api_base: str = "https://openrouter.ai/api/alpha"
    jev_api_key: SecretStr | None = None
    #: A versioned id, never an alias: Jev's probabilities move between
    #: releases, and every threshold read against them was tuned on one.
    jev_model: str = "typesafe/jev-1.14"
    #: Candidates per Jev request when it scores pairs. Each is its own
    #: question against one shared state, so the anchor is paid once; the
    #: cap exists because the model's accuracy falls as the state fills with
    #: material a given question does not need (its vendor's own guidance).
    jev_pair_batch: int = 16
    #: Parallel Jev requests per scoring call. Jev answers in about 0.25 s and
    #: is limited per organisation, not per minute like the hosted reranker.
    jev_concurrency: int = 8
    #: Probability above which Jev's answer counts as yes for the opinion mark
    #: and the subject check. Starting points, retuned on the labelled sets.
    jev_opinion_threshold: float = 0.5
    #: Below this confidence Jev's article kind is not used and the extraction
    #: model is asked instead. On the 260 labelled articles (2026-10-15) Jev
    #: agreed with the labels on 89 %, and on 97 % (182 of 187) where its
    #: confidence was at least 0.8, which covered 72 % of them. Kind decides
    #: what may found a story, so the uncertain quarter goes to the model that
    #: agreed on 93 %.
    jev_kind_min_confidence: float = 0.8
    jev_subject_threshold: float = 0.5
    #: Average-linkage cut, on distance one minus Jev's same-occurrence
    #: probability, at which a discovery cluster (or a debate group) splits.
    #: On the 100 labelled discovery clusters (2026-10-15) 0.9 separated 28 of
    #: 38 mixed clusters and split 1 of 62 genuine ones; 0.8 separated 31 and
    #: split 2.
    jev_partition_cut: float = 0.6
    #: The pair-score thresholds on Jev's scale, the probability that two
    #: articles report one occurrence. With `reranker_api_format = "jev"` they
    #: replace `rerank_threshold`, `cluster_distance_cut`,
    #: `story_attach_threshold` and `commentary_event_min`, which stay the
    #: cross-encoder's: switching the backend back must not leave the
    #: cross-encoder reading Jev's numbers. Chosen on the replays of
    #: docs/evaluations/2026-10-16-jev-decisions.md.
    jev_rerank_threshold: float = 0.3
    jev_cluster_distance_cut: float = 0.85
    jev_story_attach_threshold: float = 0.3
    jev_commentary_event_min: float = 0.2
    llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("UNBUBBLE_LLM_API_KEY", "OPENAI_API_KEY"),
    )
    #: Ask the provider's chat template not to emit a reasoning pass.
    #:
    #: Measured against Qwen3.5-122B on 2026-08-25, same prompt: 8.1s and 1028
    #: output tokens with thinking, **0.5s and 44 without**. Reasoning tokens
    #: bill as output, which is the dearer side, so this is a cost lever as much
    #: as a latency one. `reasoning_effort` is rejected by this gateway, so the
    #: chat-template flag is the only handle.
    #:
    #: Harmless where it is not understood: an unknown key in
    #: `chat_template_kwargs` is ignored by the template rather than rejected,
    #: so a model with no thinking pass simply carries on. Set false if a model
    #: ever needs its reasoning back.
    llm_disable_thinking: bool = True
    #: Sampling, from Qwen's own "Instruct (non-thinking) mode for general
    #: tasks" recommendation. `top_k`, `min_p`, `repetition_penalty` and
    #: `presence_penalty` are not OpenAI parameters -- litellm rejects them as
    #: named arguments, the way it rejects `reasoning_effort` -- so they travel
    #: in `extra_body`, which this gateway accepts.
    #:
    #: Temperature is deliberately *not* set here and stays with the call sites
    #: at 0.2. Qwen suggests 0.7 for general chat; every call this product makes
    #: is schema-constrained extraction or synthesis, where the cost of an
    #: inventive token is a validation failure and a retry.
    llm_top_p: float = 0.8
    llm_top_k: int = 20
    llm_min_p: float = 0.0
    llm_repetition_penalty: float = 1.0
    #: Qwen recommends 1.5 to stop runaway repetition -- a real failure here, not
    #: a hypothetical: a guardrail once caught the output `'srfsrfsrfsrfsr'` as
    #: an unknown outlet. Held at 1.0 by default all the same, because the same
    #: guidance warns that higher values "may occasionally result in language
    #: mixing", and this product validates output language as a hard veto across
    #: three languages. Raise it if repetition shows up; watch the rejection rate
    #: for wrong-language failures when you do.
    llm_presence_penalty: float = 1.0
    #: The commit the running image was built from, stamped by the Dockerfile
    #: from `make deploy`. "unknown" outside a built image.
    git_sha: str = "unknown"
    #: Dagster's own database (run and event storage). Read by `make health` to
    #: inspect the run queue; the application never writes to it.
    dagster_database_name: str = Field(
        default="unbubble_dagster",
        validation_alias=AliasChoices("UNBUBBLE_DAGSTER_DATABASE_NAME", "DAGSTER_POSTGRES_DB"),
    )
    #: Which sampling extras travel with every call. `qwen` sends Qwen's
    #: recommended instruct-mode settings (top_p/top_k/min_p/penalties);
    #: `none` sends only what the call site sets; `auto` picks `qwen` when the
    #: synthesis model's name says Qwen and `none` otherwise. Qwen's
    #: `presence_penalty` 1.0 is not a neutral default for other families.
    llm_sampling_profile: Literal["auto", "qwen", "glm", "none"] = "auto"
    #: How much the model may think. OpenRouter's `reasoning` object: `off`
    #: sends `enabled: false` (fine for DeepSeek, rejected by GLM 5.3 flash,
    #: whose endpoint says reasoning is mandatory); an effort level sends
    #: `effort`. Reasoning tokens are billed as output, so `low` is the cost
    #: default; hosts differ in how faithfully they honour it.
    llm_reasoning: Literal["off", "low", "medium", "high"] = "low"
    #: Overrides every call site's temperature when set. The `glm` profile uses
    #: 1.0 unless this says otherwise (owner's instruction of 2026-08-28,
    #: Z.ai's general advice); the first full run at 1.0 produced degenerate
    #: multilingual text in 28 of 28 stories, so this is the lever to test.
    llm_temperature: float | None = None
    #: OpenRouter routes by price unless told otherwise. Measured 2026-08-28 on
    #: DeepSeek v4 flash: the cheapest host answered a 1.7k-token call in
    #: 1.4 s and a 3k-token structured extraction in ~35 s; `throughput`
    #: picked a host 2.5x the price (still 7x under Qwen) at 0.7 s. Left
    #: unset because the LLM assets now run `llm_concurrency` calls abreast,
    #: which makes latency a wall-clock cost rather than a throughput one.
    #: Set `throughput` if the synthesise lane stops fitting its hour.
    llm_openrouter_provider_sort: Literal["price", "throughput", "latency"] | None = None
    #: Upper bound on tokens a structured call may generate. No schema this
    #: product uses needs more than ~2k; the bound exists for the failure mode
    #: measured on 2026-08-28, where a cheap OpenRouter host answered a
    #: synthesis by trickling tokens for 35+ minutes -- a read timeout never
    #: fires while bytes keep arriving, so `max_tokens` is the only clock.
    #: 12000 rather than the ~2k any schema needs, because on GLM 5.3 flash the
    #: model's mandatory reasoning is billed and *bounded* as output too: a
    #: host that ignores `effort: low` and thinks for 4000 tokens then returns
    #: an empty body, which is what the two empty extractions of 2026-08-28
    #: were. The bound still stops a runaway generation within minutes.
    llm_max_output_tokens: int = 12000
    #: Preferred OpenRouter hosts, tried in order, with fallback to the rest.
    #: Set per model in `.env` from measurements; empty lets OpenRouter route
    #: among the hosts that pass `require_parameters`.
    llm_openrouter_provider_order: list[str] = []
    #: Hosts never used. OpenInference is listed for the empty-body behaviour above.
    #: Hosts never used, set per model in `.env`. Measured 2026-08-28: on
    #: DeepSeek v4 flash, OpenInference returned empty bodies; on GLM 5.3
    #: flash, Together returned the literal placeholder `{"text": "..."}`.
    llm_openrouter_provider_ignore: list[str] = []
    llm_fallback_api_base: str | None = None
    llm_fallback_api_key: SecretStr | None = None
    #: Both stages read `OPENAI_MODEL_NAME` when it is set, so the provider's
    #: base URL and its model name move together -- pointing `OPENAI_API_BASE_URL`
    #: at a different gateway without also changing the model is how you get a
    #: 404 that reads like an outage. Overriding either stage individually still
    #: works through its own `UNBUBBLE_*` name.
    model_synthesis: str = Field(
        default="swiss-ai/apertus-v1.5-70b-thinking",
        validation_alias=AliasChoices("UNBUBBLE_MODEL_SYNTHESIS", "OPENAI_MODEL_NAME"),
    )
    model_extraction: str = Field(
        default="swiss-ai/apertus-v1.5-70b-thinking",
        validation_alias=AliasChoices("UNBUBBLE_MODEL_EXTRACTION", "OPENAI_MODEL_NAME"),
    )
    #: The model that triages syntheses before a human sees them. None means
    #: the synthesis model. A cheap model is fine here: the job is to read
    #: three texts against their sources and say what, if anything, a human
    #: must look at.
    model_review: str | None = None
    #: An LLM triages every fresh synthesis, but launch is fail-closed: nothing
    #: publishes until a human approves it. After the editorial soak this can
    #: be enabled explicitly, at which point only *raised* stories reach the
    #: Telegram queue and clean reviews publish automatically. A missing env
    #: var must never silently opt a deployment into publication.
    review_auto_publish: bool = False
    #: The publication gate, and nothing else: which prompts write a story does
    #: not depend on it (docs/decisions/0024). `reviewed` holds a validated draft
    #: for a person unless `review_auto_publish` is on; `private_alpha` releases
    #: it and keeps the model review advisory. Explicit opt-in, so a missing
    #: variable can never make a deployment publish on its own.
    release_policy: Literal["reviewed", "private_alpha"] = "reviewed"
    #: Stories triaged per synthesise run.
    review_batch_size: int = 100
    #: How many times a raised story is revised -- the writer shown its own
    #: draft and the reviewer's quoted sentences, then reviewed again -- before
    #: a person is asked. The blind retry this replaces never saw the findings
    #: and rarely changed the verdict (docs/decisions/0013). Zero disables it.
    #: One targeted revision round captures almost all fixable findings without
    #: paying for a second full 3-language revise + re-review cycle.
    review_revision_rounds: int = 1
    model_embedding: str = "bge-m3"
    model_reranker: str = "bge-reranker-v2-m3"
    embedding_dim: int = 1024
    #: Characters of article body added to the embedding input, on top of title
    #: and teaser.
    #:
    #: The measured corpus mean is 3147 characters, so 4000 covers most articles
    #: whole while capping the pathological ones -- one page in the corpus runs to
    #: 56k. Roughly 1000 tokens, which is what the benchmark that chose bge-m3
    #: was run at.
    #:
    #: Zero falls back to title and teaser only, which is the mpnet-era input and
    #: the way to reproduce the old behaviour without a code change.
    embedding_body_chars: int = 4000
    #: The most we will read from one response. A page is a few hundred
    #: kilobytes; anything far past that is a mistake or a trap, and nothing we
    #: extract from it would be an article. The cap bounds two things at once:
    #: the memory one fetch can take, and the input to the HTML-scanning
    #: regexes, several of which degrade quadratically on a long tag that never
    #: closes.
    max_response_bytes: int = 8 * 1024 * 1024

    # --- Crawling ----------------------------------------------------------
    user_agent: str = "UnbubbleBot/0.1 (+https://unbubble.ch/bot)"
    #: Sent on inference calls too. Not politeness in this case: Public AI sits
    #: behind Cloudflare, which rejects the default urllib signature with error
    #: 1010. Any honest agent string passes -- we do not need to, and must not,
    #: pretend to be a browser.
    crawl_delay_seconds: float = 2.0
    request_timeout_seconds: float = 20.0

    # --- Legal / retention (docs/legal.md 2.2, open item 4) --------------------
    #: How many times a `teaser_only` article from a free outlet is re-fetched
    #: before we accept the result. A wall does not open on retry, but a thin
    #: or interrupted fetch does, and that failure used to be permanent.
    fulltext_max_attempts: int = 3
    fulltext_retention_days: int = 30

    # --- Throughput and rate limits ---------------------------------------------
    #: Articles fetched per run. Raising this does not make the crawl less
    #: polite -- the per-host rate limiter is unchanged, the run just takes
    #: longer -- but it does let a backlog clear in hours instead of days.
    fetch_batch_size: int = 400
    #: Articles extracted per run (Stage 1) and stories synthesised per run
    #: (Stage 2). Both are model-bound, so these are the cost dials.
    #:
    #: Raised from 40 and 6. The old values were chosen against a limit we were
    #: reading as a token quota; it is 30 requests per minute, and the client now
    #: paces itself to it. Steady state is only ~7 new story members an hour, so
    #: these numbers exist to clear a backlog: at 40/run the 761-article queue
    #: needed 19 hours, at 120 it needs six. A full run is ~120 calls, four
    #: minutes of paced traffic, and about USD 0.28 of inference.
    #: Articles extracted per synthesis-lane run. Was 120 when extraction ran
    #: hourly inside the single job; with two ingest runs an hour feeding it,
    #: the backlog reached 594 on the first afternoon. Extraction costs about
    #: USD 0.002 an article, so 300 is under a dollar a run and the daily spend
    #: cap bounds the worst case.
    extract_batch_size: int = 300
    #: The opinion label for articles that are not story members
    #: (docs/decisions/0012). Sized to clear a day's arrivals in one run:
    #: production fetches about 500 primaries a day, and a backlog that never
    #: drains would leave exactly the weeklies unlabelled, because they arrive
    #: in one burst. The window is the debate window: an opinion piece older
    #: than that can no longer form or join a debate story.
    classify_batch_size: int = 800
    classify_window_days: int = 14
    #: How much of the body the classifier reads after headline and teaser.
    #: The genre of a piece is settled in its first paragraphs; the rest is
    #: cost. Measured mean body is 2542 characters, so this is roughly the
    #: first half of an average article and the whole of a short one.
    classify_lead_chars: int = 1500
    #: Report, perspective or discard for every primary, beside the opinion
    #: label and with the same batch, window and lead (docs/decisions/0023).
    #: About USD 0.13 a day at 884 articles, measured on 2026-09-30. The kind
    #: decides where an article can go: only reports found and grow stories,
    #: only perspectives become commentary and debate voices. So this is not an
    #: off switch any more: with it off, `cluster_stories` fails rather than
    #: placing articles nobody has classified.
    classify_kind: bool = True
    #: Headline gaps repaired per run. One small call each, so this is bounded
    #: by politeness to the provider rather than by cost: the backlog from
    #: earlier prompt versions is a few hundred, and draining it over a few
    #: hourly runs keeps a single run's token spend predictable.
    headline_batch_size: int = 80
    #: Minimum seconds between model calls, and how many times to wait out a
    #: rate limit. Pacing turns a wall of RateLimitErrors into a slightly longer
    #: run, which for a batch pipeline costs nothing; the retries cover the burst
    #: pacing alone cannot, since a shared limit is per account, not per process.
    #:
    #: **0 because the provider changed and this number did not.** It was 2.0,
    #: sized for Public AI's 30 requests a minute, and it silently became the
    #: pipeline's bottleneck once Apertus was swapped out: a story makes ~38
    #: model calls, so a two-second floor imposed ~76 seconds of pure waiting on
    #: every story regardless of how fast the model answered. Probed against
    #: Infomaniak: 12 concurrent calls all returned in 0.2s with no 429 at all.
    #:
    #: Restore a positive value if the fallback provider is ever switched on, or
    #: if `RateLimitError` starts showing up in `llm_call`. The retry path below
    #: is what makes zero safe rather than reckless -- a limit we have not found
    #: is still handled, just discovered rather than assumed.
    llm_min_interval_seconds: float = 0.0
    #: Model calls issued at once where the work is genuinely independent -- the
    #: per-newsroom perspective calls, which are one per outlet per language and
    #: dominate the call count (1251 of 1512 in a measured window, 32 per story).
    #: Each sees exactly one article by design, so they share nothing and their
    #: order does not matter.
    #: Stories synthesised abreast. Each story already fans its per-newsroom
    #: perspectives out over `llm_concurrency` workers, so the ceiling on
    #: simultaneous calls is roughly the product. Measured 2026-08-28 on GLM
    #: through OpenRouter: 3-6 minutes per story sequentially, so a 40-story
    #: batch was a three-hour run; four abreast brings it under the hour.
    synthesis_story_concurrency: int = 4
    llm_concurrency: int = 8
    #: Seconds to wait after a 429, multiplied by the attempt number.
    #:
    #: Its own setting rather than a multiple of `llm_min_interval_seconds`,
    #: which is what it used to be. That coupling was invisible until pacing was
    #: set to zero for a provider that does not need it -- at which point the
    #: backoff silently became zero too, turning the one path that exists to
    #: back *off* into an instant retry against a limit we had just hit. A
    #: measured ceiling exists: 12 concurrent calls pass, 28 return 21
    #: RateLimitErrors.
    llm_rate_limit_backoff_seconds: float = 5.0
    llm_rate_limit_retries: int = 3

    # --- Telegram review bot -----------------------------------------------
    #: Token from @BotFather. Absent means the bot simply does not run.
    telegram_bot_token: SecretStr | None = None
    #: Comma-separated Telegram chat ids allowed to approve. This is the entire
    #: authorisation model, so it is not optional in practice: a bot token is a
    #: public endpoint, anyone who learns the bot's name can message it, and the
    #: buttons publish to a live site. An empty allowlist answers nobody.
    telegram_allowed_chat_ids: str = ""
    #: Recorded as the reviewer on every approval made from a phone, so a
    #: faithfulness average can tell phone taps from desk review later.
    telegram_reviewer: str = "telegram"
    #: Hours of silence before the bot offers the next story unprompted. The bot
    #: was reply-only, which meant the review queue advanced exactly as often as
    #: someone remembered it existed -- and the whole point of reviewing on a
    #: phone is that it happens in the gaps. 0 disables the nudge entirely and
    #: restores reply-only behaviour.
    #:
    #: The clock runs from the reviewer's *last interaction*, not from the last
    #: nudge, so an active session is never interrupted and the next nudge comes
    #: this long after they stop.
    telegram_nudge_hours: float = 4.0
    #: No nudges between these hours, local time. A review queue is not worth
    #: waking anybody for, and a bot that pings at 03:00 gets muted, which costs
    #: more than the nudge gains. A nudge that falls due inside the window is
    #: not skipped -- it waits and fires when the window ends.
    telegram_quiet_from_hour: int = 22
    telegram_quiet_until_hour: int = 8
    #: Which local time the quiet hours mean. Swiss product, Swiss reviewer.
    telegram_timezone: str = "Europe/Zurich"

    @property
    def pair_score_model(self) -> str:
        """The model every cached pair score is stored under: Jev's id when Jev
        scores pairs, else the cross-encoder's. The two scales share no
        thresholds, so a score must never be read back under the other name."""
        if self.reranker_api_format != "jev":
            return self.model_reranker
        from unbubble_core.jev import same_occurrence_version

        return f"{self.jev_model}:{same_occurrence_version()}"

    @property
    def telegram_chat_allowlist(self) -> frozenset[int]:
        ids = (part.strip() for part in self.telegram_allowed_chat_ids.split(","))
        return frozenset(int(part) for part in ids if part)

    # --- Reader statistics (Umami) -----------------------------------------
    #: The self-hosted Umami the site reports to, reached over the compose
    #: network, and a *view-only* Umami account the daily `reader_stats` asset
    #: reads it with (docs/analytics.md). All four or none: absent means the
    #: asset does nothing and the statistics page has nothing to show; half of
    #: them is a deployment that looks configured and reads nothing.
    umami_api_base: str | None = None
    umami_website_id: str | None = None
    umami_username: str | None = None
    umami_password: SecretStr | None = None

    @property
    def umami_configured(self) -> bool:
        return self.umami_api_base is not None

    # --- Synthesis --------------------------------------------------------------

    #: Stories synthesised per run. Was 10, which capped throughput at 240 a day
    #: and made a 97-story backlog a ten-hour drain; the daily spend cap below
    #: is what bounds cost now, so the batch can be sized for latency instead.
    synthesis_batch_size: int = 40
    #: How long to leave a story alone before re-synthesising it because its
    #: sources grew. A breaking story can gain an article every twenty minutes;
    #: without this the same story would be re-synthesised all afternoon and
    #: land back in the review queue each time. Measured over two production
    #: weeks (2026-09-15): 3817 versions for 489 stories, 19 per story, and
    #: 2325 of the 3328 re-writes came within six hours of the previous one, at
    #: about two cents each -- most of the bill. Six hours folds a news day's
    #: burst into two or three versions instead of six; a first synthesis is
    #: never delayed by this, and a false blind-spot claim still does not
    #: outlive a news cycle.
    #:
    #: This is the rule once a story has been on the page for a day. Until
    #: 2026-10-02 it never applied to a story whose sources had grown, so a
    #: growing story was re-written about every hour (112 of 143 re-writes of
    #: released stories inside six hours, docs/evaluations/
    #: 2026-10-02-story-fragmentation.md).
    resynthesis_cooldown_hours: int = 6
    #: The cooldown during a story's first day on the page: the owner's
    #: decision of 2026-10-02 (docs/decisions/0027). A story is reported most
    #: densely in the hours after it breaks, and six hours would leave the
    #: day's reactions under the morning's text.
    resynthesis_cooldown_first_day_hours: int = 2
    #: How long that first day is, counted from the story's first release:
    #: the moment readers first had text that later coverage can outdate.
    resynthesis_first_day_hours: int = 24
    #: Once a story already had this many distinct newsrooms at its previous
    #: synthesis, a single extra newsroom on an already-represented political
    #: side and language region does not justify a full 3-language re-write.
    resynthesis_mature_newsrooms: int = 5
    #: How many new distinct newsrooms a mature story needs before it re-writes
    #: without a new political side or language region.
    resynthesis_mature_min_new_newsrooms: int = 2
    #: Safety ceiling on non-rejected synthesis versions per story at the
    #: current prompt version (counted in one language). Never blocks a story's
    #: first release or a prompt-version backfill. Zero disables the cap.
    resynthesis_max_versions: int = 6

    # --- Disk and backups -------------------------------------------------------
    #: USD the models may spend in one UTC day before the LLM assets stop
    #: starting batches. Steady state is ~3/day; 25 Aug 2026 was 35.71. Zero
    #: disables the guard. See unbubble_core.spend.
    disk_path: str = "/"
    """Filesystem `make health` measures free space on. Inside `ops-monitor`
    the container's own root says nothing about the VPS, so compose mounts the
    host root read-only at /hostfs and points this at it."""
    backup_success_path: str | None = None
    backup_max_age_hours: float = 26.0
    api_ready_url: str | None = None
    """Where `make health` asks the API whether it is ready. Unset on a laptop,
    where no API may be running; compose points `ops-monitor` at the `api`
    service, because a site that hangs raises no exception anywhere and the
    pipeline's own checks all stay green while it does."""

    # --- Spend ------------------------------------------------------------------
    #: In USD since 2026-08-28 (owner's decision): OpenRouter bills in dollars
    #: and reports the exact figure per response, so the ledger keeps the
    #: provider's currency rather than converting it. Rows written before that
    #: date were computed from the USD rate table and are carried unchanged --
    #: within a few percent of the same figure, and marked in the docs.
    llm_daily_spend_cap_usd: float = Field(
        default=25.0,
        validation_alias=AliasChoices(
            "UNBUBBLE_LLM_DAILY_SPEND_CAP_USD", "UNBUBBLE_LLM_DAILY_SPEND_CAP_CHF"
        ),
    )

    # --- Display ----------------------------------------------------------------
    #: Publisher-supplied public preview retained for display and explicitly
    #: limited-scope analysis. The database and API both enforce the same cap.
    teaser_max_chars: int = 400
    quote_max_words: int = 25

    # --- Editorial illustrations (Black Forest Labs EU + Infomaniak S3) --------
    #: Black Forest Labs API key for EU editorial illustrations (`flux-3.1-image`).
    #: Also reads bare `BFL_API_KEY` when `UNBUBBLE_BFL_API_KEY` is unset.
    bfl_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("UNBUBBLE_BFL_API_KEY", "BFL_API_KEY"),
    )
    #: EU regional BFL endpoint so story prompts stay in the EU.
    bfl_api_base: str = "https://api.eu.bfl.ai/v1"
    bfl_model: str = "flux-3.1-image"
    bfl_mode: Literal["fast", "quality"] = "fast"
    #: Public URL prefix served to browsers (Caddy proxies `/illustrations/*`
    #: same-origin to the dedicated Infomaniak S3 container).
    illustrations_public_base: str = "/illustrations"
    #: Dedicated public-read Infomaniak S3 container for WebP illustrations
    #: (separate from the private encrypted `unbubble-db` backup bucket).
    illustrations_s3_endpoint: str = "https://s3.pub2.infomaniak.cloud"
    illustrations_s3_bucket: str = ""
    illustrations_s3_region: str = "us-east-1"
    illustrations_s3_access_key: str = ""
    illustrations_s3_secret_key: str = ""
    #: Optional local directory fallback when `illustrations_s3_bucket` is
    #: empty (e.g. `apps/web/public/illustrations` in local dev).
    illustrations_local_dir: str = ""
    #: Stories illustrated per Dagster run.
    illustrations_batch_size: int = 20
    #: The most pieces one newsroom's reading is written from
    #: (docs/decisions/0030). On the prompt check of 2026-10-03 a 43-piece
    #: newsroom cost a 36k-token prompt per language for a 600-character card,
    #: and its card was asked again with every piece added. All commentary
    #: first, then the reports with the fullest text, newest first; the card
    #: records how many it read, so the page's «aus N Beiträgen» stays true.
    perspective_max_pieces: int = Field(default=8, ge=1)

    # --- Windows ----------------------------------------------------------------
    cluster_window_days: int = 7
    #: How far back to look for articles that still have no vector.
    #:
    #: Deliberately much wider than `cluster_window_days`, and the two are not
    #: the same question. Clustering asks "what is recent enough to be the same
    #: event"; embedding asks "what have we not indexed yet". Keying the second
    #: on the first meant an article discovered more than seven days after
    #: publication was never embedded *and never would be*: the window is on
    #: `published_at`, so it moves away from a late arrival rather than towards
    #: it. Anything not embedded before the window passed it was orphaned
    #: permanently, and an article with no vector cannot be retrieved, so it can
    #: never be a clustering candidate.
    #:
    #: Measured across the first corpus: 54% of WOZ articles and 44% of RTS
    #: articles arrived already older than seven days, against 0% for Blick and
    #: NZZ. It reads as a weekly problem and is really a back-issue problem --
    #: WOZ's feed carries several weeks at once. Any gap in pipeline execution
    #: does the same thing to any outlet.
    #:
    #: Matched to the retention window: there is no point embedding an article
    #: whose text is about to be purged, and no reason to stop short of it.
    #: Embeddings are served locally, so the cost of a wider net is negligible.
    #: Applies to every outlet now, not only the ones measured as weekly. The
    #: cadence split was the right idea aimed at one outlet: WOZ is the only
    #: title marked weekly, so Republik, RTS and the Weltwoche kept the narrow
    #: window and kept being orphaned. Measured, 979 of 5005 articles had no
    #: vector -- Republik 87 of 100, RTS 310 of 535, Weltwoche 191 of 359.
    embed_backfill_days: int = 30
    #: The same look-back for outlets that publish every day. Kept short on
    #: purpose: a daily's back-issues are not a real category, so a wide window
    #: only buys the cost of re-checking thousands of old articles.
    #:
    #: The split is by *measured* cadence, not the seed label, because the label
    #: was wrong where it mattered. `seeds/outlets.yaml` called the Weltwoche a
    #: weekly; it published on all seven weekdays, 32-69 articles each. The WOZ
    #: put 63 of 65 articles on a Thursday. One of those is a weekly and the
    #: other runs a daily online operation under a weekly masthead.
    embed_window_days: int = 7

    # --- Commentary links ---------------------------------------------------
    #: How far outside a story's own date span to look for commentary about it.
    #:
    #: Wider than the clustering window, and for a reason that took a measurement
    #: to see: a commentary attaches to a *subject*, and a subject outlives the
    #: event that occasioned it. The original three days came from event logic --
    #: "one published a month earlier cannot be about an event that had not
    #: happened yet" -- which is true of events and false of running debates. A
    #: federal Vorlage is scheduled months ahead, so a piece arguing about it
    #: before the dailies report a poll is not premature, it is early.
    #:
    #: Measured: the WOZ piece on the Neutralitätsinitiative sits four days
    #: before the earliest member of two published stories about that exact
    #: vote, at cosine 0.691 -- the strongest unlinked WOZ article in the corpus
    #: -- and missed the window by one day. Seven days also covers a weekly's
    #: rhythm, which three never could: a Thursday paper and the following week's
    #: daily coverage of the same debate are always more than three days apart.
    commentary_window_days: int = 7
    #: Cosine floor for "same subject". Measured: a WOZ commentary on the
    #: Neutralitätsinitiative scored 0.63 against the story about the poll, and
    #: 0.13 against an unrelated story, so the band is wide and 0.55 sits in it
    #: without being generous.
    #: Same question as `singleton_connectedness_min` -- "is this about something
    #: the rest of the press is covering" -- so it takes the same measured floor
    #: rather than a separately guessed one. Was 0.55, which happened to be close;
    #: 0.56 is the value the labels support.
    commentary_topic_min: float = 0.56
    #: Reranker floor, confirming the shared subject is real and not shared
    #: vocabulary. The unrelated control scored 0.000.
    commentary_event_min: float = 0.05
    #: Never more than this per story. A story is about an event; a page listing
    #: nine opinion pieces beside five reports has changed what it is.
    commentary_per_story: int = 3
    #: Never more stories than this per commentary, and never two stories of
    #: one occurrence (docs/decisions/0023). A perspective on a subject fits
    #: every story on it, and without a cap one essay would sit beside a whole
    #: week of related events, saying the same thing on each page.
    commentary_stories_per_article: int = 3
    #: Check B of decision 0022 names each candidate's relation to the story
    #: before it is linked, and only ``commentary`` links (docs/decisions/0025).
    #: Similarity alone linked 7 wrong of 30 sampled on a replayed fortnight.
    #: If the provider fails, the story keeps the links it has.
    commentary_check: bool = True
    #: Nearest neighbours to pull per story member, and how many of the pooled
    #: results to spend a reranker call on. A neighbour cap drops only things
    #: that were already far away; the first version capped a *date-ordered*
    #: scan instead, which silently dropped close matches -- including the WOZ
    #: commentary this whole feature exists for.
    commentary_neighbours: int = 20
    commentary_rerank_max: int = 12
    #: Reranker requests one linker run may spend before the remaining stories
    #: wait for the next run, newest first. Bounds the run whatever the cache
    #: holds: on an empty cache 354 open stories times up to 24 requests each is
    #: close to three hours at the hosted pace, which would block every ingest
    #: tick until it finished. 600 requests is about 13 minutes; a warm cache
    #: needs a few dozen.
    commentary_max_requests_per_run: int = 600

    # --- Clustering and the story gate ------------------------------------------
    #: Cosine above which a retrieved pair becomes an edge candidate.
    #:
    #: Retuned for bge-m3 on bodies by sweeping the 72 labelled pairs. F1 peaks at
    #: 0.56, and 0.50 is chosen anyway: this is the *candidate* gate and the
    #: reranker is the precision stage, so the costs are asymmetric. A false
    #: candidate is one cached reranker call and a rejection; a missed candidate
    #: is a story that never forms. At 0.50 recall on the labelled positives is
    #: 1.000 and eight false pairs survive to be rejected downstream; at 0.56 two
    #: genuine pairs are lost outright.
    cluster_similarity_threshold: float = 0.50
    #: Cosine above which two same-language articles are treated as one text.
    #:
    #: Raised from 0.95, which became actively dangerous under bge-m3 on bodies.
    #: Measured over one week: genuine re-headlined duplicates from one outlet sit
    #: at 0.988-0.994, while two *different* French articles about the same event
    #: reached 0.953 and 0.959. At the old cut those would collapse into one
    #: syndication group -- understating the newsroom count, which is the number
    #: the whole product rests on ("7 Artikel, 3 Redaktionen"). 0.97 separates the
    #: two populations with room on both sides.
    syndication_similarity_threshold: float = 0.97
    #: One newsroom re-publishing its own live piece under a new headline and
    #: URL is the same text wearing a new slug, not further coverage. SRF ran
    #: one bus-crash ticker under seven URLs in ten hours; NZZ and watson keep
    #: the article id in the URL across such updates, SRF does not. So a
    #: same-outlet pair inside this many hours that retrieves above
    #: `update_chain_similarity_min` is confirmed as one chain either by a
    #: shared URL article id or by its bodies overlapping at least
    #: `update_chain_body_overlap_min` (Jaccard over word 5-grams). Both are
    #: deterministic and neither can collapse two different pieces about one
    #: event, which a plain cosine bar low enough to catch SRF would: two
    #: different French articles measured 0.953 and 0.959.
    update_chain_hours: int = 48
    update_chain_similarity_min: float = 0.90
    update_chain_body_overlap_min: float = 0.5
    #: Clusters whose members sit mostly in a sport section are not promoted
    #: (docs/project-status.md 10 (open item 11), decided 2026-08-28). The share is of member
    #: URLs, judged by the publisher's own section path -- see `topics`.
    topic_filter_sport: bool = True
    sport_share_threshold: float = 0.5
    story_gate_min_newsrooms: int = 3
    #: The gate for a cluster whose *rated* coverage sits entirely on one side
    #: of the fög scale. Lower on purpose, and the reasoning inverts the main
    #: gate rather than relaxing it.
    #:
    #: Three newsrooms is the right bar for "is there a comparison here". It is
    #: the wrong bar for the case this product is named after: a story two
    #: left-rated titles carried and nobody else is not thin coverage, it is a
    #: measured blind spot, and the standard gate suppressed exactly those --
    #: a bubble is by definition where fewer newsrooms went.
    #:
    #: Two, not one. A single outlet is one newsroom's news judgement, and
    #: "only the Weltwoche reported this" says as much about the Weltwoche as
    #: about the story. Two independent newsrooms on the same side is a pattern.
    story_gate_one_sided_min_newsrooms: int = 2

    # --- Story tracking (docs/decisions/0011) -------------------------------
    #: Cross-encoder score at which a new article joins an existing open story.
    #: Scored against the story's anchors with the min-of-directions rule and
    #: averaged over the closest three, so one spurious 0.98 cannot attach an
    #: article on its own. Calibrated by replaying one production week
    #: (docs/evaluations/2026-09-14-track-then-discover-replay.md): from 0.10 to
    #: 0.30 every step up trades fragments for coherence -- stories mixing two
    #: production events fall 50, 32, 24, 20, 12 while the story count rises
    #: 407 to 487. 0.20 keeps the bus-crash coverage as one 52-article story,
    #: drops a quarter of the mixed stories against 0.15, and is the upper edge
    #: of the plateau the edge threshold was tuned on.
    story_attach_threshold: float = 0.20
    #: How many of a story's founding articles serve as its anchors. The first
    #: release's reporting members, the founding cluster first and then by
    #: publication; before a release, the founding cluster alone. Eight bounds
    #: the reranker cost per candidate; a story with fewer uses all of them.
    story_anchor_size: int = 8
    #: Days after its newest member during which a story still accepts
    #: articles. A closed story never reopens; a later article about the
    #: subject starts a new story. Three days lets a multi-day event keep
    #: growing and stops a story from absorbing its own aftermath a week on.
    story_open_days: int = 3
    #: Days after its *earliest* member during which a story can still grow,
    #: whatever its recent activity. The quiet-period rule alone let rolling
    #: war coverage stay open for a whole replayed week -- a new strike every
    #: day, each scored as the same event as the founding reports -- and grow
    #: to forty articles. A week is the clustering window: nothing older could
    #: have been the same event by the pipeline's own definition.
    story_max_age_days: int = 7
    #: Hours an article may precede a story's founding coverage and still join
    #: it. Measured on production over published stories founded 2026-09-15 to
    #: 2026-09-29 (docs/evaluations/2026-09-29-story-coherence-audit.md):
    #: attachments more than 24 hours earlier than the founding coverage were
    #: 256, and against the founding members 223 of them fail the attachment
    #: bar or were never scored; of the 33 that pass, about four read as the
    #: same event. Inside the day it is a mixture: 117 attachments, of which a
    #: reading of the 49 outside a sport section finds about half to be the
    #: event's own first reports or its vote-day tickers, so a tighter bound
    #: would cost real coverage and is not taken without a replay.
    story_attach_lead_hours: int = 24
    #: A language model confirms that a discovery cluster is one occurrence
    #: before it is minted, and may split it or remove members, never add one
    #: (docs/decisions/0022). Measured on 100 hand-labelled founding clusters
    #: (docs/evaluations/2026-09-30-discovery-merges.md): 28 of 32 mixed
    #: clusters separated, 1 of 56 genuine ones split, against 78 % and 24 %
    #: for the best threshold on the cross-encoder alone. If the provider
    #: fails, the cluster waits for the next run rather than being minted
    #: unchecked.
    discovery_event_check: bool = True
    #: The same model decides how each article tracking proposes relates to
    #: the story, and only `same_event` attaches. The cross-encoder still
    #: proposes; the model only refuses. A candidate the provider could not
    #: judge is held out of discovery for the run, so it cannot found a story
    #: beside the one it may belong to.
    tracking_attachment_check: bool = True
    #: Teaser characters shown to the model per article. Teasers run to a few
    #: hundred characters; a longer one is usually the lead paragraph pasted in.
    confirm_teaser_chars: int = 400

    # --- Debate stories (docs/decisions/0012) ---------------------------------
    #: Opinion pieces that fit no event story form a debate when this many
    #: newsrooms argue one subject. The same bar as an event story: three
    #: voices are a comparison, two are a disagreement.
    debate_min_newsrooms: int = 3
    #: Two newsrooms found a debate when they stand on different measured
    #: sides of the scale (decision 0014). Off, three newsrooms are needed
    #: whatever their sides. Measured 2026-09-16: at the topic floor the
    #: three-newsroom rule formed nothing new while twelve two-newsroom groups
    #: waited, eleven across two sides or two languages.
    debate_two_sides_suffice: bool = True
    #: How far back a debate looks for its voices. Twice the clustering window,
    #: because weeklies argue slowly: a WOZ Thursday answers the week before,
    #: and a seven-day window would hold one issue of it.
    debate_window_days: int = 14
    #: Days after its newest piece during which a debate still takes pieces,
    #: and after its earliest piece after which it takes none. A debate can
    #: run for a month around a vote; it should not run for a season.
    debate_open_days: int = 14
    debate_max_age_days: int = 28
    #: Cosine floor for "same subject" between two opinion pieces, and for a
    #: new piece joining a debate. Higher than `commentary_topic_min` (0.56),
    #: which asks the question of an essay and a report: two essays share
    #: vocabulary the way two reports do not. Measured on 369 unhomed opinion
    #: pieces from one fortnight of production: at 0.56 five groups passed the
    #: gate, two of them grab-bags of general Swiss-economy essays chained
    #: through Le Temps columns; at 0.62 the two grab-bags and a loose AfD trio
    #: fell apart and the genuine pharma-pricing debate (Tages-Anzeiger, WOZ,
    #: Blick) survived; at 0.66 it did not. Debates are rare by construction.
    debate_topic_min: float = 0.62
    #: A language model reads every group that clears the newsroom rule and
    #: keeps only the pieces that argue one concrete question, "should the
    #: CDU work with the AfD?" rather than "the AfD" (docs/decisions/0023).
    #: Subject similarity alone forms topic dumps: two essays on one party,
    #: one country or one industry share vocabulary whatever they argue. If
    #: the provider fails, the group waits for the next run.
    debate_question_check: bool = True

    # --- Single-article stories --------------------------------------------
    #: How far back to look for an article that could stand alone.
    #:
    #: Its own window, because it is its own question. `cluster_window_days`
    #: asks "is this recent enough to be the same event as that" -- seven days,
    #: and correct for clustering. Standing alone has no same-event requirement
    #: at all: a WOZ essay from three weeks ago is still a perspective nobody
    #: else offered, and it is not competing to be the same event as anything.
    #:
    #: Reusing the clustering window is the same mistake `embed_backfill_days`
    #: was created to fix, one question further on, and it cost the same outlet
    #: the same way. Eligible articles, after the fulltext, column and
    #: already-in-a-story filters:
    #:
    #:     window   7d   10d   14d   21d   30d
    #:     WOZ       2     2     9    16    16
    #:     Republik  5     9    21    37    47
    #:
    #: The WOZ pool *is* two at seven days, and both were promoted -- selection
    #: was never the constraint, the window was. 21 days reaches the WOZ maximum
    #: while leaving nine days before `fulltext_retention_days` purges the body,
    #: so a promoted article always still has text to synthesise from. 30 adds
    #: nothing for the WOZ except that risk.
    singleton_window_days: int = 21
    #: Share of an outlet's articles that must *fail* to cluster before its
    #: unmatched pieces can stand alone. Measured: Republik 1.0% and the WOZ 4.6%
    #: against Weltwoche 19.5% and watson 62.6%, so the gap this sits in is wide.
    #:
    #: Keyed on clustering behaviour rather than on the fög bucket, which is what
    #: lets Republik qualify without unbubble inventing a political rating for it
    #: (docs/product.md 1.3), keeps the news outlets out because they cluster normally,
    #: and stops the left/right cut from switching clustering behaviour on or off
    #: as a side effect.
    singleton_cluster_rate_max: float = 0.10
    #: Articles an outlet needs before that share means anything. A rate on four
    #: articles is noise, and a feed that first arrives between two clustering
    #: runs would otherwise read as 0% and qualify.
    singleton_min_articles: int = 20
    #: How strongly a lone article must connect to what non-essayistic outlets are
    #: covering. An essay on the Neutralitätsinitiative, which 87 articles touch,
    #: adds a perspective to a live debate; one on a subject nobody else went near
    #: answers no question the front page is asking. At 0.70 the first corpus
    #: yields 7 from 28 eligible.
    #: Derived from labels rather than chosen, which it was not before: the first
    #: value came from a handful of titles I had just looked at, and 0.70 then
    #: 0.65 were adjusted by eye. `tools/embedding-benchmark/tune_connectedness.py`
    #: scores ten hand-labelled boilerplate items against ten reported pieces
    #: using the live vectors.
    #:
    #: Under bge-m3 on bodies the two populations overlap slightly -- boilerplate
    #: tops out at 0.575, reported bottoms at 0.498 -- so no floor is both clean
    #: and generous. 0.56 keeps 8 of 9 reported pieces and admits exactly one
    #: boilerplate item, `Leser:innenbriefe`, which the recurring-column filter
    #: removes anyway; every *non-recurring* boilerplate item scores below it.
    #: Two cheap layers beat one strict one: 0.58 would be clean on its own and
    #: throw away four reported pieces to get there.
    singleton_connectedness_min: float = 0.56
    #: How many single-article stories a run may create.
    #:
    #: Sized so the front page always has more candidates than it can show, which
    #: is the point of splitting production from selection: the pipeline offers,
    #: the front page chooses, and a producer-side quota must not decide what a
    #: section can hold. At 3 it did exactly that -- `for_the_right` held one
    #: story out of a possible twelve because only three singletons existed that
    #: run, not because selection rejected them.
    #:
    #: Still a cap, because the other end matters too. Each story costs about
    #: USD 0.04 in model calls -- cheaper than a multi-newsroom story, since
    #: perspectives scale with newsrooms and a singleton has one -- so money is
    #: not the constraint; the review queue is. 30 drains the current eligible
    #: backlog in one run and then idles, because a promoted singleton stays the
    #: same story and only genuinely new articles qualify: measured publication
    #: rates put the steady state at roughly five to seven a week.
    singleton_max_per_run: int = 30
    #: How much story history the essayistic rate needs before it is trusted.
    #:
    #: The rate is "share of an outlet's articles that ever joined a story",
    #: read from story membership. The morning after the story table was
    #: rebuilt (2026-09-07) that history was empty, every outlet read as
    #: unclustered except for the one run's own grouping, and the Weltwoche --
    #: 31% clustered a week later -- qualified at 0% and had eight pieces
    #: published as unique perspectives, one of them a four-topic daily digest.
    #: Until the oldest story is this many days old, nothing stands alone.
    singleton_min_history_days: int = 7
    #: Whether a single-voice story may be released without a person reading
    #: it. Off: one article is one newsroom's judgement wearing our badge, and
    #: the automated review compares a synthesis against its sources, which
    #: cannot tell a perspective from a digest. `review_auto_publish` keeps
    #: governing multi-newsroom stories.
    singleton_auto_publish: bool = False

    # --- Front page ---------------------------------------------------------
    #: Hard ceiling on stories per section; the request may ask for fewer. The
    #: per-section *defaults* live in `frontpage.SECTION_CAPS`, sized so the
    #: whole page holds roughly 25-30 stories (owner's decision, 2026-09-02):
    #: the previous page held 133 and read as ten front pages glued together,
    #: and with ~25 stories publishing a day it was also 90% identical the next
    #: morning. Fewer at once is what makes daily change visible at all.
    frontpage_section_cap: int = 12
    #: How old a story may be and still compete for the page. A hard window,
    #: not a decay: prestige and breadth outlive the recency term by design, so
    #: without a cut-off a strong two-week-old story lingers indefinitely and
    #: the page reads as abandoned. 72 hours keeps "what is Switzerland reading
    #: now" literal. Measured from `StorySummary.active_at`, the time since which
    #: `story_gate_min_newsrooms` newsrooms have been writing about the story,
    #: not from its first publication (docs/decisions/0017).
    frontpage_max_age_hours: float = 72.0
    #: How old a story may be and still fill a scarce row: a measured blind
    #: spot, a single voice, a debate. Those rows may reach past the 72-hour
    #: window because their pools refill on weekly cadences at best, but not
    #: for ever: with no limit the page showed blind spots 38 to 52 days old and
    #: a debate of 74 days beside that morning's news (2026-12-10, 3,290
    #: published stories).
    #: Thirty days because a debate is dated by its first piece and is up to two
    #: weeks old when its third newsroom speaks, so a fortnight would retire
    #: most debates the day they form. Measured from `active_at`, like the
    #: window. docs/decisions/0036.
    frontpage_scarce_max_age_days: float = Field(default=30.0, gt=0.0)
    #: If the fresh pool falls below this, the page falls back to the newest
    #: stories regardless of the window. A pipeline outage or a quiet weekend
    #: must degrade to "slightly older news", never to a thin front page --
    #: sized to the page budget (~28 stories), not below it: at 12 the first
    #: stale morning served a half-empty page, which read as broken rather
    #: than as quiet.
    frontpage_min_pool: int = 28
    #: Minimum number of stories from the last day in the selected front-page
    #: pool when that many have been released. Balance still chooses the rest,
    #: and scarce blind-spot/unique entries are protected when older generic
    #: entries are replaced. Without a floor, reach and outlet quality can keep
    #: yesterday's broad stories ahead of every smaller event published today.
    frontpage_fresh_min: int = 10
    #: What "fresh" means for the minimum above. Separate from the general 72h
    #: eligibility window: that window prevents an abandoned page, while this
    #: one guarantees that a healthy pipeline is visibly moving. Also measured
    #: from `active_at`.
    frontpage_fresh_max_age_hours: float = 24.0
    #: Weight of the day-seeded jitter added to relevance when selecting which
    #: stories reach the page. Deterministic per (story, day): the page is
    #: stable across reloads within a day and rotates comparable candidates
    #: between days, statelessly. 0.25 against a relevance range of ~2.5 moves
    #: mid-ranked candidates without ever dethroning a clear leader. 0 disables.
    frontpage_daily_jitter: float = 0.25
    #: How many *centre-plus-one-side* stories the better-supplied side may show
    #: per story the other side contributes. 1.0 is parity; raise it to carry
    #: more of the news at the cost of a tilt; a huge value disables the cap.
    #:
    #: Applied only to `left_lean`/`right_lean`, never to `left_only`/
    #: `right_only`, and that restriction is the whole design. The blind-spot
    #: classes are *inverse* indicators -- a left-only story is what feeds "the
    #: right is not covering this" -- so capping them against each other
    #: withholds left content because of what the centre happened to cover. That
    #: was tried, recorded and reverted twice; the second time, on a corpus of 9
    #: left-only and 2 right-only stories, it cut the left to 3.
    #:
    #: The lean classes have no such inversion: centre+left and centre+right are
    #: the same kind of thing with the side swapped, and their ratio is what a
    #: reader experiences as the page's slant. Measured 2026-08-25: 100
    #: centre+right against 2 centre+left published, which is why relevance
    #: ranking alone put 60 right-bearing stories on the page against 20
    #: left-bearing.
    #:
    #: The opposing side's *whole* contribution counts as the allowance, not just
    #: its lean stories -- a left-only story shows the reader a left voice just
    #: as a centre+left one does, and with `left_lean` at 2 nationally, pairing
    #: lean against lean alone would leave almost no news on the page.
    frontpage_lean_ratio: float = 2.0
    #: How old the hero may be. Relevance alone can lead with a four-day-old
    #: story, because prestige and breadth outlive the recency term by design --
    #: and a front page headed by last week reads as abandoned however good the
    #: story is. If nothing qualifies the best of any age still leads: a quiet
    #: news day is not an error state. Measured from `active_at`.
    frontpage_lead_max_age_hours: float = 24.0
    #: Hours for a story's recency term to halve. Roughly a day and a half, so
    #: yesterday's news is still worth half of today's and last week's is
    #: negligible -- which is what keeps the page changing hourly without
    #: throwing away a good story the moment something newer arrives. Decays
    #: from `active_at`.
    frontpage_recency_half_life_hours: float = 36.0
    #: Newsrooms at which the "how mainstream is this" term saturates.
    #:
    #: Verified against the distribution rather than assumed: 93.7% of stories
    #: reach at most 7 newsrooms and 97.7% at most 8, so the curve genuinely
    #: flattens here and the term stops discriminating beyond it. One newsroom
    #: against four is niche against national; eight against eleven is noise.
    frontpage_reach_full: int = 8
    #: Weights for the relevance score: recency, quality, reach. They need not
    #: sum to 1; only their ratios matter.
    frontpage_weight_recency: float = 1.0
    frontpage_weight_quality: float = 0.7
    frontpage_weight_reach: float = 0.8
    #: How much higher a story ranks within its section when the story page
    #: lists commentary labelled «Einordnung»: its fit counts as `1 + this` times
    #: itself for the order of the row, never for which section it is in or
    #: whether it reaches the page (docs/decisions/0029). Zero switches the
    #: lift off.
    frontpage_commentary_lift: float = Field(default=0.15, ge=0.0)
    #: What an unrated outlet contributes to the quality term.
    #:
    #: The median of the rated population, which is what "neutral" has to mean
    #: for the word to be doing any work. Measured over the ten rated outlets:
    #: range 0.500 to 0.790, median 0.705, mean 0.676.
    #:
    #: It was 0.5, which is not neutral -- it is the *minimum*, exactly the score
    #: of the lowest-rated outlet we track. So SRF, RTS and RSI were being ranked
    #: as poorly as the weakest rated title, which is the penalty this setting
    #: exists to prevent and which its own comment claimed to avoid. Found by
    #: asking whether the number was derivable rather than by reading the
    #: comment, which was confident and wrong.
    frontpage_quality_when_unrated: float = 0.705
    #: Where the fög scale is cut into left / centre / right for display.
    #:
    #: A presentation choice, not a finding, and stated as such on the
    #: methodology page: fög publishes a position on a -100..+100 scale and says
    #: nothing about where a label should start.
    #:
    #: At +/-15 the eight measured titles fall out as (fög factsheet 2026; the
    #: 2023 study's values differ by at most four points and bucket the same):
    #:
    #:     left    WOZ -80
    #:     centre  blick.ch -12, tagesanzeiger.ch -8, letemps.ch -6,
    #:             RTS -2, SRF 0
    #:     right   nzz.ch +20, Weltwoche +56
    #:
    #: Which is defensible -- calling a title six points from zero "left-leaning"
    #: was always generous -- and has one hard consequence worth knowing: **only
    #: one tracked title is left of the cut.** A left-only story needs two rated
    #: newsrooms on the same side, so under this threshold no left-only story can
    #: exist and the section that shows them stays empty until a second
    #: left-of-15 outlet is tracked. That is an honest empty section rather than a
    #: broken one, but it is a product decision, not a rounding detail.
    lean_left_max: float = -15.0
    lean_right_min: float = 15.0
    #: fög-scale gap at which a story is marked contested. Big Swiss stories
    #: measured around 31 on the 2023 values (blick -14 to nzz +17; 32 on the
    #: 2026 ones), so 40 requires one of the actual poles -- WOZ at -80 or
    #: Weltwoche at +56 -- to be involved.
    lean_contested_spread: float = 40.0

    # --- Clustering thresholds and the reranker ---------------------------------
    #: Nearest neighbours fetched per article when building the sparse graph.
    cluster_neighbours: int = 30
    #: Cosine floor for *retrieval*. Generous on purpose: the cross-encoder
    #: does the discriminating, so this only has to avoid losing candidates.
    cluster_blob_threshold: float = 0.45
    #: Cross-encoder score above which two candidates are the same event.
    #: Measured: real pairs average 0.835, junk pairs 0.032.
    #: Tuned on 72 hand-labelled pairs sampled across the score bands and
    #: reweighted to the real distribution: F1 peaks near 0.05 and is flat to
    #: about 0.20. 0.15 sits inside that plateau, slightly precision-leaning.
    rerank_threshold: float = 0.15
    #: Candidates scored per article in one request to the reranker. Mirrors
    #: `Reranker.BATCH`: the account limits requests per minute, not documents,
    #: and the texts are title plus teaser, so a request carries many.
    rerank_batch: int = 128
    #: Infomaniak documents a general ceiling of 60 API requests/minute. Keep
    #: a small margin for health probes and another process sharing the token;
    #: local TEI calls are not paced.
    reranker_min_interval_seconds: float = 1.3
    #: A 429 can still occur when another process uses the same account, and a
    #: hosted gateway answers 502 now and then (twice in one linker step on
    #: 2026-09-15). Retry that request locally, with an escalating wait,
    #: instead of making Dagster restart the whole asset and repay every
    #: uncached score from the rolled-back transaction. The names say "rate
    #: limit" for history; the same schedule covers every transient answer.
    reranker_rate_limit_backoff_seconds: float = 10.0
    reranker_rate_limit_retries: int = 3
    #: Average-linkage cut used to split each blob, in reranker distance
    #: (1 - score), NOT cosine. Splitting on cosine undid the reranker's work.
    cluster_distance_cut: float = 0.90
    #: A real story across eleven outlets in a week is a handful of articles.
    #: Anything larger is a catch-all and is split further or dropped.
    cluster_max_size: int = 15

    # --- Observability -----------------------------------------------------
    sentry_dsn: SecretStr | None = None
    #: Outside `local`, a missing Sentry DSN fails settings validation unless
    #: this is set: no error tracking is a decision to make out loud, not a
    #: default to fall into (docs/project-status.md 10 (open item 6)).
    allow_missing_sentry: bool = False

    @model_validator(mode="after")
    def _guards(self) -> "Settings":
        """Misconfiguration fails at startup, never at the first request.

        Every clause here is a failure that once happened silently: a blank env
        var falling back to a localhost default and reading as "the service is
        down"; a fallback provider installed without a key; a review bot with
        nobody allowed to talk to it.
        """
        if self.environment != "local":
            for name in ("database_url", "qdrant_url", "embeddings_api_base", "reranker_api_base"):
                value = str(getattr(self, name))
                if "localhost" in value or "127.0.0.1" in value:
                    raise ValueError(
                        f"{name} points at localhost in environment={self.environment!r}"
                    )
            # A published default credential is harmless in development and a
            # real exposure anywhere else, and the failure mode without this is
            # silence: the deployment works, so nobody discovers the password
            # is the one in the repository until someone else does.
            if _password_of(self.database_url) == DEV_DATABASE_PASSWORD:
                raise ValueError(
                    f"database_url still uses the development password in "
                    f"environment={self.environment!r}; set UNBUBBLE_DATABASE_URL"
                )
            if self.sentry_dsn is None and not self.allow_missing_sentry:
                raise ValueError(
                    "no sentry_dsn outside local; set UNBUBBLE_SENTRY_DSN or "
                    "UNBUBBLE_ALLOW_MISSING_SENTRY=true to run unreported on purpose"
                )
        if self.reranker_api_format == "jev":
            # One switch moves every threshold read against a pair score to
            # the scale that produced it (see `jev_rerank_threshold`).
            self.rerank_threshold = self.jev_rerank_threshold
            self.cluster_distance_cut = self.jev_cluster_distance_cut
            self.story_attach_threshold = self.jev_story_attach_threshold
            self.commentary_event_min = self.jev_commentary_event_min
        if self.llm_fallback_api_base is not None and self.llm_fallback_api_key is None:
            raise ValueError("llm_fallback_api_base is set without llm_fallback_api_key")
        if self.telegram_bot_token is not None and not self.telegram_chat_allowlist:
            raise ValueError("telegram_bot_token is set but telegram_allowed_chat_ids is empty")
        umami = {
            "umami_api_base": self.umami_api_base,
            "umami_website_id": self.umami_website_id,
            "umami_username": self.umami_username,
            "umami_password": self.umami_password,
        }
        if any(v is not None for v in umami.values()) and not all(
            v is not None for v in umami.values()
        ):
            missing = ", ".join(k for k, v in umami.items() if v is None)
            raise ValueError(f"Umami reader statistics are half configured; missing {missing}")
        return self

    # --- API ---------------------------------------------------------------
    #: How long a read may be reused. Matched to the pipeline cadence rather
    #: than guessed: between two runs every request produces the same page, and
    #: the frontend's own stale-while-revalidate window is already 300s, so a
    #: shorter value here would only make the two disagree.
    api_cache_seconds: int = 300
    api_cors_origins: list[str] = ["http://localhost:3000"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor. Use this rather than instantiating ``Settings``."""
    return Settings()
