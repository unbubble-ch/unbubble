# Architecture

How unbubble works, from a feed URL to a published trilingual story. This is the
document to read before changing the pipeline, the data model or the synthesis
prompts.

**The section numbers are load-bearing.** Sections 4 to 7 are lifted unchanged
out of the old `CLAUDE.md` handover document, keeping their original numbering,
because roughly 170 comments in the Python, TypeScript and YAML source cite
them by number. A citation reading `CLAUDE.md 4.4` means section 4.4 here. Do
not renumber a section; add a lettered one (`8.2b` is the precedent) if
something genuinely new needs a home.

The other halves of the same handover live in
[`product.md`](product.md) (what unbubble is and what the pages must do),
[`legal.md`](legal.md) (why the two-store split exists),
[`sources.md`](sources.md) (which outlets, rated how) and
[`project-status.md`](project-status.md) (where the phases stand).
Decisions that were genuinely open are recorded one per file in
[`decisions/`](decisions/); measurements that settled a question are in
[`evaluations/`](evaluations/).

---

## 4. Architecture

```
Dagster (scheduled assets, hourly)
 ├─ rss_poll          new article URLs + teasers from RSS/Atom feeds
 ├─ sitemap_poll      same, from Google News sitemaps and sitemap indexes
 │                    (primary path for several outlets, not a fallback)
 ├─ fetch_fulltext    trafilatura extraction (free articles only,
 │                    robots.txt respected, paywall = teaser only)
 ├─ normalize_dedupe  syndication detection
 ├─ embed             multilingual embeddings into Qdrant
 ├─ cluster_stories   rolling 7-day window: retrieve, rerank, group
 ├─ story_gate        ≥3 newsrooms -> promote to story (2 if one-sided)
 ├─ link_commentary   topically related non-coverage, counted nowhere
 ├─ discover_debates  opinion pieces no event claimed -> debate stories
 ├─ thread_stories    stories of one evolving subject -> one named subject
 ├─ extract_article   Apertus structured extraction (Stage 1), story members only
 ├─ synthesize        Apertus trilingual synthesis (Stage 2), 3 calls per story
 └─ retention_purge   nightly full-text purge

Postgres   system of record (everything except vectors)
Qdrant     vectors only, fully rebuildable (derived data, no backup needed)
FastAPI    read API, display-safe schemas only
Nuxt 4     trilingual frontend
Caddy      reverse proxy, automatic TLS
Docker Compose on one Infomaniak VPS
```

### 4.1 Why Dagster and not Celery

The workload is a scheduled, dependency-ordered, retryable batch pipeline, not user-triggered async jobs. Dagster's asset model provides schedules, retries, lineage, observability, date partitioning, and backfills ("re-cluster last week with new thresholds") out of the box. Backfills are used constantly during tuning; hand-rolling them is worse than running Dagster's three containers. If request-triggered background work in FastAPI ever appears, use `arq` or FastAPI BackgroundTasks. Do not introduce Celery.

### 4.2 Inference

Do not self-host models. Use the Infomaniak AI API (OpenAI-compatible) for Apertus and embeddings, with the Public AI Inference Utility configured as a fallback provider. litellm sits in front of all LLM and embedding calls so providers and models are config, not code. Apertus 70B for Stage 2 synthesis (low volume, nuance matters), Apertus 8B or Apertus Mini for Stage 1 extraction and cheap classification (opinion vs report, topic tags). Cost at MVP volume (roughly 30 stories/day x 3 languages x ~4k input tokens) is trivially small; do not prematurely optimize.

### 4.3 Embeddings

Cross-language clustering is the riskiest technical component: a German and a French article about the same event must land close in vector space.

**What runs** (`docs/decisions/0002`): `bge-m3` at 1024 dimensions over title, teaser and the first 4000 characters of body, served by OVHcloud's `/api/text2vec`. `Settings.model_embedding`, `Settings.embedding_dim` and `Settings.embedding_body_chars` are the authority.

It was not the first choice. The original benchmark picked `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` at 768 dimensions on title and teaser, and the rest of this section is why that was right at the time and why it stopped being right.

Two findings from the benchmark are worth carrying forward:

- **Every candidate model retrieved perfectly at k=30**, which is what the pipeline actually queries. Choosing on recall would have optimised a number the architecture never consults. The differentiator was *separation* — the gap between the weakest true pair and the strongest false one, i.e. the room a threshold has to live in. mpnet's is +0.046; BGE-M3's is negative; the e5 models push everything into 0.77–0.88, where a 0.02 threshold error flips the whole system.
- **Hard negatives carry the experiment.** Without pairs that share entities but not events — two different Trump stories — a model that maps all political coverage into one blob scores perfectly and is useless.

Infomaniak's own embedding offering was not benchmarked: it needs an API key we do not have. litellm fronts the call, so switching is config plus one re-embedding backfill.

**Re-run and answered (2026-08-24), and the answer reverses the choice.** With 3440 of 5005 articles now carrying a body, `bge-m3` on title+teaser+body beats mpnet on title+teaser at every measure — best F1 0.929 against 0.854 on the harder 72-pair labelled set. Body text helps both models, so the input matters more than the architecture; the decisive combination is body text *and* a window that can read it.

The sharper finding is about a feature that did not exist when the benchmark was first run. Ranking boilerplate against reported pieces by cosine, mpnet on title+teaser puts substance above boilerplate in **3 of 12** comparisons — the ordering is inverted, with a free-tickets notice scoring 0.863 above every real article — while bge-m3 with bodies gets **12 of 12**. That is what put junk at the top of every singleton-selection experiment, and it corrupts `connectedness` and `commentary_topic_min` rather than any same-event threshold.

**Switching cost a retune, not a config swap**, which is why it waited: every threshold tuned against mpnet had to move with it — `cluster_similarity_threshold` (0.52 → 0.50), `cluster_blob_threshold`, `syndication_similarity_threshold` (raised from 0.95, which became actively dangerous on bodies), `commentary_topic_min` and `singleton_connectedness_min`. Each carries its own sweep in a comment beside it in `config.py`. Details and the numbers in `docs/decisions/0002`.

