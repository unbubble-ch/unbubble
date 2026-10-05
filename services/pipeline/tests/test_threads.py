"""Subjects grow from stored links, only grow, and are named once in each language."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from unbubble_core.db import get_engine
from unbubble_core.enums import ArticleKind, FulltextStatus, Language, StoryStatus, SynthesisStatus
from unbubble_core.llm.client import CallResult
from unbubble_core.models import (
    Article,
    AttachmentCheck,
    Outlet,
    Story,
    StoryArticle,
    StoryFollowUp,
    StoryRelease,
    StoryThread,
    StoryThreadMember,
    SubjectCheck,
    Synthesis,
)
from unbubble_core.seed import load_seeds
from unbubble_pipeline.clustering.threads import (
    FOLLOW_UP,
    PLACEMENT,
    Edge,
    SubjectVerdict,
    ThreadLabel,
    grow,
    label_problems,
    label_threads,
    plan,
    read_edges,
)

NOW = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


# --- the rule, without a database ------------------------------------------------


def test_two_linked_stories_found_a_subject() -> None:
    a, b = _ids(2)

    result = plan([Edge(b, a, FOLLOW_UP)], {}, {})

    assert result.created == [sorted([(a, FOLLOW_UP), (b, FOLLOW_UP)], key=lambda m: str(m[0]))]
    assert not result.added and not result.joined


def test_a_story_linked_to_a_member_joins_its_subject() -> None:
    a, b, c = _ids(3)
    thread = uuid.uuid4()

    result = plan([Edge(c, b, PLACEMENT)], {a: thread, b: thread}, {thread: (NOW, "t")})

    assert result.added == [(c, thread, PLACEMENT)]
    assert not result.created


def test_a_link_between_two_subjects_joins_the_newer_into_the_older() -> None:
    a, b = _ids(2)
    older, newer = uuid.uuid4(), uuid.uuid4()
    order = {older: (NOW - timedelta(days=1), "o"), newer: (NOW, "n")}

    result = plan([Edge(b, a, FOLLOW_UP)], {a: older, b: newer}, order)

    assert result.joined == [(newer, older)]
    assert not result.added, "a member of the joined subject moves with it, it is not added"


def test_nothing_is_written_twice() -> None:
    a, b = _ids(2)
    thread = uuid.uuid4()

    result = plan([Edge(b, a, FOLLOW_UP)], {a: thread, b: thread}, {thread: (NOW, "t")})

    assert not result.created and not result.added and not result.joined


def test_a_follow_up_outranks_a_placement_as_the_reason() -> None:
    a, b, c = _ids(3)

    result = plan([Edge(b, a, PLACEMENT), Edge(c, b, FOLLOW_UP)], {}, {})

    reasons = dict(result.created[0])
    assert reasons[b] == FOLLOW_UP and reasons[c] == FOLLOW_UP and reasons[a] == PLACEMENT


@pytest.mark.parametrize(
    ("label", "ok"),
    [
        ("Mustermann-Rücktritt", True),
        ("Rücktritt von Guy Mustermann", True),
        ("Mustermann tritt zurück, die SVP sucht einen Nachfolger für ihn.", False),
        ("Rücktritt von Ueli Maurer", False),
        ("", False),
    ],
)
def test_a_name_is_a_heading_from_the_headlines(label: str, ok: bool) -> None:
    headlines = [
        "Bundesrat Guy Mustermann tritt per Ende Jahr zurück",
        "Nach Mustermanns Rücktritt: SVP sucht Nachfolge",
    ]

    assert (label_problems(label, headlines) == []) is ok


# --- against the database ----------------------------------------------------------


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


def _article(session: Session) -> Article:
    return _titled(session, "Thread test")


def _titled(session: Session, title: str) -> Article:
    article = Article(
        outlet=_outlet(session),
        url=f"https://example.invalid/thread-{uuid.uuid4()}",
        title=title,
        language=Language.DE,
        published_at=NOW,
        is_opinion=False,
        paywalled=False,
        is_syndication_primary=True,
        fulltext_status=FulltextStatus.PENDING,
        kind=ArticleKind.REPORT,
    )
    session.add(article)
    session.flush()
    return article


def _story(
    session: Session,
    founded: datetime,
    founders: list[Article],
    status: StoryStatus = StoryStatus.CANDIDATE,
) -> Story:
    story = Story(slug=f"thread-{uuid.uuid4()}", status=status, created_at=founded)
    session.add(story)
    session.flush()
    session.add_all(
        StoryArticle(story_id=story.id, article_id=a.id, added_at=founded) for a in founders
    )
    session.flush()
    return story


def _verdict(session: Session, story: Story, article: Article, relation: str, at: datetime) -> None:
    session.add(
        AttachmentCheck(
            story_id=story.id,
            article_id=article.id,
            relation=relation,
            reason="test",
            model="test",
            prompt_version="test",
            created_at=at,
        )
    )
    session.flush()


def _publish(session: Session, story: Story, headlines: dict[Language, str]) -> None:
    release = StoryRelease(story_id=story.id, version=1, source_revision=1)
    session.add(release)
    session.flush()
    story.status = StoryStatus.PUBLISHED
    story.published_release_id = release.id
    for language, headline in headlines.items():
        session.add(
            Synthesis(
                story_id=story.id,
                release_id=release.id,
                language=language,
                version=1,
                status=SynthesisStatus.PUBLISHED,
                headline=headline,
                sections={},
                input_snapshot={},
                output_md=headline,
                claims=[],
                model="test",
                prompt_version="test",
            )
        )
    session.flush()


def _ours(session: Session, *stories: Story) -> dict[uuid.UUID, uuid.UUID]:
    rows = session.execute(
        select(StoryThreadMember.story_id, StoryThreadMember.thread_id).where(
            StoryThreadMember.story_id.in_([s.id for s in stories])
        )
    )
    return dict(rows.all())


def test_a_placement_needs_half_the_founders(session: Session) -> None:
    event = _story(session, NOW - timedelta(days=1), [_article(session)])
    placed, unplaced = _article(session), _article(session)
    _verdict(session, event, placed, "commentary", NOW - timedelta(hours=2))
    half = _story(session, NOW, [placed, unplaced])
    third = _story(session, NOW, [_article(session), _article(session)])
    _verdict(
        session,
        event,
        session.get(Article, third.story_articles[0].article_id),
        "commentary",
        NOW + timedelta(hours=1),
    )  # type: ignore[arg-type]

    edges = {(e.story_id, e.other_id, e.via) for e in read_edges(session)}

    assert (half.id, event.id, PLACEMENT) in edges
    assert not any(e[0] == third.id for e in edges), "a verdict after the founding says nothing"


def test_grow_founds_joins_and_reads_through_merges(session: Session, settings: Any) -> None:
    client = _Client()
    first = _story(session, NOW - timedelta(days=2), [_article(session)])
    step = _story(session, NOW - timedelta(days=1), [_article(session)])
    session.add(
        StoryFollowUp(
            later_story_id=step.id, earlier_story_id=first.id, founders_on_earlier=1, founders=1
        )
    )
    session.flush()

    grow(session, client, settings())  # type: ignore[arg-type]
    threads = _ours(session, first, step)
    assert len(threads) == 2 and len(set(threads.values())) == 1

    # A duplicate of the step, merged into it, brings its own follow-up along.
    duplicate = _story(session, NOW - timedelta(hours=20), [_article(session)])
    later = _story(session, NOW, [_article(session)])
    session.add(
        StoryFollowUp(
            later_story_id=later.id,
            earlier_story_id=duplicate.id,
            founders_on_earlier=1,
            founders=1,
        )
    )
    duplicate.status, duplicate.merged_into_id = StoryStatus.MERGED, step.id
    session.flush()

    grow(session, client, settings())  # type: ignore[arg-type]
    assert _ours(session, later)[later.id] == threads[first.id]
    assert duplicate.id not in _ours(session, duplicate), "a merged story stands for its keeper"
    again = grow(session, client, settings())  # type: ignore[arg-type]
    assert again["thread_members_added"] == 0, "a second run writes nothing"
    assert again["subject_checks"] == 0, "a judged pair is not asked again"


class _Client:
    """Names subjects from `labels`, and confirms every link unless its later
    story's founding headline contains a word in `refuse`."""

    def __init__(self, labels: dict[str, str] | None = None, refuse: tuple[str, ...] = ()) -> None:
        self.labels = labels or {}
        self.refuse = refuse
        self.calls: list[dict[str, Any]] = []

    def structured(self, **kwargs: Any) -> tuple[Any, CallResult]:
        self.calls.append(kwargs)
        result = CallResult(model="openai/test", cost_usd=0.0)
        if kwargs["schema"] is SubjectVerdict:
            later = kwargs["user"].rsplit("<later>", 1)[1]
            refused = any(word in later for word in self.refuse)
            return SubjectVerdict(same_subject=not refused, reason="test"), result
        language = kwargs["user"].rsplit(" ", 1)[-1].rstrip(".\n")
        return ThreadLabel(label=self.labels[language]), result


