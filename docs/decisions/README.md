# Decision records

One file per decision that was genuinely open. Numbered, dated, never edited
after the fact — if a decision is reversed, write a new record that supersedes
the old one and say why. Where a record has been overtaken but not formally
replaced, a dated status note is added at the top rather than the body being
rewritten, so that what was decided and what is running are both legible.

A decision belongs here. A measurement belongs in
[`../evaluations/`](../evaluations/). A standing rule belongs in the prose it
governs: [`../ARCHITECTURE.md`](../ARCHITECTURE.md),
[`../product.md`](../product.md), [`../sources.md`](../sources.md) or
[`../legal.md`](../legal.md).

[`../project-status.md`](../project-status.md) section 10 lists the items that
still need a decision or a verification. Each of those should end up here.

| # | Decision | Status |
|---|---|---|
| [0001](0001-record-decisions.md) | Record decisions as files in the repo | accepted |
| [0002](0002-embedding-model.md) | Cross-language embedding model | accepted — **bge-m3 with body text** since the 2026-08-24 addendum; the header still names mpnet |
| [0003](0003-type-checker.md) | mypy over pyright | accepted |
| [0004](0004-story-membership.md) | Stable story membership table | accepted |
| [0005](0005-ingestion-sources.md) | How each outlet is actually ingested | accepted |
| [0006](0006-story-slugs.md) | Generate story slugs with a small LLM | accepted — implemented 2026-08-22 |
| [0007](0007-inference-provider.md) | Apertus via the Public AI Inference Utility | **superseded for generation** — DeepSeek V4 Flash; see the status note |
| [0008](0008-language-region-map.md) | Language-region map from a public-domain base map | accepted |
| [0009](0009-front-page-selection.md) | Front-page selection, balance and placement | accepted |
| [0010](0010-defensive-code.md) | Failures are loud; every swallow is approved in writing | accepted |
| [0011](0011-track-then-discover.md) | Track first, discover second: stories absorb coverage, anchored and closing | accepted — calibrated by replay 2026-09-14 |
| [0012](0012-opinion-label-and-debates.md) | Every article gets an opinion label; opinion pieces without an event become a debate story; «Am weitesten auseinander» becomes «Meinungen im Vergleich» | proposed |
| [0013](0013-revise-before-raising.md) | A raised story goes back to the writer before it goes to a person | accepted |
| [0014](0014-two-sided-debates.md) | Two newsrooms on different measured sides found a debate | accepted |
| [0015](0015-prompt-language.md) | Prompt instructions are English; output language is named | accepted |
| [0016](0016-open-weights-cheapest-provider.md) | Open weights, cheapest provider; the sovereign stack is traded away | accepted |
| [0017](0017-age-from-coverage.md) | A story's age is measured from its coverage, not its first article | accepted |
| [0018](0018-quoted-terms-and-tagged-prompts.md) | A newsroom's own words may be quoted if Stage 1 proved them; third-party text is tagged | proposed |
| [0019](0019-reader-analytics-events.md) | Count what readers do, anonymously, not only which pages they open | accepted |
| [0020](0020-published-reader-statistics.md) | Publish reader statistics on the site, per newsroom, with small counts withheld | accepted |
| [0021](0021-story-coherence.md) | What a story may hold, and how an operator repairs one that holds too much | proposed |
| [0022](0022-confirm-membership.md) | A language model confirms story membership; short-cycle reactions are members | proposed — implemented behind two settings, off |
| [0023](0023-article-kind.md) | Every article gets a kind: report, perspective or discard; only reports found stories, perspectives link and debate, discard goes nowhere | stage 1 accepted; stage 2 built, see 0025 |
| [0024](0024-launch-on-the-alpha-prompts.md) | The public launch writes with the private-alpha prompts; the release policy chooses only the publication gate | accepted |
| [0025](0025-placing-by-kind.md) | Placing articles by kind: founding perspectives confirmed by check B, three stories per commentary, question-anchored debates, «Zum Thema» | accepted — merged as #57 |
| [0026](0026-alpha-reset-by-retraction.md) | Reset the alpha by retracting the pre-stage-2 archive instead of a chronological rebuild, which a 2-day test showed too slow | accepted, applied 2026-10-02 |
| [0027](0027-one-story-per-occurrence.md) | One story per occurrence: commentary-called reports found nothing, synthesis waits for ingest; where those reports go, and what is left | questions 1 and 6 decided by the owner 2026-10-02 and built; 2 to 5 open |
| [0028](0028-related-stories.md) | A story names the story it follows and the stories that follow it, on the story page only, from check B's stored `new_event` verdicts on its founding reports | accepted, the owner's, 2026-10-03; front-page clause superseded by [0032](0032-evolving-subjects.md) |
| [0029](0029-commentary-on-the-front-page.md) | A card counts its «Zum Thema» pieces, and within a row a story with any ranks higher by a factor of 1.15, except in «Neueste» and the region rows | accepted, the owner's, 2026-10-03 |
| [0030](0030-one-reading-per-newsroom.md) | One reading per newsroom, written from all its reports and commentary, saying how many pieces it read; the comparison sees its sources grouped by newsroom; names in «Was auffällt» jump to the newsroom's block on the page | accepted, the owner's, 2026-10-03 |
| [0031](0031-prompt-rendering-without-a-template-engine.md) | Prompts stay plain files filled by our own renderer, with no template engine; markup we build is a type and everything else is escaped; every prompt is rendered against a committed golden file | accepted, the owner's, 2026-10-03 |
| [0032](0032-evolving-subjects.md) | A subject that keeps producing stories gets one block after the lead, newest first and dated, named once per language from that language's headlines; supersedes 0028's front-page clause | accepted, the owner's, 2026-10-05 |
| [0033](0033-follow-up-headlines.md) | A follow-up's headline names its own step: the writer sees the subject's earlier headlines, a guardrail retries filler and repeats; every live story rewritten | accepted, the owner's, 2026-10-05 |
| [0034](0034-subjects-anchored-on-a-step.md) | Any step of a subject that reaches the front page anchors its row, which shows the subject's latest steps including those that did not win a place; supersedes 0032's "formed only from page stories" | accepted, the owner's, 2026-10-06 |
| [0036](0036-scarce-stories-age-out.md) | Blind spots, single voices and debates leave the front page 30 days after they were last covered; the exemption from the 72-hour window stays; reverses the "no age limit" of 2026-09-10 | accepted, the owner's, 2026-12-10 |
| [0037](0037-old-stories-enter-through-floors.md) | The 72-hour window applies to every story; a blind-spot, single-voice or debate row short of its floor is topped up, this week's candidates first, then older ones within 0036's limit; replaces the exemption of 2026-09-10 | accepted, the owner's, 2026-12-10 |
