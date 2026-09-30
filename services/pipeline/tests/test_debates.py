"""Debate stories: perspectives from several newsrooms arguing one question, no event.

The same-event gate cannot form these, and the measured poles publish mostly
this kind of piece (docs/decisions/0012). The cases here are the boundaries:
what counts as a voice, how many make a debate, and that a report or a digest
never slips in under the heading.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import numpy as np

from unbubble_core.config import Settings
from unbubble_core.enums import ArticleKind
from unbubble_pipeline.clustering.confirm import Questions
from unbubble_pipeline.clustering.debates import (
    anchor_scores,
    decide,
    on_the_debates_question,
    topic_edges,
)
from unbubble_pipeline.clustering.rerank_edges import ordered
from unbubble_pipeline.clustering.tracking import OpenStory, assign

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]


def _piece(
    newsroom: uuid.UUID | None = None,
    *,
    kind: ArticleKind | None = ArticleKind.PERSPECTIVE,
    title: str = "Kommentar: Neutral ist nicht neutral",
    lean: float | None = None,
) -> SimpleNamespace:
    """A piece from a newsroom; ``lean`` is its title's measured fög position, if any."""
    from unbubble_core.enums import RatingDimension

    nid = newsroom or uuid.uuid4()
    ratings = (
        [SimpleNamespace(dimension=RatingDimension.LEFT_RIGHT, value=lean, side=None)]
        if lean is not None
        else []
    )
    outlet = SimpleNamespace(newsroom_id=nid, ratings=ratings)
    return SimpleNamespace(
        id=uuid.uuid4(),
        outlet=outlet,
        kind=kind,
        title=title,
        syndication_group_id=None,
        published_at=None,
    )


def test_three_newsrooms_arguing_one_subject_are_a_debate() -> None:
    verdict = decide([_piece(), _piece(), _piece()], settings=SETTINGS)  # type: ignore[arg-type]
    assert verdict.promote and verdict.reason == "promoted" and len(verdict.newsrooms) == 3


def test_two_newsrooms_on_two_measured_sides_are_a_debate() -> None:
    """Two newsrooms are not three, but two sides of the scale are the
    comparison the section exists for: WOZ against Blick on health premiums,
    Le Temps against the Tages-Anzeiger on assisted dying (decision 0014)."""
    left, centre = _piece(lean=-79.0), _piece(lean=-14.0)
    verdict = decide([left, centre], settings=SETTINGS)
    assert verdict.promote and verdict.reason == "promoted"


def test_two_newsrooms_on_one_side_still_need_a_third_voice() -> None:
    verdict = decide([_piece(lean=40.0), _piece(lean=59.0)], settings=SETTINGS)
    assert not verdict.promote and verdict.reason == "below_floor"


def test_an_unrated_title_is_no_side() -> None:
    """One rated and one unrated newsroom is not a measured contrast."""
    verdict = decide([_piece(lean=-79.0), _piece()], settings=SETTINGS)
    assert not verdict.promote
    off = Settings(_env_file=None, debate_two_sides_suffice=False)  # type: ignore[call-arg]
    assert not decide([_piece(lean=-79.0), _piece(lean=59.0)], settings=off).promote


def test_three_pieces_from_two_newsrooms_are_not() -> None:
    shared = uuid.uuid4()
    verdict = decide([_piece(shared), _piece(shared), _piece()], settings=SETTINGS)  # type: ignore[arg-type]
    assert not verdict.promote and verdict.reason == "below_floor"


def test_only_perspectives_are_voices() -> None:
    """The section's heading claims positions; one report makes it false, a
    discard -- a Weltwoche Daily bundle, a letters page -- is nobody's
    position, and an article nobody has classified is not counted as one."""
    for kind in (ArticleKind.REPORT, ArticleKind.DISCARD, None):
        verdict = decide([_piece(), _piece(), _piece(kind=kind)], settings=SETTINGS)  # type: ignore[arg-type]
        assert not verdict.promote and verdict.reason == "not_perspective", kind


