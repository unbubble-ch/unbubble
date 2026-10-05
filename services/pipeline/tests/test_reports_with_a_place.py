"""A report check B placed on a standing story stays out of discovery, run after run.

Tracking holds such a report only in the runs in which it proposes it again,
and on a story that has grown past its founding coverage it stops proposing
it. `reports_with_a_place` reads the stored verdicts instead.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from unbubble_core.db import get_engine
from unbubble_core.enums import ArticleKind, FulltextStatus, Language, StoryStatus
from unbubble_core.models import Article, AttachmentCheck, Outlet, Story, StoryArticle
from unbubble_core.seed import load_seeds
from unbubble_pipeline.clustering.commentary import reports_with_a_place

NOW = datetime(2026, 10, 3, 5, 15, tzinfo=UTC)


@pytest.fixture
def session() -> Iterator[Session]:
    try:
        connection = get_engine().connect()
        connection.execute(text("SELECT 1"))
        connection.rollback()
    except Exception:  # absence is the answer here, not an error
        pytest.skip("Postgres not reachable; run `make up` or set UNBUBBLE_DATABASE_URL")
    transaction = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db_session
    finally:
        db_session.close()
        transaction.rollback()
        connection.close()


def _outlet(session: Session) -> Outlet:
    outlet = session.scalar(select(Outlet).limit(1))
    if outlet is None:
        load_seeds(session)
        outlet = session.scalar(select(Outlet).limit(1))
    assert outlet is not None
    return outlet


def _article(session: Session, kind: ArticleKind = ArticleKind.REPORT) -> Article:
    article = Article(
        outlet=_outlet(session),
        url=f"https://example.invalid/placed-{uuid.uuid4()}",
        title="Placed test",
        language=Language.DE,
        published_at=NOW,
        is_opinion=False,
        paywalled=False,
        is_syndication_primary=True,
        fulltext_status=FulltextStatus.PENDING,
        kind=kind,
    )
    session.add(article)
    session.flush()
    return article


def _story(session: Session, status: StoryStatus = StoryStatus.PUBLISHED) -> Story:
    story = Story(
        slug=f"placed-{uuid.uuid4()}",
        status=status,
        created_at=NOW - timedelta(days=1),
    )
    story.story_articles.append(StoryArticle(article=_article(session)))
    session.add(story)
    session.flush()
    return story


def _verdict(session: Session, story: Story, article: Article, relation: str) -> None:
    session.add(
        AttachmentCheck(
            story_id=story.id,
            article_id=article.id,
            relation=relation,
            reason="test",
            model="test",
            prompt_version="test",
            created_at=NOW - timedelta(hours=11),
        )
    )
    session.flush()


@pytest.mark.parametrize("relation", ["commentary", "same_event"])
def test_a_report_placed_on_a_standing_story_keeps_its_place(
    session: Session, relation: str
) -> None:
    story, report = _story(session), _article(session)
    _verdict(session, story, report, relation)

    assert report.id in reports_with_a_place(session)


@pytest.mark.parametrize("status", [StoryStatus.CANDIDATE, StoryStatus.MERGED])
def test_a_candidate_or_a_merged_story_is_a_place(session: Session, status: StoryStatus) -> None:
    story, report = _story(session, status), _article(session)
    _verdict(session, story, report, "commentary")

    assert report.id in reports_with_a_place(session)


def test_a_new_step_or_a_different_event_has_no_place(session: Session) -> None:
    story = _story(session)
    step, other = _article(session), _article(session)
    _verdict(session, story, step, "new_event")
    _verdict(session, story, other, "different_event")

    assert not {step.id, other.id} & reports_with_a_place(session)


def test_a_retracted_story_is_no_place(session: Session) -> None:
    story, report = _story(session, StoryStatus.RETRACTED), _article(session)
    _verdict(session, story, report, "commentary")

    assert report.id not in reports_with_a_place(session)


def test_a_member_of_a_story_is_already_placed_by_membership(session: Session) -> None:
    story, report = _story(session), _article(session)
    _verdict(session, story, report, "commentary")
    story.story_articles.append(StoryArticle(article=report))
    session.flush()

    assert report.id not in reports_with_a_place(session)


def test_a_perspective_is_the_founding_check_s_to_weigh(session: Session) -> None:
    story, perspective = _story(session), _article(session, ArticleKind.PERSPECTIVE)
    _verdict(session, story, perspective, "commentary")

    assert perspective.id not in reports_with_a_place(session)