def test_a_link_the_subject_check_refuses_joins_nothing(session: Session, settings: Any) -> None:
    mine = _story(
        session, NOW - timedelta(days=2), [_titled(session, "Minenexplosion in der Zone")]
    )
    rocket = _story(session, NOW, [_titled(session, "Raketentest im Norden")])
    session.add(
        StoryFollowUp(
            later_story_id=rocket.id, earlier_story_id=mine.id, founders_on_earlier=1, founders=1
        )
    )
    session.flush()

    grown = grow(session, _Client(refuse=("Raketentest",)), settings())  # type: ignore[arg-type]

    assert not _ours(session, mine, rocket)
    assert grown["subject_checks_refused"] >= 1
    stored = session.get(SubjectCheck, (mine.id, rocket.id))
    assert stored is not None and stored.same_subject is False, "earlier story first"


def _named_pair(session: Session, settings: Any) -> tuple[Story, Story]:
    first = _story(session, NOW - timedelta(days=1), [_article(session)])
    step = _story(session, NOW, [_article(session)])
    _publish(
        session,
        first,
        {
            Language.DE: "Bundesrat Guy Mustermann tritt per Ende Jahr zurück",
            Language.FR: "Le conseiller fédéral Guy Mustermann démissionne",
            Language.IT: "Il consigliere federale Guy Mustermann si dimette",
        },
    )
    _publish(
        session,
        step,
        {
            Language.DE: "Nach Mustermanns Rücktritt: SVP sucht Nachfolge",
            Language.FR: "Après la démission de Mustermann, l'UDC cherche un successeur",
            Language.IT: "Dopo le dimissioni di Mustermann, l'UDC cerca un successore",
        },
    )
    session.add(
        StoryFollowUp(
            later_story_id=step.id, earlier_story_id=first.id, founders_on_earlier=1, founders=1
        )
    )
    session.flush()
    grow(session, _Client(), settings())  # type: ignore[arg-type]
    return first, step


