"""The kept corpus serves what the database holds now, never what it held.

Keeping summaries between requests is only sound if every change a summary
could show is noticed. Each test here is one way a published story's facts can
move after they were built.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_coverage import SETTINGS

from unbubble_api import corpus as corpus_module
from unbubble_api.corpus import PublishedCorpus
from unbubble_core.enums import (
    ALL_LANGUAGES,
    FulltextStatus,
    Language,
    StoryStatus,
    SynthesisStatus,
)
from unbubble_core.models import Article, Outlet, OutletRating, Story, StoryArticle, Synthesis
from unbubble_core.releases import release_story
from unbubble_core.seed import load_seeds

TRACKED = {"de": 10, "fr": 5, "it": 3}

#: A moment after anything the test transaction wrote. `updated_at` is the
#: transaction's start time, so a change made inside one test would carry the
#: same stamp as the row it changes; a later writer is what production has.
LATER = datetime.now(UTC) + timedelta(hours=1)


def _publish(
    session: Session, *, outlet_slug: str = "nzz", language: Language = Language.DE
) -> Story:
    """One published story with a single article and a release in every language."""
    outlet = session.scalar(select(Outlet).where(Outlet.slug == outlet_slug))
    assert outlet is not None
    nonce = uuid.uuid4()
    article = Article(
        outlet=outlet,
        url=f"https://example.invalid/corpus-{nonce}",
        title=f"Member headline {nonce}",
        language=language,
        published_at=datetime.now(UTC),
        is_opinion=False,
        paywalled=False,
        is_syndication_primary=True,
        fulltext_status=FulltextStatus.PENDING,
    )
    story = Story(
        slug=f"corpus-{nonce}",
        status=StoryStatus.CANDIDATE,
        source_revision=1,
        language_coverage=[language.value],
        topic_tags=["test"],
    )
    story.story_articles.append(StoryArticle(article=article))
    session.add(story)
    session.flush()
    syntheses: dict[str, Synthesis] = {}
    for code in ALL_LANGUAGES:
        synthesis = Synthesis(
            story_id=story.id,
            language=code,
            version=1,
            model="test",
            prompt_version="test",
            source_revision=1,
            input_snapshot={"outlets": {outlet_slug: []}},
            headline=f"Headline {code.value}",
            sections={
                "insight": "Ready",
                "shared_facts": f"Facts {code.value}.",
                "perspectives": [{"outlet_slug": outlet_slug, "text": "Reading", "quote": None}],
                "blind_spots": "None",
            },
            output_md="Test",
            claims=[],
            status=SynthesisStatus.PUBLISHED,
        )
        session.add(synthesis)
        syntheses[code.value] = synthesis
    session.flush()
    release_story(session, story, syntheses)
    session.flush()
    return story


@pytest.fixture
def seeded(session: Session) -> Session:
    load_seeds(session)
    session.flush()
    return session


def _summary(kept: PublishedCorpus, session: Session, story: Story):  # type: ignore[no-untyped-def]
    read = kept.read(session, SETTINGS, TRACKED)
    return next(s for s in read.summaries if s.id == story.id)


def test_an_unchanged_story_is_not_built_twice(seeded: Session) -> None:
    story = _publish(seeded)
    kept = PublishedCorpus()

    first = _summary(kept, seeded, story)

    assert _summary(kept, seeded, story) is first


def test_ranking_summaries_carry_no_headline_and_shown_ones_carry_the_reader_s(
    seeded: Session,
) -> None:
    """The headline is the one part of a summary that depends on who is reading."""
    story = _publish(seeded)
    read = PublishedCorpus().read(seeded, SETTINGS, TRACKED)

    french = read.headed(seeded, [story.id], Language.FR)[story.id]

    assert next(s for s in read.summaries if s.id == story.id).title == ""
    assert (french.title, french.summary) == ("Headline fr", "Facts fr.")


def test_a_changed_article_rebuilds_its_story(seeded: Session) -> None:
    """An article can be read again after its release was frozen.

    A reclassified kind or a corrected field belongs to the article row, not to
    the immutable release, so the release id alone would keep serving the old
    reading (`queries.released_sources`).
    """
    story = _publish(seeded)
    kept = PublishedCorpus()
    assert _summary(kept, seeded, story).coverage.by_language == {"de": 1}

    article = story.story_articles[0].article
    article.language = Language.FR
    article.updated_at = LATER
    seeded.flush()

    assert _summary(kept, seeded, story).coverage.by_language == {"fr": 1}


def test_a_changed_story_row_rebuilds_it(seeded: Session) -> None:
    story = _publish(seeded)
    kept = PublishedCorpus()
    _summary(kept, seeded, story)

    activity = datetime(2026, 12, 1, tzinfo=UTC)
    story.last_activity_at = activity
    story.updated_at = LATER
    seeded.flush()

    assert _summary(kept, seeded, story).last_activity_at == activity


def test_a_withdrawn_story_leaves_the_corpus(seeded: Session) -> None:
    """Rule 7's other half: an operator's withdrawal takes effect on the next read."""
    story = _publish(seeded)
    kept = PublishedCorpus()
    _summary(kept, seeded, story)

    story.status = StoryStatus.RETRACTED
    seeded.flush()

    assert story.id not in {s.id for s in kept.read(seeded, SETTINGS, TRACKED).summaries}


def test_a_rating_change_rebuilds_every_story(seeded: Session) -> None:
    """A lean bucket is baked into every summary that names the outlet.

    Serving a summary built on last month's rating beside one built on today's
    would put two different cuts on one page (rule 2).
    """
    story = _publish(seeded)
    kept = PublishedCorpus()
    before = _summary(kept, seeded, story)

    rating = seeded.scalars(select(OutletRating)).first()
    assert rating is not None
    seeded.delete(rating)
    seeded.flush()

    assert _summary(kept, seeded, story) is not before


def test_a_different_configuration_rebuilds_every_story(seeded: Session) -> None:
    story = _publish(seeded)
    kept = PublishedCorpus()
    before = _summary(kept, seeded, story)

    moved = SETTINGS.model_copy(update={"lean_left_max": SETTINGS.lean_left_max - 1.0})
    read = kept.read(seeded, moved, TRACKED)

    assert next(s for s in read.summaries if s.id == story.id) is not before


def test_a_first_build_larger_than_one_batch_builds_everything(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(corpus_module, "BATCH", 1)
    stories = [_publish(seeded), _publish(seeded)]

    built = {s.id for s in PublishedCorpus().read(seeded, SETTINGS, TRACKED).summaries}

    assert {story.id for story in stories} <= built