### 4.4 Clustering

Rolling 7-day window over a sparse kNN graph from Qdrant. Thresholds are config values. Clusters are disposable and recreated by backfills; published stories are stable (see data model).

**Track first, discover second** ([decision 0011](decisions/0011-track-then-discover.md)). Before any cluster is built, every article in the window that belongs to no story is tested against the *open* stories: Qdrant proposes the stories whose members it retrieves, and the cross-encoder scores it against each story's **anchors** — the reporting members of its first release — both directions, averaged over the three closest. It joins its single best story at or above `story_attach_threshold`, or none. Until the first release exists the anchors are the founding cluster alone, and inside a release the founders are taken first: an attached article must never become the bar the next one is measured against, because that is how a factory fire at Lucens turned into a Super League round-up of 71 articles in five hours ([audit](evaluations/2026-09-29-story-coherence-audit.md)). Fragments joining a story minted in the same run are held to its founders for the same reason. An article published more than `story_attach_lead_hours` (24) before a story's founding coverage is not offered to it: it had that day to found or join a story, and nine in ten such attachments were a neighbouring event. Only what attached nowhere is clustered, so a discovery cluster holds articles about events no story covers yet. A story is open while its newest member is younger than `story_open_days` and its earliest younger than `story_max_age_days`; a closed story never reopens, and a later article about the subject starts a new story. Clustering, tracking and the gate see one article per text: syndicated copies and a newsroom's own re-headlined versions (`update_chain_edges`) follow their primary into the membership. A stored body is evidence of which text an article is only when it names something the headline names: extraction sometimes stores a comment policy, a promo or an author box instead, 41 Weltwoche pages shared one, and two Blick videos sharing a promo put a SpaceX launch into the neutrality-vote story as a "copy".

**A language model confirms membership, because the cross-encoder cannot** ([decision 0022](decisions/0022-confirm-membership.md)). On a headline and a teaser the cross-encoder scores two occurrences of one kind (two fires, two credit votes, explosives in a Swiss village and at an English air base) as the same event often enough that about a third of published founding clusters joined two events, and no cut or linkage rule separated them without splitting a quarter of the genuine ones ([evaluation](evaluations/2026-09-30-discovery-merges.md)). With `discovery_event_check` the model partitions each cluster into occurrences before it is minted; with `tracking_attachment_check` it names each proposed attachment `same_event`, `new_event`, `commentary` or `different_event`, and only the first attaches. It can only refuse what the embeddings and the cross-encoder proposed. Verdicts are stored with their reasons (`cluster_check`, `attachment_check`) and asked once; separations a verdict made are honoured by the next run's grouping; a failed call means the work waits, never that it goes through unchecked. A report check B calls `commentary` on an open story is kept out of discovery, because by that verdict it reports no occurrence of its own; released to it, such reports founded four duplicates of the Parmelin resignation on 2026-10-02 ([evaluation](evaluations/2026-10-02-story-fragmentation.md)). It is linked to that story as commentary instead, labelled «Einordnung» like a perspective and within the same caps ([decision 0027](decisions/0027-one-story-per-occurrence.md), the owner's, 2026-10-02): the verdict is stored in `attachment_check` whatever the story's status, and `link_commentary` reads it (`commentary.placed_reports`) once the story is published, so a verdict reached while the story was a candidate waits rather than being lost. A candidate whose complete first draft set is waiting for its review takes no new members for one run (`tracking.hold_for_first_review`): they are held, not clustered, and join on the next run.

