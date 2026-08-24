"""Runtime configuration. Every value comes from the environment or ``.env``."""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+psycopg://unbubble:unbubble@localhost:5432/unbubble"),
    )
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "articles"

    # --- Inference (litellm in front of Infomaniak, see CLAUDE.md 4.2) -----
    #: Also accepts the plain OPENAI_* names, because that is what an
    #: OpenAI-compatible gateway hands you and what ends up in .env.
    llm_api_base: str = Field(
        default="https://api.infomaniak.com/1/ai",
        validation_alias=AliasChoices("UNBUBBLE_LLM_API_BASE", "OPENAI_API_BASE_URL"),
    )
    #: Embeddings are self-hosted (see docs/decisions/0002); generation is not.
    embeddings_api_base: str = "http://localhost:8080"
    #: Cross-encoder that decides "same event?" for retrieved candidate pairs.
    reranker_api_base: str = "http://localhost:8081"
    llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("UNBUBBLE_LLM_API_KEY", "OPENAI_API_KEY"),
    )
    llm_fallback_api_base: str | None = None
    llm_fallback_api_key: SecretStr | None = None
    model_synthesis: str = "swiss-ai/apertus-v1.5-70b-thinking"
    model_extraction: str = "swiss-ai/apertus-v1.5-70b-thinking"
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

    # --- Crawling ----------------------------------------------------------
    user_agent: str = "UnbubbleBot/0.1 (+https://unbubble.ch/bot)"
    #: Sent on inference calls too. Not politeness in this case: Public AI sits
    #: behind Cloudflare, which rejects the default urllib signature with error
    #: 1010. Any honest agent string passes -- we do not need to, and must not,
    #: pretend to be a browser.
    crawl_delay_seconds: float = 2.0
    request_timeout_seconds: float = 20.0

    # --- Legal / retention (CLAUDE.md 2.2, open item 4) --------------------
    fulltext_retention_days: int = 30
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
    #: minutes of paced traffic, and about CHF 0.28 of inference.
    extract_batch_size: int = 120
    #: Headline gaps repaired per run. One small call each, so this is bounded
    #: by politeness to the provider rather than by cost: the backlog from
    #: earlier prompt versions is a few hundred, and draining it over a few
    #: hourly runs keeps a single run's token spend predictable.
    headline_batch_size: int = 80
    #: Minimum seconds between model calls, and how many times to wait out a
    #: rate limit. The provider allows 30 requests per minute, so one call every
    #: two seconds is the sustainable rate; pacing to it turns a wall of
    #: RateLimitErrors into a slightly longer run, which for a batch pipeline
    #: costs nothing. The retries cover the burst that pacing alone cannot: a
    #: shared limit is per account, not per process.
    llm_min_interval_seconds: float = 2.0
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
    def telegram_chat_allowlist(self) -> frozenset[int]:
        ids = (part.strip() for part in self.telegram_allowed_chat_ids.split(","))
        return frozenset(int(part) for part in ids if part)

    synthesis_batch_size: int = 10
    #: How long to leave a story alone before re-synthesising it because its
    #: newsroom set grew. A breaking story can gain a newsroom every twenty
    #: minutes; without this the same story would be re-synthesised all
    #: afternoon and land back in the review queue each time. Three hours is
    #: long enough that a burst settles into one re-run, short enough that a
    #: false blind-spot claim is not served for a whole news cycle.
    resynthesis_cooldown_hours: int = 3
    teaser_max_chars: int = 200
    #: Whether preview image URLs are served to browsers at all. Capture is
    #: always on -- a stored URL is not a reproduction -- but display is a
    #: separate decision, because a press photograph has none of the brevity
    #: protection that covers a headline. Must be confirmed with counsel before
    #: launch (CLAUDE.md 2, Phase 6).
    display_preview_images: bool = True
    quote_max_words: int = 25

    # --- Clustering & story gate ------------------------------------------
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

    # --- commentary links ---------------------------------------------------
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
    #: Nearest neighbours to pull per story member, and how many of the pooled
    #: results to spend a reranker call on. A neighbour cap drops only things
    #: that were already far away; the first version capped a *date-ordered*
    #: scan instead, which silently dropped close matches -- including the WOZ
    #: commentary this whole feature exists for.
    commentary_neighbours: int = 20
    commentary_rerank_max: int = 12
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

    # --- single-article stories --------------------------------------------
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
    #: (CLAUDE.md 1.3), keeps the news outlets out because they cluster normally,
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
    #: CHF 0.04 in model calls -- cheaper than a multi-newsroom story, since
    #: perspectives scale with newsrooms and a singleton has one -- so money is
    #: not the constraint; the review queue is. 30 drains the current eligible
    #: backlog in one run and then idles, because a promoted singleton stays the
    #: same story and only genuinely new articles qualify: measured publication
    #: rates put the steady state at roughly five to seven a week.
    singleton_max_per_run: int = 30

    # --- front page ---------------------------------------------------------
    #: Stories shown per section. Ten sections, so at most 120 on the page.
    frontpage_section_cap: int = 12
    #: How old the hero may be. Relevance alone can lead with a four-day-old
    #: story, because prestige and breadth outlive the recency term by design --
    #: and a front page headed by last week reads as abandoned however good the
    #: story is. If nothing qualifies the best of any age still leads: a quiet
    #: news day is not an error state.
    frontpage_lead_max_age_hours: float = 24.0
    #: Hours for a story's recency term to halve. Roughly a day and a half, so
    #: yesterday's news is still worth half of today's and last week's is
    #: negligible -- which is what keeps the page changing hourly without
    #: throwing away a good story the moment something newer arrives.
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
    #: At +/-15 the eight measured titles fall out as:
    #:
    #:     left    WOZ -79
    #:     centre  blick.ch -14, letemps.ch -10, tagesanzeiger.ch -9,
    #:             RTS -3, SRF -1
    #:     right   nzz.ch +17, Weltwoche +59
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
    #: measured around 31 (blick -14 to nzz +17), so 40 requires one of the
    #: actual poles -- WOZ at -79 or Weltwoche at +59 -- to be involved.
    lean_contested_spread: float = 40.0
    #: How far shared named entities may lift an embedding score. Measured to
    #: NOT help and disabled by default: hard negatives share entities by
    #: construction, so the boost lifts false pairs as much as true ones
    #: (docs/decisions/0002). Kept because it is cheap to re-test.
    cluster_entity_boost: float = 0.0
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
    #: Candidates scored per article in one call to the reranker.
    rerank_batch: int = 32
    #: Turn off to fall back to raw cosine edges. Kept because the reranker is
    #: the one component that needs a second service to be running.
    rerank_enabled: bool = True
    #: Average-linkage cut used to split each blob, in reranker distance
    #: (1 - score), NOT cosine. Splitting on cosine undid the reranker's work.
    cluster_distance_cut: float = 0.90
    #: A real story across eleven outlets in a week is a handful of articles.
    #: Anything larger is a catch-all and is split further or dropped.
    cluster_max_size: int = 15

    # --- Observability -----------------------------------------------------
    sentry_dsn: SecretStr | None = None

    # --- API ---------------------------------------------------------------
    api_cors_origins: list[str] = ["http://localhost:3000"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor. Use this rather than instantiating ``Settings``."""
    return Settings()
