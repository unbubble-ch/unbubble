# 0004 — Stable story membership table

Date: 2026-08-18
Status: accepted

## Context

The data model in CLAUDE.md 6 states two things that pull against each other:

* clusters are disposable and are recreated by backfills;
* a published story is stable — its slug, its URL and what it shows must not
  silently change.

If the story page read its member articles through `cluster_member`, then
re-running clustering with a new threshold would quietly change the contents of
already-published stories. That is exactly the failure the stability rule
exists to prevent.

## Decision

Add a `story_article` table that snapshots membership when a cluster is
promoted past the newsroom gate. The story page reads from it, not from the
cluster. It is only ever added to; a later merge is recorded in `story_merge`.

`story.cluster_id` is kept as provenance — which clustering run first produced
this story — and is nullable so a purged cluster does not take the story with
it.

## Consequences

One table beyond the model as written in the hand-over document. Clustering
backfills are now genuinely safe to run against live data, which was the point
of making clusters disposable in the first place.
