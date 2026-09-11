"""``python -m unbubble_pipeline.prune`` -- drop story members the clustering no
longer supports.

`story_article` only ever grows. That is deliberate: a re-clustering must never
silently change what a published story shows (docs/ARCHITECTURE.md 6), so the membership is
snapshotted at promotion and left alone afterwards. The cost is that a story
merged *in error* cannot heal. One published story held a Thusis restaurant fire,
a Neuwilen barn fire and a fire in Estremadura, and after the clustering bug
behind it was fixed -- the reranker was not symmetric, so one 0.983 edge in the
wrong direction merged two unrelated events -- it still held all six wrong
members.

This is the deliberate path out, and it is deliberately not automatic. Nothing
here runs on a schedule: an operator names a story, reads what would be removed,
and re-runs with `--apply`. Automatic pruning would be the very thing docs/ARCHITECTURE.md 6
forbids, arriving by another route.

    prune                     stories whose members disagree with the clusters
    prune <slug>              what would be removed
    prune <slug> --apply      remove it

**Before launch this is the whole answer. After launch it is not.** A published
URL that quietly starts describing a different set of articles is exactly what
the snapshot exists to prevent, so once the site is public the honest move is to
retract and re-split instead. Pruning stays for the pre-launch corpus and for
stories that were never published.
"""

from __future__ import annotations

import sys
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.db import session_scope
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_core.models import Article, ClusterMember, Story, StoryArticle, Synthesis
from unbubble_core.sources import distinct_newsrooms


def _cluster_of(session: Session) -> dict[str, str]:
    """Which cluster each article currently belongs to, as strings for printing."""
    return {
        str(article_id): str(cluster_id)
        for cluster_id, article_id in session.execute(
            select(ClusterMember.cluster_id, ClusterMember.article_id)
        )
    }


def _strays(story: Story, membership: dict[str, str]) -> tuple[str | None, list[Article]]:
    """The story's dominant cluster, and the members that are not in it.

    Dominant by count rather than by the story's own `cluster_id`: clusters are
    disposable and recreated hourly, so the id the story was promoted from may
    not exist any more, while the articles that still belong together will
    reliably share whatever cluster now holds them.
    """
    articles = [member.article for member in story.story_articles]
    counts = Counter(membership.get(str(a.id)) for a in articles if membership.get(str(a.id)))
    if not counts:
        return None, []
    dominant, _ = counts.most_common(1)[0]
    # An article in *no* current cluster is left alone: it has aged out of the
    # rolling window, which says nothing about whether it belonged.
    return dominant, [a for a in articles if membership.get(str(a.id)) not in (None, dominant)]


def _load(session: Session) -> list[Story]:
    return list(
        session.scalars(
            select(Story)
            .options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
            )
            .where(Story.status != StoryStatus.RETRACTED)
        ).unique()
    )


def survey() -> int:
    with session_scope() as session:
        membership = _cluster_of(session)
        found = 0
        for story in _load(session):
            _dominant, strays = _strays(story, membership)
            if not strays:
                continue
            found += 1
            # Real membership, not the denormalised count: one story reported
            # "3 articles" above four strays, because `article_count` is written
            # at promotion and the snapshot has grown since.
            total = len(story.story_articles)
            share = len(strays) / total
            # A story where most members disagree is not a bad merge, it is a
            # story whose articles have been legitimately re-clustered as the
            # corpus grew. Pruning that would gut a good story, so it is flagged
            # rather than recommended.
            warn = "   <-- majority disagree, inspect before pruning" if share > 0.5 else ""
            print(f"\n{story.slug}  ({len(strays)}/{total} members){warn}")
            for article in strays:
                print(f"  - [{article.outlet.slug}] {article.title[:66]}")
        print(f"\n{found} stories hold members the current clustering disagrees with")
        if found:
            print('run `make prune ARGS="<slug> --apply"` to remove them')
    return 0


def prune(slug: str, apply: bool) -> int:
    with session_scope() as session:
        story = session.scalar(
            select(Story)
            .options(
                selectinload(Story.story_articles)
                .selectinload(StoryArticle.article)
                .selectinload(Article.outlet)
            )
            .where(Story.slug == slug)
        )
        if story is None:
            print(f"no story {slug!r}")
            return 2

        _dominant, strays = _strays(story, _cluster_of(session))
        if not strays:
            print(f"/{slug}: nothing to prune")
            return 0

        total = len(story.story_articles)
        print(f"/{slug}: {len(strays)} of {total} members would go")
        if len(strays) / total > 0.5:
            print(
                "  warning: most of this story disagrees with the current clusters.\n"
                "  That is more likely a legitimate re-clustering than a bad merge."
            )
        for article in strays:
            print(f"  - [{article.outlet.slug}] {article.title[:66]}")
        if not apply:
            print("\ndry run. re-run with --apply")
            return 0

        stray_ids = {a.id for a in strays}
        # Materialised on purpose: the loop deletes from the same collection
        # it walks, and iterating a relationship while mutating it skips rows.
        for member in list(story.story_articles):
            if member.article_id in stray_ids:
                session.delete(member)
        session.flush()
        session.refresh(story)

        remaining = [m.article for m in story.story_articles]
        story.article_count = len(remaining)
        story.newsroom_count = len(distinct_newsrooms(remaining))
        story.language_coverage = sorted({a.language.value for a in remaining})

        # The syntheses describe a story that no longer exists -- they name
        # newsrooms whose articles have just been removed. Rejecting them puts
        # the story back in the queue rather than leaving text on the page that
        # is now false about its own sources.
        stale = 0
        for synthesis in session.scalars(select(Synthesis).where(Synthesis.story_id == story.id)):
            if synthesis.status != SynthesisStatus.REJECTED:
                synthesis.status = SynthesisStatus.REJECTED
                stale += 1

        print(
            f"\nremoved {len(strays)}; now {story.article_count} articles, "
            f"{story.newsroom_count} newsrooms, {story.language_coverage}"
        )
        print(f"rejected {stale} syntheses so the story is written again")
    return 0


if __name__ == "__main__":
    # Kept because the Makefile, docker-compose and the deploy scripts invoke
    # this path; the parsing lives in one place (`unbubble_pipeline.cli`).
    import sys

    from unbubble_pipeline.cli import main as cli

    raise SystemExit(cli(["prune", *sys.argv[1:]]))
