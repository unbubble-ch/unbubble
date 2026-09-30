"""Folding article rows that are one article stored twice.

Against a real Postgres, because what can go wrong here is the SQL: a primary
key two citations would share, a RESTRICT foreign key from a release, a unique
URL the kept row takes over from a discarded one. The URL shapes are the ones
production held for Le Temps on 2026-09-29.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from unbubble_core.enums import FulltextStatus, Language, StoryStatus
from unbubble_core.models import (
    Article,
    ArticleContent,
    Cluster,
    ClusterMember,
    Newsroom,
    Outlet,
    Owner,
    Story,
    StoryArticle,
    StoryRelease,
    StoryReleaseSource,
)
from unbubble_pipeline.dedupe import collapse_duplicates

NOW = datetime(2026, 9, 29, 12, tzinfo=UTC)
_created = iter(range(10_000))


def _outlet(session: Session) -> Outlet:
    tag = uuid.uuid4().hex[:8]
    owner = Owner(name=f"Owner {tag}", slug=f"owner-{tag}")
    newsroom = Newsroom(name=f"Newsroom {tag}", slug=f"newsroom-{tag}", owner=owner)
    outlet = Outlet(
        name=f"Le Temps {tag}",
        slug=f"le-temps-{tag}",
        url="https://www.letemps.ch",
        language=Language.FR,
        newsroom=newsroom,
    )
    session.add(outlet)
    session.flush()
    return outlet


def _article(
    session: Session, outlet: Outlet, url: str, *, canonical: str | None = None, **extra: Any
) -> Article:
    article = Article(
        outlet_id=outlet.id,
        url=url,
        canonical_url=canonical,
        title=extra.pop("title", "Deux Marine qui cachent mal la forêt"),
        language=Language.FR,
        published_at=NOW,
        fulltext_status=extra.pop("status", FulltextStatus.FETCHED),
        # Explicit, because every row of one transaction shares now(), and
        # which copy is older is how a tie between the copies is broken.
        created_at=NOW + timedelta(seconds=next(_created)),
        **extra,
    )
    session.add(article)
    session.flush()
    return article


def _story(session: Session, *members: Article) -> Story:
    story = Story(slug=f"story-{uuid.uuid4().hex[:10]}", status=StoryStatus.PUBLISHED)
    session.add(story)
    session.flush()
    for article in members:
        session.add(StoryArticle(story_id=story.id, article_id=article.id))
    story.article_count = len(members)
    session.flush()
    return story


def _release(session: Session, story: Story, *cited: Article, version: int = 1) -> StoryRelease:
    release = StoryRelease(
        id=uuid.uuid4(), story_id=story.id, version=version, source_revision=version
    )
    session.add(release)
    session.flush()
    for article in cited:
        session.add(
            StoryReleaseSource(release_id=release.id, article_id=article.id, is_commentary=False)
        )
    session.flush()
    return release


def _cited(session: Session, release: StoryRelease) -> list[uuid.UUID]:
    return list(
        session.scalars(
            select(StoryReleaseSource.article_id).where(StoryReleaseSource.release_id == release.id)
        )
    )


def _slug() -> str:
    return f"deux-marine-qui-cachent-mal-la-foret-{uuid.uuid4().hex[:8]}"


def test_the_rss_and_sitemap_copies_become_one_row_cited_once(pg_session: Session) -> None:
    outlet = _outlet(pg_session)
    slug = _slug()
    permalink = f"https://www.letemps.ch/articles/{slug}"
    section = f"https://www.letemps.ch/opinions/chroniques/{slug}"
    from_rss = _article(pg_session, outlet, permalink, canonical=section, teaser="Le chapeau")
    from_sitemap = _article(pg_session, outlet, section, preview_image_url="https://img/x.jpg")
    pg_session.add(
        ArticleContent(
            article_id=from_sitemap.id, fulltext="texte", purge_after=NOW, fetched_at=NOW
        )
    )
    cluster = Cluster(window_start=NOW - timedelta(days=3), window_end=NOW, params_hash="h")
    pg_session.add(cluster)
    pg_session.flush()
    for article in (from_rss, from_sitemap):
        pg_session.add(ClusterMember(cluster_id=cluster.id, article_id=article.id, similarity=0.9))
    story = _story(pg_session, from_rss, from_sitemap)
    older = _release(pg_session, story, from_sitemap, version=1)
    public = _release(pg_session, story, from_rss, from_sitemap, version=2)
    story.published_release_id = public.id
    pg_session.flush()
    slug_before = story.slug

    report = collapse_duplicates(pg_session, outlet=outlet.slug)
    pg_session.flush()
    pg_session.expire_all()

    rows = pg_session.scalars(select(Article).where(Article.outlet_id == outlet.id)).all()
    assert len(rows) == 1
    kept = rows[0]
    assert kept.url == permalink
    assert kept.canonical_url == section
    # The union of what either discovery learnt.
    assert kept.teaser == "Le chapeau"
    assert kept.preview_image_url == "https://img/x.jpg"
    assert pg_session.get(ArticleContent, kept.id) is not None
    assert report.groups == 1 and len(report.discarded) == 1

    # Rule 7: the story keeps its row, slug and public release; the release
    # lists the article once, and the older release still cites it.
    story = pg_session.get_one(Story, story.id)
    assert story.slug == slug_before
    assert story.published_release_id == public.id
    assert _cited(pg_session, public) == [kept.id]
    assert _cited(pg_session, older) == [kept.id]
    assert report.published_stories_deduplicated == {story.id}
    assert story.article_count == 1
    members = pg_session.scalars(
        select(StoryArticle.article_id).where(StoryArticle.story_id == story.id)
    ).all()
    assert members == [kept.id]
    clustered = pg_session.scalars(
        select(ClusterMember.article_id).where(ClusterMember.cluster_id == cluster.id)
    ).all()
    assert clustered == [kept.id]


def test_a_second_run_changes_nothing(pg_session: Session) -> None:
    outlet = _outlet(pg_session)
    slug = _slug()
    _article(pg_session, outlet, f"https://www.letemps.ch/articles/{slug}")
    _article(pg_session, outlet, f"https://www.letemps.ch/suisse/{slug}")
    _article(pg_session, outlet, f"https://www.letemps.ch/suisse/berne/{_slug()}")

    first = collapse_duplicates(pg_session, outlet=outlet.slug)
    second = collapse_duplicates(pg_session, outlet=outlet.slug)

    assert (first.groups, first.rekeyed) == (1, 1)
    assert (second.groups, second.rekeyed, second.discarded) == (0, 0, [])


def test_a_single_sitemap_row_moves_to_its_key_and_keeps_its_reader_link(
    pg_session: Session,
) -> None:
    """Otherwise the next RSS poll would not recognise it and insert a copy."""
    outlet = _outlet(pg_session)
    slug = _slug()
    section = f"https://www.letemps.ch/suisse/{slug}"
    article = _article(pg_session, outlet, section)

    collapse_duplicates(pg_session, outlet=outlet.slug)

    assert article.url == f"https://www.letemps.ch/articles/{slug}"
    assert article.canonical_url == section


def test_a_copy_in_another_story_leaves_that_story_but_not_its_release(
    pg_session: Session,
) -> None:
    """An article belongs to one story (decision 0011). The story that held
    only the copy loses the member from its working set; what its readers see
    is its release, and that goes on citing the article."""
    outlet = _outlet(pg_session)
    slug = _slug()
    kept = _article(pg_session, outlet, f"https://www.letemps.ch/articles/{slug}")
    copy = _article(pg_session, outlet, f"https://www.letemps.ch/monde/{slug}")
    home = _story(pg_session, kept)
    home.published_release_id = _release(pg_session, home, kept).id
    elsewhere = _story(pg_session, copy)
    elsewhere_release = _release(pg_session, elsewhere, copy)
    elsewhere.published_release_id = elsewhere_release.id
    pg_session.flush()

    report = collapse_duplicates(pg_session, outlet=outlet.slug)

    assert report.stories_losing_a_member == {elsewhere.id: elsewhere.slug}
    assert _cited(pg_session, elsewhere_release) == [kept.id]
    assert pg_session.get_one(Story, elsewhere.id).article_count == 0


def test_coverage_wins_when_a_release_cites_the_copies_as_both(pg_session: Session) -> None:
    outlet = _outlet(pg_session)
    slug = _slug()
    kept = _article(pg_session, outlet, f"https://www.letemps.ch/articles/{slug}")
    copy = _article(pg_session, outlet, f"https://www.letemps.ch/suisse/{slug}")
    story = _story(pg_session, kept, copy)
    release = StoryRelease(id=uuid.uuid4(), story_id=story.id, version=1, source_revision=1)
    pg_session.add(release)
    pg_session.flush()
    pg_session.add_all(
        [
            StoryReleaseSource(
                release_id=release.id,
                article_id=kept.id,
                is_commentary=True,
                topic_similarity=0.6,
                event_score=0.2,
            ),
            StoryReleaseSource(release_id=release.id, article_id=copy.id, is_commentary=False),
        ]
    )
    story.published_release_id = release.id
    pg_session.flush()

    collapse_duplicates(pg_session, outlet=outlet.slug)
    pg_session.expire_all()

    rows = pg_session.scalars(
        select(StoryReleaseSource).where(StoryReleaseSource.release_id == release.id)
    ).all()
    assert [(r.article_id, r.is_commentary) for r in rows] == [(kept.id, False)]