def test_a_digest_is_not_a_voice() -> None:
    digest = _piece(title="AfD siegt. Polizei gelobt. ETH will Kernkraft. Diplomatin sorgt sich.")
    verdict = decide([_piece(), _piece(), digest], settings=SETTINGS)  # type: ignore[arg-type]
    assert not verdict.promote and verdict.reason == "digest"


def test_a_standing_column_head_is_allowed() -> None:
    """«Kommentar:» is exactly the head an opinion piece recurs under; the event
    gate's standing-column rule would reject every one of them."""
    pieces = [
        _piece(title="Kommentar: Erstens"),
        _piece(title="Kommentar: Zweitens"),
        _piece(title="Kommentar: Drittens"),
    ]
    assert decide(pieces, settings=SETTINGS).promote  # type: ignore[arg-type]


def test_subject_edges_link_only_above_the_floor() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    vectors = {a: [1.0, 0.0], b: [0.9, 0.44], c: [0.0, 1.0]}
    edges, scores = topic_edges([a, b, c], vectors, floor=0.56, neighbours=5)
    pairs = {frozenset((e.a, e.b)) for e in edges}
    assert frozenset((a, b)) in pairs
    assert frozenset((a, c)) not in pairs
    assert scores[ordered(a, b)] > 0.85
    # Both directions of one pair yield one edge.
    assert len(edges) == len(pairs)


def test_a_fourth_voice_joins_the_debate_it_is_closest_to() -> None:
    """Joining goes through the same one-story-or-none rule as event tracking,
    with subject similarity in place of the cross-encoder."""
    anchors_a, anchors_b = [uuid.uuid4(), uuid.uuid4()], [uuid.uuid4(), uuid.uuid4()]
    newcomer, stranger = uuid.uuid4(), uuid.uuid4()
    v = {
        anchors_a[0]: [1.0, 0.0, 0.0],
        anchors_a[1]: [0.95, 0.3, 0.0],
        anchors_b[0]: [0.0, 1.0, 0.0],
        anchors_b[1]: [0.0, 0.95, 0.3],
        newcomer: [0.9, 0.1, 0.0],
        stranger: [0.0, 0.0, 1.0],
    }
    a = OpenStory(story_id=uuid.uuid4(), anchors=tuple(anchors_a), members=frozenset(anchors_a))
    b = OpenStory(story_id=uuid.uuid4(), anchors=tuple(anchors_b), members=frozenset(anchors_b))
    scores = anchor_scores([newcomer, stranger], [*anchors_a, *anchors_b], v)

    chosen = assign(
        {newcomer: [a.story_id, b.story_id], stranger: [a.story_id, b.story_id]},
        {a.story_id: a, b.story_id: b},
        scores,
        threshold=SETTINGS.debate_topic_min,
    )

    assert chosen == {newcomer: a.story_id}
    assert np.isclose(
        scores[ordered(newcomer, anchors_a[0])], 0.9 / np.linalg.norm([0.9, 0.1, 0.0])
    )


def test_a_newcomer_joins_only_under_the_debates_own_question() -> None:
    """Subject proposes, the question decides (decision 0023). The debate's
    question is the one holding most of its founders."""
    founders = [_piece(), _piece(), _piece()]
    on_question, off_question, alone = _piece(), _piece(), _piece()
    answer = Questions(
        groups=(
            (founders[0].id, founders[1].id, on_question.id),
            (founders[2].id, off_question.id),
        ),
        questions=("Should the CDU cooperate with the AfD?", "Should the AfD be banned?"),
        unrelated=(alone.id,),
    )

    kept = on_the_debates_question(answer, founders, [on_question, off_question, alone])  # type: ignore[arg-type]

    assert kept == [on_question]


def test_a_debate_whose_founders_share_no_question_takes_nobody() -> None:
    founders = [_piece(), _piece()]
    newcomer = _piece()
    answer = Questions(
        groups=(), questions=(), unrelated=(founders[0].id, founders[1].id, newcomer.id)
    )
    assert on_the_debates_question(answer, founders, [newcomer]) == []  # type: ignore[arg-type]
