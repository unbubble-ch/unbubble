"""A story release commits one complete source-and-synthesis snapshot."""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from unbubble_core.enums import (
    ALL_LANGUAGES,
    ArticleKind,
    FulltextStatus,
    Language,
    StoryStatus,
    SynthesisStatus,
)
from unbubble_core.models import (
    Article,
    Outlet,
    Story,
    StoryArticle,
    StoryRelease,
    StoryReleaseSource,
    Synthesis,
)
from unbubble_core.releases import ReleaseNotReadyError, release_story
from unbubble_core.seed import load_seeds


class FakeSession:
    def __init__(self, story: SimpleNamespace) -> None:
        self.story = story
        self.scalar_calls = 0
        self.added: list[object] = []

    def scalar(self, _statement: object) -> object:
        self.scalar_calls += 1
        return self.story if self.scalar_calls == 1 else 0

    def add(self, value: object) -> None:
        self.added.append(value)

    def flush(self) -> None:
        pass


def _draft(story_id: uuid.UUID, language: Language, revision: int = 2) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        story_id=story_id,
        language=language,
        status=SynthesisStatus.PUBLISHED,
        source_revision=revision,
        sections={"insight": "Ready", "shared_facts": "Facts", "perspectives": ["Reading"]},
        input_snapshot={"outlets": {"member": []}},
        release_id=None,
    )


def test_release_atomically_pins_sources_and_all_languages() -> None:
    story_id = uuid.uuid4()
    report = SimpleNamespace(
        article_id=uuid.uuid4(),
        article=SimpleNamespace(outlet=SimpleNamespace(slug="member")),
        added_at=None,
    )
    opinion = SimpleNamespace(
        article_id=uuid.uuid4(),
        article=SimpleNamespace(
            kind=ArticleKind.PERSPECTIVE, outlet=SimpleNamespace(slug="commentary")
        ),
        topic_similarity=0.7,
        event_score=0.1,
        added_at=None,
    )
    provisional = SimpleNamespace(
        article_id=uuid.uuid4(),
        article=SimpleNamespace(kind=None, outlet=SimpleNamespace(slug="provisional")),
        topic_similarity=0.8,
        event_score=0.1,
        added_at=None,
    )
    story = SimpleNamespace(
        id=story_id,
        slug="release-test",
        status=StoryStatus.PUBLISHED,
        source_revision=2,
        language_coverage=["de", "fr"],
        topic_tags=["politics"],
        story_articles=[report],
        commentary=[opinion, provisional],
        published_release_id=None,
        published_release=None,
    )
    syntheses = {language.value: _draft(story_id, language) for language in ALL_LANGUAGES}
    session = FakeSession(story)

    release = release_story(session, story, syntheses)  # type: ignore[arg-type]

    assert isinstance(release, StoryRelease)
    assert release.version == 1
    assert story.published_release_id == release.id
    assert story.published_release is release
    assert {draft.release_id for draft in syntheses.values()} == {release.id}
    sources = [row for row in session.added if isinstance(row, StoryReleaseSource)]
    assert {(row.article_id, row.is_commentary) for row in sources} == {
        (report.article_id, False),
        (opinion.article_id, True),
    }


def test_release_refuses_an_incomplete_language_set_without_moving_pointer() -> None:
    story_id = uuid.uuid4()
    story = SimpleNamespace(
        id=story_id,
        slug="incomplete",
        status=StoryStatus.PUBLISHED,
        source_revision=1,
        published_release_id=uuid.uuid4(),
        story_articles=[],
        commentary=[],
    )
    old_pointer = story.published_release_id
    session = FakeSession(story)
    german_only = {Language.DE.value: _draft(story_id, Language.DE, revision=1)}

    with pytest.raises(ReleaseNotReadyError, match="missing"):
        release_story(session, story, german_only)  # type: ignore[arg-type]

    assert story.published_release_id == old_pointer
    assert not session.added


def test_release_accepts_a_valid_synthesis_without_optional_insight() -> None:
    story_id = uuid.uuid4()
    report = SimpleNamespace(
        article_id=uuid.uuid4(),
        article=SimpleNamespace(outlet=SimpleNamespace(slug="member")),
        added_at=None,
    )
    story = SimpleNamespace(
        id=story_id,
        slug="no-insight",
        status=StoryStatus.PUBLISHED,
        source_revision=2,
        language_coverage=["de"],
        topic_tags=[],
        story_articles=[report],
        commentary=[],
        published_release_id=None,
        published_release=None,
    )
    syntheses = {language.value: _draft(story_id, language) for language in ALL_LANGUAGES}
    for synthesis in syntheses.values():
        synthesis.sections["insight"] = ""

    release = release_story(FakeSession(story), story, syntheses)  # type: ignore[arg-type]

    assert story.published_release_id == release.id


