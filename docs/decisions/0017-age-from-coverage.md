# 0017 — A story's age is measured from its coverage, not its first article

Date: 2026-09-23
Status: accepted

Amends [0009](0009-front-page-selection.md) where it dates a story.

## Context

Every time rule on the front page read `first_published_at`: the 72-hour
eligibility window (`fresh_pool`), the fresh-share floor, the recency decay in
`relevance`, the catch-all section's fit and the 24-hour limit on the lead. A
story that kept being reported was therefore scored as ageing from the hour it
was founded.

Decision 0011 made that visible. Tracking attaches follow-ups to the open story
for up to seven days, so the large stories of a week are exactly the ones whose
coverage arrives over several days, and the front page retired them while they
were growing.

Measured on a production copy on 2026-09-23
([evaluation](../evaluations/2026-09-23-frontpage-age-anchor.md)):

- The White House press ban was first published on 09-18 and left the page at
  72 hours, on the evening of 09-21. 32 of its 48 articles arrived after that:
  the lawsuits, then the networks' boycott.
- 18 stories older than 72 hours had three or more titles writing within the
  last day; none was shown. The Grönland agreement, announced on 09-18 and
  signed on 09-22, was one.
- At the same time about 16 of the ~41 stories on the page had no article in
  the last 48 hours.

## Decision

**A story is as recent as its coverage.** `StorySummary.active_at` is the time
since which at least `story_gate_min_newsrooms` newsrooms have been writing
about it: each newsroom counts once, at its newest article, and `active_at` is
the third most recent of those (the setting is 3). Every front-page time rule reads `active_at`
where it read `first_published_at`. The settings keep their values: 72 hours,
the 36-hour half-life, the 24-hour lead window and the 24-hour fresh share.

Three properties are deliberate:

- **Newsrooms, not articles.** One late follow-up does not revive a story, and
  one outlet filing six updates is one newsroom. The story reads as live again
  only once as many newsrooms return as it took to publish it.
- **Read from the public release.** Articles in the working membership that no
  reader can see yet do not move it (rule 7). Confirmed commentary counts,
  because it is a newsroom writing about the subject and it is on the page.
- **Never earlier than first publication**, and a story with fewer than that
  many newsrooms keeps its first publication as its date. Single voices, blind
  spots and debates already have their own windows in `fresh_pool`.

A card whose `active_at` is at least twelve hours after its first publication
reads «aktualisiert vor …» instead of the first article's age, so the page does
not call a story old that it ranked for being covered today. The story page
keeps its first-publication date; its side column already names the first and
the latest report.

## Consequences

- Stories with three or more newsrooms active in the last 24 hours: 9.0 per page
  before, 14.9 after. Stories with no article in 48 hours: 16.6 before, 12.9
  after. The overlap between pages 24 hours apart is unchanged (0.34 to 0.35),
  so the page does not freeze. Five days of replay, every three hours.
- The median story on the page is older by first publication (45 hours before,
  115 after) and younger by its newest article (20 hours before, 16 after). That
  is the intended trade.
- A story cannot stay on for ever: tracking closes a story seven days after its
  first member (`story_max_age_days`), so `active_at` stops moving then.
- About 13 stories per page still have no article in 48 hours. The blind-spot,
  single-voice and debate exemptions and the minimum pool admit stories
  regardless of age by design; which of them account for these was not
  measured, and this decision does not change them.
- Wrong attachments now weigh more. If tracking attaches a different event to
  an old story, that story stays on the page longer. One case was seen in the
  same data: Xhaka's certificate confession (09-21) attached to the story
  founded on Patrick Fischer's appeal against his Covid-certificate ban (09-16).

## Rejected

- **The newest article.** Simpler, and in the replay it had fewer stories with
  no article in 48 hours (10.2 against 12.9). But a single straggler makes any
  story current, so it showed fewer stories that three newsrooms were covering
  (12.4 against 15.1). The page is meant to show what Switzerland is reporting,
  not what one outlet last touched. (That comparison counted outlets rather
  than newsrooms; the shipped rule's own figures are above.)
- **A longer window.** 96 or 120 hours would have kept the press-ban story, and
  the dead stories with it. The problem was what the window was measured from,
  not its length.
- **Counting only the last day's newsrooms in `reach`.** It would raise
  a growing story's rank but not stop the window from retiring it.
