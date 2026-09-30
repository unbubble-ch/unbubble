# 0021 — What a story may hold, and how an operator repairs one that holds too much

Date: 2026-09-29
Status: proposed — five questions need the owner's answer; the mechanical
fixes that needed none are already on branch `story-coherence`

Amends [0011](0011-track-then-discover.md) where it leaves membership repair
and follow-ups open.

## Context

Newsroom editors are about to be invited to browse the site. A read-only audit
of production on 2026-09-29
([evaluation](../evaluations/2026-09-29-story-coherence-audit.md)) found three
kinds of fault a reader can see: a story at the top of the front page whose
headline is a Super League round-up under the slug of a factory fire; one
event on several cards; and articles about something else inside an otherwise
good story.

Four causes had one right answer and are fixed without a decision:

- Tracking's anchors drifted. Before a first release they were the working
  membership, earliest published first, so an early-dated attachment became
  the bar for the next one. They are now the founding cluster, and inside a
  release the founders come first. This is what 0011 already said.
- An article published days before a story's founding coverage could join it.
  Nine in ten such attachments were a neighbouring event; more than 24 hours
  early is now refused (`story_attach_lead_hours`).
- Fragments of one burst joined each other in the gate: each was measured
  against the minted story's growing membership. They are now measured
  against its founders.
- A byte-identical body counted as proof of one text even when it was a
  promo or a comment policy. A body now counts only if it names something its
  headline names.

None of them repairs what is already published. What is left needs a product
answer.

## Questions

### 1. How does an operator remove a wrong member from a published story?

The tools are `review unpublish` (the whole story goes) and `ops merge` (a
whole story moves). Neither removes one article, and the audit lists 39
members in four otherwise sound stories that should go: 25 Europa League and
Premier League reports in the Xhaka investigation, SRF's session tickers on
other bills in the Ständerat VAT story, the Geneva budget in the SRG savings
story, a SpaceX video in the vote result.

Rule 7 forbids a *silent* change to a published story; an operator's recorded
decision that produces a new release is not silent, and it is the same shape
as a merge.

**Proposed:** `ops detach <slug> <article-id> --note "…"`. It deletes the
`story_article` row, records who and why (a `story_merge`-like row, or a
`story_membership_change` table if the merge log should stay about merges),
bumps `source_revision` so the story is re-synthesised and re-released through
the ordinary path, and leaves every earlier release untouched. The detached
article must not be re-attached to that story by the next tracking run:
closed stories cannot take it anyway, and for an open one the refusal is
stored with the detach and read by `_track`. The article otherwise becomes an
ordinary unassigned article and may found or join another story.

**Alternative:** withdraw and let the event re-form. Only possible while the
event's articles are still inside the seven-day window, and a withdrawn
story's members stay "in a story" for ever, so they cannot re-form.

### 2. What is a follow-up, and how do readers see it?

0011 made a follow-up a new story by design, and the reranker agrees for most
of the audited splits: the Blocher reaction scores 0.00 against the vote
result, the Ständerat's debate opening 0.006–0.14 against its preview. To a
reader they are still two or three cards on one subject on the same front
page, several with near-identical headlines ("Der Ständerat debattiert über
das Paket der Bilateralen III" beside "Ständerat debattiert drei Tage über das
neue Vertragspaket mit der EU").

**Options.** (a) Keep them separate and add the `related` link 0011 deferred:
a story names the earlier story it follows, the story page lists it, and the
front page shows only the newest of a chain. (b) Merge by hand whenever the
headlines read the same (possible today with `ops merge`, but it grows one
story for as long as a subject runs, which is what `story_max_age_days` was
added to stop). (c) Lower `story_attach_threshold` for recent stories —
measured in the 0011 replay to mix more stories, not fewer.

**Proposed:** (a), with the relation proposed by the pipeline from the same
cached cross scores (a story founded while an older one is open, with cosine
above the commentary topic floor and reranker below the attachment bar) and
confirmed by an operator until its precision is measured.

### 3. May sport-section and multi-item pieces join an event story?

The gate refuses a *new* story that is mostly sport, but tracking attaches
sport pieces to anything, on the documented grounds that a continuing story
is past the question (`gate.is_sport`). 388 of the 454 sport-section members
of published stories were attached after founding. The Xhaka affair is a real
event that sport desks covered, so "never" is too strong; match reports inside
it are not.

The same is true of formats that list several items: SRF's session tickers,
"Weitere Sport-News", NZZ "KURZMELDUNGEN", headlines strung with "+++". 138
members of post-0011 stories carry such a marking in URL or title;
single-subject live tickers among them are mostly founding members and
belong, multi-item formats mostly do not.

Tages-Anzeiger puts no section in its URLs, so its sport is invisible to the
rule: three of the five founders of the Nations League story were
Tages-Anzeiger match reports, so it passed the sport filter at a share of
40 % and grew to 90 articles.

**Options.** (a) A sport-section article attaches only to a story whose
founders are themselves at least half sport-section, so it joins a sport-desk
event and never a factory fire. (b) A multi-item piece (session ticker,
digest heading, two or more "+++" separators) may found a story but never
joins one later. (c) Classify topic with the light model call that already
labels opinion (decision 0012), which would also cover Tamedia.

**Proposed:** (a) and (b) as rules, each shipped with a count of what they
would have refused on this audit's corpus; (c) only if (a) leaves Tamedia
sport visible on the front page.

### 4. How many stories may one commentary be linked to?

272 articles are linked as commentary, 89 of them to two or more published
stories, one to seven. A commentary is linked by subject, and a subject spans
several stories, so the fan-out follows from the design, but a reader meeting
the same P.S. column under seven AfD cards reads it as noise, and each link
costs the other newsrooms a slot.

**Options.** (a) One story per commentary: the one it is closest to in
subject, ties to the older. (b) One per chain of related stories, once
question 2 exists. (c) Leave it.

**Proposed:** (a) now, (b) when the relation exists.

### 5. How strict is discovery about "the same event"?

Some founding clusters are categories: two F-16 crashes four days apart,
three unrelated deaths, a pop star's single and an awards show. The published
headline admits it ("Mehrere Militärflugzeuge stürzen ab …"). Discovery joins
at `rerank_threshold` 0.15 and cuts average linkage at a distance of 0.90,
tuned in August on a day of news that did not contain many same-type events.

**Proposed:** a labelled sample of 100 founding clusters, half from stories
whose headline lists several events, and a sweep of both numbers against it
before either moves. A founding cluster spanning more than
`story_open_days` could also be refused outright; the sample would say what
that costs.

## Consequences

Until question 1 is answered the operator's only repair is to withdraw, so
the operator list drawn up with the audit withdraws some stories that a detach
could have kept. Questions 2 to 5 change what is published from now on, not
what is published already.
