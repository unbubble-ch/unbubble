"""Growing a story and minting one, and the property that makes hourly re-runs free.

Which story an article belongs to is decided in `clustering.tracking`; this
module only writes. The property under test throughout is that adding what a
story already has changes nothing at all -- not a row, not a revision -- and
that the counts a story carries describe its whole membership rather than the
articles that happened to arrive this run (a story of twenty-seven said
thirteen on 185 of 412 rows before `refresh_counts` read the membership).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from unbubble_core.enums import Language, StoryStatus
from unbubble_core.models import Article, Outlet, Story, StoryArticle
from unbubble_pipeline.clustering.stories import attach_articles, create_story, refresh_counts


def _outlet() -> Outlet:
    outlet = Outlet(slug=f"o-{uuid.uuid4().hex[:6]}", name="O")
    outlet.id = uuid.uuid4()
    outlet.newsroom_id = uuid.uuid4()
    return outlet


def _article(
    outlet: Outlet | None = None, *, minutes_ago: int = 0, language: Language = Language.DE
) -> Article:
    article = Article(
        url=f"https://example.ch/{uuid.uuid4()}",
        title="Eine Meldung",
        language=language,
        published_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
    )
    article.id = uuid.uuid4()
    article.outlet = outlet or _outlet()
    article.outlet_id = article.outlet.id
    return article


def _story() -> Story:
    story = Story(slug=f"story-{uuid.uuid4().hex[:8]}", status=StoryStatus.CANDIDATE)
    story.id = uuid.uuid4()
    story.source_revision = 1
    return story


def test_counts_describe_the_whole_membership() -> None:
    """Two articles from one newsroom and one from another: three articles, two
    newsrooms, both languages -- read from every member, not from this run's
    arrivals."""
    shared = _outlet()
    members = [_article(shared), _article(shared, language=Language.FR), _article()]
    story = _story()

    refresh_counts(story, members)

    assert story.article_count == 3
    assert story.newsroom_count == 2
    assert story.language_coverage == ["de", "fr"]


def test_first_published_only_moves_earlier() -> None:
    story = _story()
    refresh_counts(story, [_article(minutes_ago=10)])
    first = story.first_published_at
    refresh_counts(story, [_article(minutes_ago=10), _article(minutes_ago=0)])
    assert story.first_published_at == first
    refresh_counts(story, [_article(minutes_ago=60)])
    assert story.first_published_at is not None and story.first_published_at < first


def test_attaching_what_the_story_has_changes_nothing(fake_session) -> None:  # type: ignore[no-untyped-def]
    """The idempotence that makes an hourly run free: same members in, same
    revision out, no rows written, so nothing downstream re-synthesises."""
    session = fake_session()
    story = _story()
    members = [_article(), _article()]

    added = attach_articles(session, story, list(members), members=members)

    assert added == 0
    assert story.source_revision == 1
    assert session.added == []


def test_a_new_member_moves_the_revision_and_the_counts(fake_session) -> None:  # type: ignore[no-untyped-def]
    session = fake_session()
    story = _story()
    members = [_article()]
    newcomer = _article()

    added = attach_articles(session, story, [newcomer, members[0]], members=members)

    assert added == 1
    assert story.source_revision == 2
    assert [type(row) for row in session.added] == [StoryArticle]
    assert session.added[0].article_id == newcomer.id
    assert story.article_count == 2
    assert newcomer in members


def test_a_new_story_is_a_candidate_with_its_members(fake_session) -> None:  # type: ignore[no-untyped-def]
    """A story is never born published: publication is a release, taken after
    three syntheses exist (docs/ARCHITECTURE.md 6)."""

    class _Session(fake_session):  # type: ignore[misc, valid-type]
        def flush(self) -> None:
            super().flush()
            for obj in self.added:
                if getattr(obj, "id", None) is None and hasattr(type(obj), "id"):
                    obj.id = uuid.uuid4()

    session = _Session()
    articles = [_article(), _article(), _article()]

    story = create_story(session, cluster_id=uuid.uuid4(), slug="ein-ereignis", articles=articles)

    assert story.status == StoryStatus.CANDIDATE
    assert story.article_count == 3 and story.newsroom_count == 3
    links = [row for row in session.added if isinstance(row, StoryArticle)]
    assert {link.article_id for link in links} == {a.id for a in articles}
    assert all(link.story_id == story.id for link in links)
