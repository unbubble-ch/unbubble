# 0026 — Reset the alpha by retracting the old archive, not by rebuilding it

Date: 2026-10-02
Status: accepted and applied. The owner decided on 2026-10-02; this is a
one-off exception to CLAUDE.md rule 7, made before the public launch.

## Context

Between 2026-09-29 and 2026-10-01 the pipeline changed in the ways that decide
what a story is:
- founder anchors (decision 0021);
- language-model checks on discovery and tracking (0022);
- the article kind (0023);
- placement by kind (0025).

Stories published before those changes were patched one by one: duplicates
folded, mixed ones withdrawn, a retroactive check A. Even so, the site showed
a mixture of what the old and the new pipeline produce. In a private alpha the
honest picture is what the current pipeline produces.

The first answer was a chronological rebuild: replay the last 14 days hour by
hour into a shadow database and swap it in. A 2-day test was built and run on
the production server, and it was stopped.
- After 27.5 hours it was still clustering and had not reached synthesis, with
  301 stories so far and $1.08 spent.
- The bottleneck is the hosted reranker. It allows 60 requests a minute, the
  replay paced itself to one call every 2 seconds, and production shares the
  same quota.
- Extrapolated, 14 days would have taken weeks, and would have competed with
  the live pipeline's reranker calls the whole time.

## Decision

Retract every story published before the stage-2 pipeline went live
(2026-10-01 06:25 UTC) and let live ingestion refill the site.
- **Scope:** 1,123 stories, 1,099 events and 24 debates, retracted with
  `review.actions.unpublish_story`. Their history, releases and syntheses are
  kept, and the pipeline cannot revive them.
- **What stays:** the 89 stories published after the cutoff, all produced by
  the current pipeline.
- The front page shows stories of the last 72 hours (0017), so it consists of
  current-pipeline stories within days in any case. The retraction extends that
  to the archive, outlet pages and old links.
- The shadow database, its role and the copied code were removed from the
  server. The rebuild code was never merged.

## Consequences

- For a few days after the reset, the sections that need rare coverage
  («für die Rechte», «einzige Perspektive») are empty and the front page is
  thinner (30 entries against about 40). They refill from live ingestion.
- Links to retracted stories stop working. In the alpha only testers had
  them.
- **Rule 7 holds from here on.** This exception is not a precedent for
  re-clustering published stories after the public launch.
- Undoing it means setting `status` back to `published` for the affected
  rows. Nothing was deleted.