**A follow-up is its own story, and names the story it follows** ([decision 0028](decisions/0028-related-stories.md), the owner's, 2026-10-03). When one of a new story's founding reports was called `new_event` against an earlier story before the founding, `story_gate` records the earlier story in `story_follow_up` (`clustering/follow_ups.py`): from stored verdicts, with no model call, the story most founders point at, once and never replaced. The story page lists the predecessor under «Vorgeschichte» and up to three later stories under «Wie es weiterging»; the front page does not change. Which stories a page names is decided when it is read (`unbubble_core.follow_ups`): a merged story stands for its keeper, only published stories are named, never the page's own story, a predecessor is older and a follow-up newer than the page's story. Neither story's members, slug or releases change. Stories founded before the gate wrote these rows are linked by `ops link-follow-ups`.

**A subject that keeps producing stories is one block on the front page** ([decision 0032](decisions/0032-evolving-subjects.md), the owner's, 2026-10-05). `thread_stories` (`clustering/threads.py`) groups stories into subjects. Evidence already stored proposes a link: a follow-up, or at least half of a story's founders placed by check B (`commentary` or `same_event`) on another story before the founding, both read through merges. A model then confirms each new link once from both stories' founding headlines (`confirm_subject.md`, stored in `subject_check`), because check B's `new_event` joined a Korean mine explosion to a missile test two days later. A subject only grows; two that a new link connects become one, the older keeping its id and name. Once a subject has two published stories it is named, once and never again, in each language from that language's headlines (`thread_label.md`, with one retry told why a name was refused); a subject without all three names is not shown. On the front page (`frontpage.subject_blocks`), two or more stories of one named subject that reached the page leave the ordinary sections and render as one row of a band under «Breit berichtet», newest first and dated; the lead itself never joins a block. Any subject step the balanced selection put on the page anchors its row, which then shows the subject's latest steps, those that did not win a place included ([decision 0034](decisions/0034-subjects-anchored-on-a-step.md)). A story in a subject takes its «Vorgeschichte» and «Wie es weiterging» from the subject's chronology, in the row's order (`follow_ups.subject_neighbours`), so the story page and the row never disagree; a story in no subject keeps its follow-up links.

**Where an article may go is its kind** ([decision 0023](decisions/0023-article-kind.md)). `classify_kind` labels every primary `report`, `perspective` or `discard` before `cluster_stories` runs, which depends on it. Only a report is tracked into a running story or stands alone as a singleton. Reports and perspectives are clustered, and a new story needs at least one report among its founders: a perspective found beside them counts towards the newsroom gate only when check B, asked before the story exists (`confirm.check_founding`, verdicts in `founding_check`), places it on the reports' occurrence, never when it is a piece on the general subject. A discard goes nowhere. An article without a kind is held out of every pass and counted (`unclassified_held`); `cluster_stories` is red when nothing in the window has one, and when `classify_kind` is off.

**Debates are the second story kind** ([decision 0012](decisions/0012-opinion-label-and-debates.md)). Its voices are perspectives by kind ([decision 0023](decisions/0023-article-kind.md)). They first attach to an open event story as commentary. What no event claimed is grouped by subject cosine (`clustering/debates.py`), and a language model then keeps only the pieces that take positions in one concrete controversy, one vote, decision or dispute (`confirm.check_debate`, `prompts/confirm_debate.md`, verdicts in `debate_check`), because a subject alone forms topic dumps. Pieces from `debate_min_newsrooms` newsrooms within `debate_window_days` that argue one question found a story of kind `debate`, or join an open one when the same check puts them under the question its founders argue. The «Meinung» mark is still the opinion label (`opinion.py`, asset `classify_opinion`, Stage 1's whole-text judgement winning where both exist), shown only on a perspective (`sources.shows_opinion_mark`, owner decision 2026-10-02), and places nothing. Two newsrooms suffice when they stand on different measured sides of the scale ([decision 0014](decisions/0014-two-sided-debates.md)): measured on the labelled pool, the three-newsroom rule formed nothing new while eleven two-sided or two-language pairs waited. The same-event gate never sees them, tracking of event stories never claims them, and the commentary linker never links to them. A debate is synthesised by its own prompt (`prompts/debate.md`), comparing positions and arguments, and lands only in the front page's «Meinungen im Vergleich» section or the catch-all.

This replaced rebuilding the window and recognising stories by article overlap. Measured on production a week after the story table was rebuilt (2026-09-14): any event larger than `cluster_max_size` split into fragments every hour, a fragment overlapping its story below 50 % was minted as a new one, and the same cluster matched two stories and fed both — 35 published stories for one election, 368 of 2974 memberships in more than one story, 44 published pairs sharing half their articles. The merge proposals the old path logged had no reader. With assignment as a function, an article is in one story or none, and merging two live stories is an operator's decision (`ops merge`), which keeps the loser's URL as a redirect.

Retrieval and discrimination are **separate stages with separate models**: a bi-encoder retrieves candidates into Qdrant, and a cross-encoder reranker (`BAAI/bge-reranker-v2-m3`) decides which candidate pairs are actually the same event. This split is not an optimisation, it is the difference between working and not working. Cosine similarity cannot make the second decision at all: measured over real clusters it scores genuine pairs 0.845 and junk pairs 0.843. The reranker scores the same sets 0.835 and 0.032. Adding it took cross-language stories from 5 to 18 and eliminated every incoherent cluster.

Reranker scores are cached in `pair_score`, keyed on the ordered article pair and the model name. Article text never changes, so the cache is trivially correct, and it is what keeps an hourly run proportional to newly arrived articles: a full re-score of one day is ~4 minutes on a GPU, the second run is under 4 seconds. The commentary linker keeps its own cache, `directed_score`, keyed on (query, document): it deliberately reads one direction of the model (below), and folding that number into the symmetric table would hand the gate an inflated score under a key it trusts. Measured on 170 production links on 2026-09-15, the symmetric cache would have dropped 78 of them. Both tables are derived data; `retention_purge` deletes rows older than the full-text retention, the longest window anything looks back over.

If the reranker is unreachable the asset fails rather than falling back to cosine. Degrading to a scorer that cannot tell a story from a junk cluster would publish incoherent stories; failing leaves the last good clustering in place.

**Two windows, not one, and the difference cost an outlet most of its corpus.** The embed asset selected `published_at >= now - cluster_window_days`. Those are different questions wearing one setting: clustering asks "is this recent enough to be the same event", embedding asks "have we indexed this yet". Because the filter is on publication date it moves *away* from a late arrival rather than towards it, so anything not embedded before the window passed it was orphaned permanently — and an article with no vector can never be a clustering candidate however well it would have matched.

Measured share of articles that arrived already older than seven days: **WOZ 54%, RTS 44%, Weltwoche 22%, Tages-Anzeiger 3%, Blick and NZZ 0%.** It reads as a weekly problem and is really a back-issue problem — WOZ's feed carries several weeks at once, and RTS, a daily, is second worst. Any gap in pipeline execution does the same to any outlet. Embedding now looks back 30 days for outlets whose **measured** cadence is weekly and 7 for the rest, matched to the retention window: no point indexing an article whose text is about to be purged, no reason to stop short of it.

The seed label is not trusted for that split, because it was wrong exactly where it mattered. `seeds/outlets.yaml` called the Weltwoche a weekly; it published on all seven weekdays, 182 articles inside seven days. The WOZ put 63 of its 65 articles on a Thursday. One is a weekly and the other runs a daily online operation under a weekly masthead.

**Why one outlet still barely clusters, decomposed.** All 65 WOZ articles were audited against the corpus, and the finding is that volume rather than strangeness is the dominant factor: the WOZ holds ~15 articles inside the seven-day clustering window against Blick's 1152. The decomposition is in [`evaluations/2026-08-24-clustering-recall.md`](evaluations/2026-08-24-clustering-recall.md).

**The min-of-directions rule has a bias worth knowing.** Confirming an edge from both directions and keeping the lower score is right for the gate — one 0.983 in the wrong direction once merged three unrelated fires. But it systematically penalises stylistically atypical writing: a WOZ essay used as the query scores 0.807 against a news report, while the report used as the query scores the essay 0.13. A long analytical piece is a poor "answer" to a news-shaped query, so the outlets that write differently from the dailies — the measured poles — are what the rule filters out.

**Standing alone is a third question, and it needs a third window.** `cluster_window_days` asks "is this recent enough to be the same event as that"; embedding asks "have we indexed this yet" (4.4 above); and a single-article story asks neither — a WOZ essay from three weeks ago is still a perspective nobody else offered, and it is not competing to be the same event as anything. Reusing the clustering window is the same mistake `embed_backfill_days` was created to fix, one question further on, and it cost the same outlet the same way. Eligible WOZ articles, after the fulltext, standing-column and already-in-a-story filters:

| window | 7d | 10d | 14d | 21d | 30d |
|---|---|---|---|---|---|
| WOZ | 2 | 2 | 9 | 16 | 16 |
| Republik | 5 | 9 | 21 | 37 | 47 |

The WOZ pool **was** two, and both had already been promoted — selection was never the constraint, the window was. `singleton_window_days` is 21: it reaches the WOZ maximum while leaving nine days before `fulltext_retention_days` purges the body, so a promoted article always still has text to synthesise from. Membership of *any* story now counts as already-clustered, not just the current run's grouping, because outside the seven-day window that grouping is silent by construction.

**Commentary is linked, never counted.** Event clustering has no room for a piece whose subject is the story but whose content is an argument about it, and that gap fell almost entirely on one outlet: over the first corpus the Weltwoche appeared in 46 stories and the WOZ in one. `story_commentary` links such articles to a story under their own heading, counting towards no gate and no newsroom total. The matching rule uses each signal for what it is good at — **cosine measures topic, the reranker measures event**. Cosine is useless for clustering precisely because it scores genuine and junk *event* pairs at 0.845 against 0.843, which is what makes it the right instrument for "same subject": a WOZ commentary on the Neutralitätsinitiative scored cosine 0.63 and reranker 0.12 against the story about the poll, and 0.13 / 0.00 against an unrelated story. The pool is perspectives by kind ([decision 0023](decisions/0023-article-kind.md)), plus the reports check B placed on the story's occurrence as commentary ([decision 0027](decisions/0027-one-story-per-occurrence.md)). Neither is ever a member, so there is no same-event ceiling: the analysis of this very vote is commentary, not a clustering miss. Each perspective sits beside at most `commentary_stories_per_article` stories and never beside two of one occurrence, judged from the stories' founders (`commentary.Occurrences`: founding coverage within 48 hours of each other and attaching by the tracking statistic). Similarity only proposes: with `commentary_check`, check B names each candidate's relation to the story's founding coverage and only `commentary` links, stored in `attachment_check` ([decision 0025](decisions/0025-placing-by-kind.md)). It uses the *higher* scoring direction, unlike clustering, because a label claiming topical relevance and counted towards nothing needs no protection that strict. Only stories whose candidate window is still open are re-linked; once the newest member is older than `commentary_window_days`, no new piece can enter the pool, and re-scoring it every run was 21 to 26 minutes of every ingest run (measured 2026-09-15, [evaluation](evaluations/2026-09-15-ingest-lane-duration.md)). A frozen story keeps the links it has.

**And nothing displays it.** `story_commentary` has no Pydantic schema, no API field, no endpoint and no frontend component: the asset writes 78 links and a reader sees none of them. 1.4 asks for the opposite — a linked commentary listed among the other articles on the story page, labelled *commentary*, so the reader can tell that this choice is about perspective rather than information. Until that exists, the whole matching design in `clustering/commentary.py` is unobservable, which is also why both faults below went unnoticed.

**Commentary has no opinion gate, and it shows.** Measured over 71 links on 36 stories, the suppliers are watson 20, SRF 13, Blick 9, RTS 8, RSI 7 — and **Weltwoche 2, WOZ 1**, the two outlets the feature exists for. Topic-plus-not-the-same-event admits a *related news report* just as readily as an argument about the story, and the dailies file far more of those. The gate CLAUDE.md 4.2 earmarks for this (Apertus Mini, "opinion vs report") exists as `article.is_opinion` but is written only by Stage 1, which runs only on **story members** — so a commentary candidate, being a non-member by definition, can never carry it. Corpus-wide that leaves 3260 of 5005 articles unclassified and 35 flagged opinion in total, Republik 0 of 100. Fixing it means classifying candidates before linking, not tuning a threshold.

**Simple threshold grouping alone does not work either**, and this was measured rather than guessed. Union-find over a thresholded graph is single-linkage clustering, and it chains: at 0.52 one "story" swallowed 855 of 1077 articles, while at 0.80 no ground-truth event survived intact. No threshold sits in between. So grouping runs in three stages:

1. **Blobs** — union-find at a generous threshold. Over-merges on purpose; this stage only has to avoid losing articles that belong together.
2. **Split** — average-linkage agglomerative clustering inside each blob. Average linkage does not chain, and blobs are small enough for an O(n²) distance matrix.
3. **Bound** — anything still oversized is re-split at tighter cuts, and dropped if it will not split. A cluster of 54 unrelated culture briefs is a catch-all, not a story.

The bias throughout is towards splitting rather than merging. A split story is two smaller stories; a merged story is incoherent, and publishing it is a credibility failure.

**But the bound must be applied to the oversized part, not to its blob.** Stage 3 lowered the cut until the blob's *largest* part fitted `cluster_max_size`, which made one sprawling part set the threshold for every well-formed story beside it: a coherent eight-article story sharing a blob with 200 articles of rolling war coverage was re-cut at 0.10 and shredded, and every resulting fragment of size one was then dropped silently, because `group()` never emits a singleton. Measured over one window, 16 blobs exceed the bound and hold **912 of 3969 articles**. Confining the tightening took strong same-event articles sitting outside any story from **152 to 71**, and it cannot merge anything the looser cut did not already merge — so the recall costs no precision.

**How complete are the clusters, measured.** Cached reranker scores make false negatives auditable after the fact, and the audit found the residue small but badly placed: of 71 same-event pairs straddling a story boundary, only 11 would add a newsroom, and those skew towards RSI, Corriere del Ticino and Weltwoche. Numbers in [`evaluations/2026-08-24-clustering-recall.md`](evaluations/2026-08-24-clustering-recall.md).

**The lexical entity boost does not help.** Measured across three models and two boost weights, it raises mean separation slightly while narrowing the usable band and lowering F1 every time — hard negatives share entities by construction, so the boost lifts false pairs as much as true ones. The mechanism, and with it spaCy and its three language models, was removed from the code once nothing called it; Phase 3 extraction never used spaCy, and git history holds the boost should it be re-tested.


---

## 5. Technology choices (all decided, with rationale)

### Python side

- **uv** exclusively: workspace, committed lockfile, `uv run` in Docker. No poetry, no pip-tools.
- **SQLAlchemy 2.0** typed declarative style (`Mapped[str]`, `mapped_column`), **Alembic** migrations. Not SQLModel (lags SQLAlchemy, awkward relationships). DB models and API schemas are deliberately separate: what is stored (full text, internal scores) and what is exposed differ by legal design, and the split is visible in the types.
- **Pydantic v2** at every boundary: FastAPI schemas, Dagster asset configs, LLM output parsing. LLM outputs are schema-validated; on failure retry once with the validation error injected into the prompt, then dead-letter for review. Never publish unvalidated output. Length is bounded in three layers that must stay ordered: the prompt asks for about two thirds of what the validator allows, the validator's cap is an application check the constrained decoder never sees (a JSON-schema `maxLength` made DeepSeek write to the byte and stop mid-word), and the token bound is only the runaway stop, set well above the cap. An answer the token bound did cut off (`finish_reason == "length"`) is not repaired as malformed JSON but asked for again, shorter; twice cut off is an `LlmError` that says so, countable in `llm_call.error`.
- **Strict typing from day one**: mypy strict or pyright, ruff for lint and format. In this product, typing catches whole classes of "French article got German summary" bugs.
- Shared package `packages/core` (models, schemas, clients) imported by both Dagster and FastAPI via uv workspace. No copy-pasted models.
- Libraries: **feedparser** (RSS), **trafilatura** (extraction, best-in-class for news), **httpx** (fetching, per-domain rate limits), **protego** (robots.txt; the stdlib parser is wrong on real files), **lxml** (sitemap parsing, entity resolution disabled), **litellm** (LLM/embedding gateway).

### TypeScript side

- **pnpm**, **Nuxt 4**, **Nuxt UI**, **Tailwind**, TS strict.
- **hey-api** (`@hey-api/openapi-ts`) generates the typed client from the committed OpenAPI spec, with the **Pinia Colada plugin** generating query options and mutations. CI regenerates the spec from FastAPI; frontend CI must break when backend schemas change. End-to-end typing chain: SQLAlchemy -> Pydantic -> OpenAPI -> hey-api -> Pinia Colada -> Nuxt UI.
- **Pinia Colada** for data fetching, staleTime tuned to pipeline cadence (5-15 min). Caution: its SSR/hydration path is younger than the rest of the stack; test it on the SEO-critical feed and story routes first. Fallback per route: `useAsyncData` with the hey-api SDK directly. Both consume the same generated client.
- **@nuxtjs/i18n**, locales de/fr/it, prefix routing (`/de/story/...`), hreflang alternates. No English at launch.

### Deployment

- **One Infomaniak VPS + Docker Compose** is the correct architecture, not a compromise: batch pipeline plus read-mostly site, no scaling problem. Start 8 GB RAM / 4 vCPU, Ubuntu LTS. Sovereignty (data and compute in Switzerland) is part of the product pitch.
- Compose services: `caddy`, `postgres`, `qdrant`, `api`, `web`, `dagster-webserver`, `dagster-daemon`, `dagster-code`. Dagster UI never public: behind Caddy basic auth on ops.unbubble.ch or WireGuard only.
- CI/CD: GitHub Actions, images to GHCR, deploy via SSH + `docker compose pull && up -d`. Explicit deploys, no Watchtower.
- Backups: nightly `pg_dump` to Infomaniak Object Storage. Qdrant is not backed up: vectors are derived and rebuilt via one Dagster backfill.
- **Dagster's run and event storage lives in its own database** (`unbubble_dagster`), not alongside the application tables. Sharing one database makes Alembic autogenerate treat Dagster's ~20 internal tables as unknown and propose dropping every one of them. Alembic's `include_object` filter enforces the same boundary a second time.
- Dagster schedules are defined with `default_status=RUNNING`. The Dagster default is STOPPED, which means a fresh deployment silently does nothing until someone clicks a toggle.
- Secrets: `.env` on the server, outside git.
- **Operations lessons from the 2026-08-27 audit.** The pipeline had not run on its schedule since 23 August and every container reported healthy throughout. Four facts came out of it and each is a rule now: a dead run worker is invisible to the `DefaultRunLauncher`, so runs execute in their own containers under `DockerRunLauncher`; `docker compose up -d` does not rebuild, so a code change needs `make deploy`; the model and its host are chosen together and measured; and `dagster asset materialize` from the host bypasses the run queue and keeps every freshness metric green while the schedule is dead. The full narrative, including the model A/B that was current at the time, is in [`evaluations/2026-08-27-operations-audit.md`](evaluations/2026-08-27-operations-audit.md); the commands are in [`runbook.md`](runbook.md).
- **Every `OPENAI_*` variable the code reads must be forwarded in the compose `python-env` anchor.** `OPENAI_MODEL_NAME` was not, so containers pointed Infomaniak's URL at the Apertus model name while host-side `uv run` (which reads `.env` directly) used Qwen. Two different models, one config file.
- Hardening: SSH keys only, ufw, fail2ban, unattended-upgrades, container resource limits, healthchecks, external uptime monitoring on `/` and `/api/health`.
- **Failures are loud, and every swallow is approved in writing (`docs/decisions/0010`).** A misconfiguration fails at startup (`Settings._guards`, the API's `assert_ready`); a service response is shape-checked, not trusted; an asset that attempted work and achieved none is red; per-item degradation is counted into run metadata, never dropped. `BLE001` is a lint error, so a blind `except Exception` needs `# noqa: BLE001  # <why, and where it is made visible>` — that comment *is* the approval. The audit that produced this found 49 hidden failures; the worst was that four independent nulls could disarm the daily spend cap.
- **Operating surface, as of 2026-08-27** (details in `docs/runbook.md`): two scheduled lanes — `ingest` at :07/:37 and `synthesise` hourly (at :12 until 2026-10-02, since then in the gap after an ingest run) — each limited to one run at a time by a queue tag and a schedule guard that skips ticks while its lane is busy; `make deploy` builds SHA-stamped images, cancels in-flight runs, recreates and verifies the running SHA; `make health` reads Dagster's own run table (queue age, zombies, last success per lane) and today's spend against a CHF 25 cap that the LLM assets honour; `ops-monitor` sends `make health` problems to Telegram every 15 minutes; `make ops ARGS="backfill --limit N --max-usd X"` is the only sanctioned way to re-synthesise in bulk; three asset checks (NZZ am Sonntag exclusion, stories have members, published stories are synthesised) run beside their assets. The weeks-scale guards — log rotation on every service, image pruning in `make deploy`, a free-disk line in `make health` — are in `docs/runbook.md` under *Disk and growth*; all three were missing until the 2026-08-27 audit asked what fills a VPS disk in week three.
- **Sentry** or self-hosted GlitchTip for Python and Nuxt. Silent pipeline failures are stories that never publish.
- Postgres full-text search suffices for MVP search. No Meilisearch/Typesense until users ask.

---

## 6. Data model

Core structural decisions: newsroom vs masthead separation, the display/analysis split, versioned append-only syntheses, provenance on every score, disposable clusters vs stable stories.

```
owner               publishing house / holding
  id, name, legal_form, notes_md          ownership research lives here
  ownership_type      'public_broadcaster' | 'listed_company' |
                      'private_company' | 'foundation' | 'cooperative'
                      The same fact as legal_form, bucketed. legal_form reads
                      well ("Aktiengesellschaft (Familienbesitz)") and cannot
                      be filtered on; this can.
  for_profit, publicly_traded
  controlled_by       Named only where control sits with a small, nameable set.
                      Empty for a broadly held company, because "the
                      shareholders" tells a reader nothing.
  shareholders jsonb  [{name, percent?, note?}] -- rendered as a bar, because a
                      share split is a quantity. A holder with no published
                      percentage still appears, hatched: Swiss AGs need not
                      publish a share register, so "not disclosed" is the
                      commonest honest answer and the chart must be able to
                      say it.
  key_people jsonb    [{name, role, wikidata_qid?, note?}] -- public record
                      only. QIDs are hand-verified and never matched by name.
  ties jsonb          co-holdings with other publishers we track. An empty list
                      is a checked emptiness, not an unresearched one.
  wikidata_qid, logo  CC0 facts and a Commons logo with its credit

newsroom            the actual editorial unit
  id, name, owner_id -> owner

outlet              the masthead readers know
  id, newsroom_id -> newsroom
  name, slug, url
  language           'de' | 'fr' | 'it'
  region             optional ('ZH', 'Romandie', ...)
  paywall_model      'free' | 'metered' | 'hard'
  cadence            'daily' | 'weekly'   weeklies are expected to go quiet

outlet_rating       never a bare number, always with provenance
  id, outlet_id -> outlet
  dimension          'left_right' | 'factuality' | 'quality'
  value              e.g. -79 .. +59
  scale              'foeg_-100_100' | 'mqr_2024' | ...
  source_citation    study name, exact measured title, year, URL
  valid_from, valid_to

feed
  id, outlet_id -> outlet
  url, kind ('rss'|'sitemap'), active, etag, last_modified
  crawl_delay_seconds              honours robots.txt Crawl-delay
  consecutive_failures, last_error isolate a broken source, keep the rest
  config jsonb                     sitemap traversal options:
                                   child_pattern, max_children, lookback_days

article
  id, outlet_id -> outlet, feed_id -> feed
  url (unique), canonical_url
  title, teaser                    display-safe, public preview <= 400 chars
  language, published_at, fetched_at
  is_opinion                       report or opinion; Stage 1 for members, the
                                   `classify_opinion` call for everything else
  kind, kind_reason                'report' | 'perspective' | 'discard', NULL until
                                   read (decision 0023); decides where the
                                   article may go: reports found and grow
                                   stories, perspectives are commentary and
                                   debate voices, discards go nowhere
  paywalled                        what the publisher does, NOT "we got little"
  is_syndication_primary           the copy chosen to represent its group
  syndication_group_id             nullable
  fulltext_status                  'fetched' | 'teaser_only' | 'purged'
  gists jsonb                      one-line gist in the other two languages
                                   (from Stage 1 extraction)

article_content     ANALYSIS STORE. No API schema, no API code path. Ever.
  article_id -> article (PK)
  fulltext
  purge_after                      published_at + 30 days (default)
                    No `extracted_entities`: the entity boost computed spaCy
                    output at scoring time and never persisted it, so the
                    column was written by nothing for its whole life and was
                    dropped on 2026-09-10. The boost itself is gone (4.4).

cluster             raw clustering output, mutable, recreated by backfills
  id, window_start, window_end, params_hash

cluster_member
  cluster_id, article_id, similarity

story_article       mutable working membership for the next release
  story_id, article_id, added_at
                    Clustering may add members here. The API never reads this
                    table; release publication snapshots it below.

story_commentary    articles about the story's subject that are not reports of
                    its event. A SEPARATE TABLE, and the separation is the
                    point: the gate counts newsrooms through story_article and
                    the page shows both counts as its transparency feature, so
                    nothing here may touch either number. A commentary is
                    context, not coverage.
  story_id, article_id
  topic_similarity  bi-encoder score -- how close in subject
  event_score       reranker score, the higher direction. Kept to prove the
                    link never crossed rerank_threshold: anything that did
                    belongs in story_article instead.
  added_at

story               a cluster promoted past the gate; the stable public unit
  id, cluster_id -> cluster
  slug (language-neutral), status  'candidate'|'published'|'held'|'retracted'
  source_revision                  monotonic working-input version
  published_release_id -> story_release
  newsroom_count                   denormalized at promotion; distinct
                                   newsrooms, syndication groups collapsed
  language_coverage                e.g. ['de','fr']
  first_published_at
  topic_tags text[]                plain tags for MVP; a real `vote` entity
                                   comes with Abstimmungs-Mode post-MVP

story_release       immutable public version; one atomic pointer switch makes
                    its sources and three syntheses visible together
  id, story_id -> story, version, source_revision, created_at
  language_coverage, topic_tags    copied from working state at release

story_release_source
  release_id, article_id, is_commentary
  topic_similarity, event_score   present only for commentary

  kind                             'event' | 'debate' (decision 0012): reports of
                                   one event, or perspectives arguing one question
                                   with no event behind them; decides the prompt
                                   and the front-page section

story_merge         record of merges an operator executed ("these two stories
                    are one event"); the merged story keeps its row and slug,
                    status 'merged', and `story.merged_into_id` says where the
                    URL now leads
  id, from_story_id, into_story_id, reason, created_at

story_follow_up     a story founded on what check B called a new step of an
                    earlier story (decision 0028); additive metadata, read
                    through merges and publication by `unbubble_core.follow_ups`
  later_story_id (pk) -> story, earlier_story_id -> story
  founders_on_earlier, founders    how many founding reports pointed there
  created_at

synthesis           versioned, per language, append-only, never overwritten
  id, story_id -> story
  release_id -> story_release      null until atomically released
  language           'de' | 'fr' | 'it'
  version
  model, prompt_version            prompt_version = hash of prompt file
  input_snapshot jsonb             exact structured extracts fed to Apertus
                                   (extracts, not full articles, so retention
                                   holds while syntheses stay reproducible)
  output_md                        the comparative perspective text
  claims jsonb                     [{claim, outlet_ids, quote?}]
  status             'draft' | 'published' | 'rejected'
  created_at

synthesis_review    the eval harness
  id, synthesis_id -> synthesis
  reviewer, faithfulness (1-5), notes, created_at

reader_stats        aggregate reader counts copied daily from Umami by the
                    `reader_stats` asset; the public statistics page reads only
                    this, and hides small counts on the way out (decision 0020)
  id, period_kind ('rolling_30d' | 'month'), period_start, period_end
  outlet_id -> outlet              null for the whole site
  metrics jsonb                    counts only: visitors, clicks, readers and
                                   their breakdowns; nothing per person
  computed_at

methodology_snapshot  the methodology page's counts, taken hourly by the
                    `methodology_report` asset; `/v1/methodology` serves the
                    stored set instead of counting per request
  window_days (pk)                 30; one row per window, replaced each run
  figures jsonb                    a `MethodologyFigures`: corpus, guardrail,
                                   triage and cost counts; no text
  generated_at                     when the counts were taken; what the page prints
```

Rules the contractor must respect:

- The gate counts distinct `newsroom_id` through outlet -> newsroom, with syndication groups collapsed. Denormalize onto `story` at promotion and display both article and newsroom counts.
- Nothing automatic merges, deletes or silently changes a published story, its slug or its URL. Articles join a story through tracking; two live stories become one only when an operator merges them, and the merged slug then redirects to the keeper (decision 0011).
- Clustering and commentary modify working state only. Publication locks the story, verifies all three syntheses still describe its current `source_revision`, snapshots the exact reader-facing sources, and atomically moves `published_release_id`. The API reads only that immutable release. A failed or superseded build leaves the previous release unchanged.
- Qdrant point payload: article_id, outlet_id, language, published_at only. Nothing display-worthy, nothing full-text.
- Labeled reference data (rating dimension labels, topic tags, later the vote entity) carries trilingual names as an i18n jsonb on the row: `{"de": ..., "fr": ..., "it": ...}`.

---

## 7. The synthesis pipeline (the heart of the product)

### 7.1 Two stages, extract once, synthesize per language

Do NOT generate one language and translate. Instead:

**Stage 1, per article** (Apertus 8B or Mini, in the article's language): structured JSON with key_claims[], frame (e.g. "costs", "EU relations", "security"), tone, one notable quote (optional), is_opinion, and one-line gists in the other two languages. Pydantic-validated; one retry with the validation error in the prompt, then flag to dead-letter.

**Stage 2, per story, three calls** (Apertus 70B, one per output language): identical input each time, only the output language differs. Input: the story's Stage 1 extracts in their original languages (Apertus reads DE/FR/IT natively; original wording preserves nuance), plus outlet metadata and ratings with citations. Output: the synthesis in the target language plus the `claims` structure.

**The prompts, as they run** ([decision 0024](decisions/0024-launch-on-the-alpha-prompts.md)): Stage 1 reads each article twice, once for the extract (`prompts/extract.md`) and once for its framing findings (`prompts/framing_evidence.md`). The main Stage 2 call is `prompts/synthesis_alpha.md`, or `prompts/debate.md` for a story of opinion pieces; each newsroom's paragraph is its own call, `prompts/framing_perspective.md`, written from the findings of that newsroom's pieces on the story, its reports and its commentary (at most `perspective_max_pieces`, 8: commentary first, then the reports with the fullest text, newest first), each labelled with headline, kind and text basis, and from nothing of any other newsroom ([decision 0030](decisions/0030-one-reading-per-newsroom.md)). The card records how many pieces it read (`pieces_read`), which is the only source of the page's «aus N Beiträgen» line, and the language of the piece its quote came from (`quote_language`). The main call sees its sources grouped the same way, one `<newsroom>` per masthead with its count of reports and commentaries, so a newsroom with several pieces is described as such. There is one prompt set, `synthesis/policy.py`; the release policy chooses only whether a validated draft waits for a person (7.4), never what the model is asked.

### 7.2 Fixed output structure (enforced by prompt)

1. **What it is about** (Worum es geht / De quoi il s'agit / Di cosa si tratta): 2-3 sentences of shared facts all outlets agree on.
2. **Perspectives**: per newsroom, one short paragraph on framing across all of its pieces on the story, reports and commentary together, max one attributed quote in its original language with a translation in parentheses, verified against one piece. A newsroom that publishes under two mastheads (Blick and Blick Romandie) gets one per masthead, and the page shows one per block. Example register: "NZZ rahmt die Vorlage primaer als Kostenfrage (quote), waehrend Le Temps die Europapolitik ins Zentrum stellt."
3. **Blind spots** (Was fehlt): which language region or political side has not covered the story, or covered it thinly. This section is unique to unbubble.
4. **No conclusion, no verdict.** The prompt explicitly forbids judging who is right.

### 7.3 Guardrails (mechanical, not LLM-judged)

Post-generation validation on every synthesis:

- Every outlet named in the output exists in the input extracts. A hallucinated "Blick schreibt..." is the worst possible failure mode.
- Quote length <= 25 words, and every quote is actually present in the source extracts.
- Output language matches the requested language.
- Two validation failures -> the synthesis is rejected and flagged for review. An existing story stays on its previous complete release; a new story remains private until a valid three-language release exists.

### 7.4 Versioning and evaluation

- Prompts are files in `prompts/`; the **sha256 of the file** goes into `prompt_version`, and that hash is the version — the filename is a name and carries no number, because a name that claimed to be a version drifted from its contents every time (`prompts/README.md`). Editing a prompt makes every story it produced eligible again, so an improvement ships as a backfill generating new synthesis versions while old versions keep their reviews. Review outcomes decide whether the new prompt beat the old one. No vibes-based prompt changes.
- What a prompt file says about its data and what the code puts in it are compared on every test run: every prompt is rendered through the function that fills it, from hostile third-party text, against a committed golden file (`services/pipeline/tests/test_prompt_renders.py`, `make golden-prompts`, [decision 0031](decisions/0031-prompt-rendering-without-a-template-engine.md)). The version hashes the prompt files, not the renderer, so a change to what the Stage 2 renderer shows re-versions Stage 2 only through `INPUT_POLICY_VERSION`. Until it does, and for drafts written in the hour before a deploy, the reviewer reads a draft's frozen snapshot in today's markup rather than the markup its writer saw (`triage._extracts_block`).
- Every LLM call logs cost and latency to Postgres — in **USD** since 2026-08-28 (`llm_call.cost_usd`): models are reached through OpenRouter, which returns the exact cost on every response (`usage.cost`, requested via `usage.include`), so no rate table is maintained for them; `pricing.RATES` is the fallback for gateways that report nothing.
- Publication policy: launch in "human approves everything" mode via the review UI. Relax to auto-publish (validation passed + rolling faithfulness average high, still spot-reviewed) only when the numbers justify it. Credibility is the one asset that cannot be rebuilt after a public screwup.
- **Revised 2026-08-28, owner's decision: LLM triage, human on exceptions.** "Human approves everything" assumed ~30 stories a day; the pipeline produced 284 synthesised stories in one day and a 208-story queue the morning after a bulk approval. An LLM now reads each story's three syntheses against the Stage 1 extracts and the coverage list (`prompts/review.md`, `synthesis/triage.py`) and records `approve` or `raise` per draft; approved stories publish immediately, raised ones go to Telegram with the reason at the top of the card. The mechanical guardrails remain the hard floor. `UNBUBBLE_REVIEW_AUTO_PUBLISH=false` restores the old policy without removing the triage. Raise rate is in `make health`; the prompt hash travels with every verdict so changes are measurable. **Revised 2026-09-15 ([decision 0013](decisions/0013-revise-before-raising.md)): a raise goes back to the writer first.** The reviewer must quote the sentence it objects to; the writer's own conversation is continued with its draft and those sentences (`prompts/revise.md`, `synthesis/revision.py`), the revised text is persisted as the next version and reviewed again, at most `review_revision_rounds` times. A finding inside a perspective card is answered in that card's conversation. A revision that changes more than the flagged sentences plus two is discarded. Only what survives every round reaches a person. Beside the reviewer's blocks, the triage files one for every sentence of the insight or a card that the register check flags (`llm/guardrails/voice.py`: a judging word in our voice, an English word, a count of three or more pieces or newsrooms, a word doubled across a quotation mark, and in cards only a remark about what we could read), so the same revision step rewrites it; a slip that survives every round stays published under private alpha and waits for a person otherwise, exactly like a reviewer's block ([measurement](evaluations/2026-10-04-voice-slips.md)). The blind re-synthesis after a cooldown that this replaces never saw the findings. The reviewer now also reads the insight, which `output_md` never carried. **Same day, the cost rules** ([spend measurement](evaluations/2026-09-15-synthesis-spend.md)): a released story is re-written for new sources at most every two hours during the first day after its first release and every six hours after that (`resynthesis_cooldown_first_day_hours`, `resynthesis_first_day_hours`, `resynthesis_cooldown_hours`; [decision 0027](decisions/0027-one-story-per-occurrence.md), the owner's, 2026-10-02; until that day the rule silently never applied to a story whose sources had grown), a re-write of a story that already has a release waits out DeepSeek's weekday peak tariff (`selection.waits_for_off_peak`), and a perspective card whose prompt is unchanged since the previous version is copied rather than asked again (`input_digest` on the card, `perspectives_reused` in the asset metadata; the prompt carries every piece of the newsroom, so a piece added is a new question). A first synthesis is never delayed by any of the three.
- **Only complete story releases are served.** A new story stays private until its first three-language release. For an existing story, source changes build beside the last release; readers keep seeing that internally consistent version until the replacement atomically commits. A synthesis may never be shown with article cards from another release.