def test_a_subject_is_named_in_each_language_from_that_language(
    session: Session, settings: Any
) -> None:
    first, _ = _named_pair(session, settings)
    client = _Client(
        {
            "Deutsch": "Mustermann-Rücktritt",
            "français": "Démission de Mustermann",
            "italiano": "Dimissioni di Mustermann",
        }
    )

    label_threads(session, client, settings())  # type: ignore[arg-type]

    thread = session.get(StoryThread, _ours(session, first)[first.id])
    assert thread is not None
    assert thread.label == {
        "de": "Mustermann-Rücktritt",
        "fr": "Démission de Mustermann",
        "it": "Dimissioni di Mustermann",
    }
    ours = [c["user"] for c in client.calls if "Mustermann démissionne" in c["user"]]
    assert len(ours) == 1 and "dimette" not in ours[0], "French is named from French alone"
    client.calls.clear()
    label_threads(session, client, settings())  # type: ignore[arg-type]
    assert not [c for c in client.calls if "Mustermann" in c["user"]], "a name is written once"


def test_a_refused_name_in_one_language_leaves_the_subject_unnamed(
    session: Session, settings: Any
) -> None:
    first, _ = _named_pair(session, settings)
    client = _Client(
        {
            "Deutsch": "Mustermann-Rücktritt",
            "français": "Démission de Maurer",
            "italiano": "Dimissioni di Mustermann",
        }
    )

    outcome = label_threads(session, client, settings())  # type: ignore[arg-type]

    thread = session.get(StoryThread, _ours(session, first)[first.id])
    assert outcome.refused >= 1 and thread is not None and thread.label is None


def test_a_follow_up_is_written_beside_its_subject_s_earlier_headlines(
    session: Session, settings: Any
) -> None:
    from unbubble_pipeline.synthesis import prompting

    first, _step = _named_pair(session, settings)
    later = _story(session, NOW + timedelta(days=1), [_article(session)])
    session.add(
        StoryThreadMember(
            story_id=later.id, thread_id=_ours(session, first)[first.id], via="follow_up"
        )
    )
    session.flush()

    steps = prompting.earlier_steps(later)

    assert [s["headline"] for s in steps["fr"]] == [
        "Après la démission de Mustermann, l'UDC cherche un successeur",
        "Le conseiller fédéral Guy Mustermann démissionne",
    ], "newest first, each language from its own headlines"
    assert prompting.earlier_steps(first) == {}, "the first step has nothing before it"
    rendered = prompting.render_earlier_steps({"earlier_steps": steps}, Language.IT)
    assert rendered.count("<step") == 2 and "démission" not in rendered