@pytest.mark.parametrize("missing", ["shared_facts", "perspectives"])
def test_release_refuses_missing_required_content(missing: str) -> None:
    story_id = uuid.uuid4()
    story = SimpleNamespace(
        id=story_id,
        slug=f"missing-{missing}",
        status=StoryStatus.PUBLISHED,
        source_revision=2,
        language_coverage=["de"],
        topic_tags=[],
        story_articles=[],
        commentary=[],
        published_release_id=None,
    )
    syntheses = {language.value: _draft(story_id, language) for language in ALL_LANGUAGES}
    syntheses["de"].sections[missing] = "" if missing == "shared_facts" else []
    session = FakeSession(story)
    complaint = missing.replace("_", " ")

    with pytest.raises(ReleaseNotReadyError, match=complaint):
        release_story(session, story, syntheses)  # type: ignore[arg-type]


def test_release_refuses_synthesis_that_names_an_unreleased_outlet() -> None:
    story_id = uuid.uuid4()
    story = SimpleNamespace(
        id=story_id,
        slug="mismatch",
        status=StoryStatus.PUBLISHED,
        source_revision=2,
        language_coverage=["de"],
        topic_tags=[],
        story_articles=[
            SimpleNamespace(
                article_id=uuid.uuid4(),
                article=SimpleNamespace(outlet=SimpleNamespace(slug="visible")),
                added_at=None,
            )
        ],
        commentary=[],
        published_release_id=uuid.uuid4(),
    )
    syntheses = {language.value: _draft(story_id, language) for language in ALL_LANGUAGES}
    for synthesis in syntheses.values():
        synthesis.input_snapshot = {"outlets": {"visible": [], "hidden": []}}
    old_pointer = story.published_release_id
    session = FakeSession(story)

    with pytest.raises(ReleaseNotReadyError, match="hidden"):
        release_story(session, story, syntheses)  # type: ignore[arg-type]

    assert story.published_release_id == old_pointer
    assert not session.added


def test_release_round_trip_uses_one_database_transaction(session: Session) -> None:
    load_seeds(session)
    outlet = session.scalar(select(Outlet).where(Outlet.slug == "nzz"))
    assert outlet is not None
    nonce = uuid.uuid4()
    article = Article(
        outlet=outlet,
        url=f"https://example.invalid/release-{nonce}",
        title="Atomic release test",
        language=Language.DE,
        published_at=datetime.now(UTC),
        is_opinion=False,
        paywalled=False,
        is_syndication_primary=True,
        fulltext_status=FulltextStatus.PENDING,
    )
    story = Story(
        slug=f"atomic-release-{nonce}",
        status=StoryStatus.CANDIDATE,
        source_revision=1,
        language_coverage=["de"],
        topic_tags=["test"],
    )
    story.story_articles.append(StoryArticle(article=article))
    session.add(story)
    session.flush()

    syntheses: dict[str, Synthesis] = {}
    for language in ALL_LANGUAGES:
        synthesis = Synthesis(
            story_id=story.id,
            language=language,
            version=1,
            model="test",
            prompt_version="test",
            source_revision=1,
            input_snapshot={"outlets": {"nzz": []}},
            headline="Test",
            sections={
                "insight": "Ready",
                "shared_facts": "Facts",
                "perspectives": [{"outlet_slug": "nzz", "text": "Reading", "quote": None}],
                "blind_spots": "None",
            },
            output_md="Test",
            claims=[],
            status=SynthesisStatus.PUBLISHED,
        )
        session.add(synthesis)
        syntheses[language.value] = synthesis
    session.flush()

    released = release_story(session, story, syntheses)
    session.flush()
    released_id = released.id
    session.expire_all()

    stored = session.scalar(
        select(Story)
        .where(Story.id == story.id)
        .options(
            selectinload(Story.published_release).selectinload(StoryRelease.sources),
            selectinload(Story.published_release).selectinload(StoryRelease.syntheses),
        )
    )
    assert stored is not None
    assert stored.published_release_id == released_id
    assert stored.published_release is not None
    assert stored.published_release.source_revision == 1
    assert [source.article_id for source in stored.published_release.sources] == [article.id]
    assert {synthesis.language for synthesis in stored.published_release.syntheses} == set(
        ALL_LANGUAGES
    )
