"""``python -m unbubble_pipeline.stories`` -- eyeball what clustering produced.

Phase 2 asks for "a crude internal story list for eyeballing" before any of
this reaches a reader. Reading the actual headlines side by side is the only
way to judge whether a cluster is a story; no metric substitutes for it.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.db import session_scope
from unbubble_core.models import Article, Cluster, ClusterMember, Story, StoryArticle


def _show_story(story: Story) -> None:
    """One story with its members, sorted so the language regions read together.

    Syndication and paywall marks are printed because they are what a reader of
    this list is checking: whether "7 Artikel, 3 Redaktionen" is really three
    newsrooms, and how much of the story we could actually read.
    """
    articles = [m.article for m in story.story_articles]
    print(f"/{story.slug}")
    print(
        f"   {story.article_count} Artikel, {story.newsroom_count} Redaktionen"
        f"  [{'/'.join(story.language_coverage)}]  {story.status.value}"
    )
    for article in sorted(articles, key=lambda a: (a.language.value, a.outlet.slug)):
        marks = []
        if article.syndication_group_id:
            marks.append("syndicated" if not article.is_syndication_primary else "syn-lead")
        if article.paywalled:
            marks.append("paywalled")
        suffix = f"  ({', '.join(marks)})" if marks else ""
        print(
            f"     {article.language.value} {article.outlet.slug:16} {article.title[:66]}{suffix}"
        )
    print()


def _show_rejects(session: Session) -> None:
    """Cross-language clusters that did not clear the gate.

    The interesting near misses, because a cluster spanning languages is what
    this product exists to find and the one whose loss costs most.
    """
    below = list(
        session.scalars(
            select(Cluster)
            .options(
                selectinload(Cluster.members)
                .selectinload(ClusterMember.article)
                .selectinload(Article.outlet)
            )
            .where(Cluster.story == None)  # noqa: E711
        )
    )
    multi = [c for c in below if len({m.article.language for m in c.members}) > 1]
    print(f"=== {len(below)} clusters below the gate, {len(multi)} cross-language ===\n")
    for cluster in multi[:15]:
        print(f"  {len(cluster.members)} articles:")
        for member in cluster.members:
            article = member.article
            print(f"     {article.language.value} {article.outlet.slug:16} {article.title[:64]}")
        print()


def show(*, only_cross: bool = False, show_rejects: bool = False) -> int:
    with session_scope() as session:
        stories = list(
            session.scalars(
                select(Story)
                .options(
                    selectinload(Story.story_articles)
                    .selectinload(StoryArticle.article)
                    .selectinload(Article.outlet)
                )
                .order_by(Story.newsroom_count.desc(), Story.article_count.desc())
            )
        )
        if only_cross:
            stories = [s for s in stories if len(s.language_coverage) > 1]

        trilingual = sum(1 for s in stories if len(s.language_coverage) == 3)
        cross = sum(1 for s in stories if len(s.language_coverage) > 1)
        print(f"{len(stories)} stories | {cross} cross-language | {trilingual} in all three\n")

        for story in stories:
            _show_story(story)

        if show_rejects:
            _show_rejects(session)

        total = session.scalar(select(func.count()).select_from(Article)) or 0
        print(f"corpus: {total} articles")
    return 0


if __name__ == "__main__":
    # Kept because the Makefile, docker-compose and the deploy scripts invoke
    # this path; the parsing lives in one place (`unbubble_pipeline.cli`).
    import sys

    from unbubble_pipeline.cli import main as cli

    raise SystemExit(cli(["stories", *sys.argv[1:]]))
