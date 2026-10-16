"""The language-model checks on discovery clusters and tracking candidates.

Measured on 100 hand-labelled founding clusters, the cross-encoder's scores
cannot separate two occurrences of one kind (docs/evaluations/
2026-09-30-discovery-merges.md), so a model reads the whole group before a
story is founded (docs/decisions/0022). What is pinned here is what makes that
safe to run unattended: the model can only refuse, never add; an answer that
breaks the rules is not used; a failed call writes nothing and leaves the work
for the next run; a verdict is asked for once; and a separation outlives the
run that made it, which is what keeps the stray from rejoining an hour later.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from unbubble_core.config import Settings
from unbubble_core.enums import Language
from unbubble_core.llm.client import CallResult, LlmError
from unbubble_core.llm.prompts import load_prompt
from unbubble_core.llm.schemas import (
    AttachmentVerdict,
    AttachmentVerdicts,
    DebatePartition,
    DebateQuestion,
    EventGroup,
    EventPartition,
)
from unbubble_pipeline.clustering import confirm, group
from unbubble_pipeline.clustering.grouping import Edge
from unbubble_pipeline.clustering.rerank_edges import ordered

SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
T0 = datetime(2026, 9, 27, 8, 0, tzinfo=UTC)
RESULT = CallResult(model="openai/deepseek-flash", prompt_tokens=1800, completion_tokens=48)


def _article(
    title: str,
    *,
    hours: float = 0.0,
    lang: Language = Language.DE,
    url: str = "https://www.blick.ch/schweiz/artikel-id1.html",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        title=title,
        teaser="",
        language=lang,
        published_at=T0 + timedelta(hours=hours),
        outlet=SimpleNamespace(name="Blick"),
        url=url,
    )


def _partition(*groups: list[str], unrelated: list[str] | None = None) -> EventPartition:
    return EventPartition(
        events=[EventGroup(label=f"occurrence {i}", article_ids=g) for i, g in enumerate(groups)],
        unrelated=unrelated or [],
    )


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(confirm, "record", lambda session, **kw: calls.append(kw))
    return calls


def _session(stored: Any = None, known: list[Any] | None = None) -> Mock:
    session = Mock()
    session.get.return_value = stored
    session.scalars.return_value = known or []
    return session


def test_the_key_is_the_member_set_whatever_the_order() -> None:
    a, b, c = (uuid.uuid4() for _ in range(3))
    assert confirm.member_key([a, b, c]) == confirm.member_key([c, a, b])
    assert confirm.member_key([a, b]) != confirm.member_key([a, b, c])


def test_an_answer_that_invents_repeats_or_drops_an_id_is_refused() -> None:
    handles = ["a1", "a2", "a3"]
    assert confirm.partition_problems(_partition(["a1", "a2", "a3"]), handles) == []
    problems = confirm.partition_problems(_partition(["a1", "a2", "a9"], unrelated=["a2"]), handles)
    joined = " ".join(problems)
    assert "not given: ['a9']" in joined
    assert "more than once: ['a2']" in joined
    assert "missing: ['a3']" in joined


def test_an_occurrence_of_one_article_is_refused() -> None:
    """A lone article is `unrelated`; a group of one would found nothing and
    would hide that the model removed it."""
    problems = confirm.partition_problems(_partition(["a1", "a2"], ["a3"]), ["a1", "a2", "a3"])
    assert any("fewer than two" in p for p in problems)


def test_a_separation_covers_pairs_across_occurrences_and_the_unrelated() -> None:
    a, b, c, d, e = (uuid.uuid4() for _ in range(5))
    apart = confirm.separated([([[str(a), str(b)], [str(c), str(d)]], [str(e)])])
    assert ordered(a, b) not in apart
    assert ordered(c, d) not in apart
    assert {ordered(a, c), ordered(b, d), ordered(a, e), ordered(d, e)} <= apart
    assert len(apart) == 10 - 2


def test_a_kept_separation_stops_the_bridge_from_merging_the_groups_again() -> None:
    """The Fairford case (2026-09-27): one Blick report on evacuated houses near
    RAF Fairford scored 0.93 and 0.85 against two reports of an explosives find
    in Eptingen BL, which scored under 0.11 against every other Fairford piece.
    Average linkage at 0.90 merged the two events on that one bridge. Once the
    model has put the pair apart, grouping sees no edge and no score there."""
    fairford = [uuid.uuid4() for _ in range(4)]
    eptingen = [uuid.uuid4() for _ in range(2)]
    bridge = fairford[0]
    scores = {ordered(x, y): 0.9 for i, x in enumerate(fairford) for y in fairford[i + 1 :]}
    scores[ordered(*eptingen)] = 1.0
    scores[ordered(bridge, eptingen[0])] = 0.93
    scores[ordered(bridge, eptingen[1])] = 0.85
    edges = [Edge(a=a, b=b, score=s) for (a, b), s in scores.items() if s >= 0.15]
    ids = fairford + eptingen

    merged = group(ids, edges, scores, distance_cut=0.90)
    assert [sorted(c) for c in merged.clusters] == [sorted(ids)]

    apart = confirm.separated([([[str(x) for x in fairford], [str(x) for x in eptingen]], [])])
    kept = [edge for edge in edges if ordered(edge.a, edge.b) not in apart]
    left = {pair: s for pair, s in scores.items() if pair not in apart}
    split = group(ids, kept, left, distance_cut=0.90)
    assert sorted(sorted(c) for c in split.clusters) == sorted([sorted(fairford), sorted(eptingen)])


def test_a_stored_verdict_is_reused_without_a_call(recorded: list[dict[str, Any]]) -> None:
    articles = [_article("A"), _article("B"), _article("C")]
    stored = SimpleNamespace(
        events=[{"label": "x", "article_ids": [str(articles[0].id), str(articles[1].id)]}],
        unrelated=[str(articles[2].id)],
    )
    client = Mock()
    got = confirm.check_cluster(_session(stored), client, SETTINGS, articles)
    assert got == confirm.Partition(
        groups=((articles[0].id, articles[1].id),), unrelated=(articles[2].id,)
    )
    client.structured.assert_not_called()
    assert recorded == []


def test_the_model_splits_and_every_part_is_stored_and_logged(
    recorded: list[dict[str, Any]],
) -> None:
    articles = [
        _article("Sprengstoff in Eptingen", hours=0),
        _article("Sprengstoff bei Hausräumung in Eptingen", hours=0.1),
        _article("Festnahmen nahe RAF Fairford", hours=1),
        _article("Grossalarm bei US-Stützpunkt", hours=2),
    ]
    client = Mock()
    client.structured.return_value = (_partition(["a1", "a2"], ["a3", "a4"]), RESULT)
    session = _session()

    got = confirm.check_cluster(session, client, SETTINGS, articles)

    assert got is not None
    assert got.groups == ((articles[0].id, articles[1].id), (articles[2].id, articles[3].id))
    assert client.structured.call_args.kwargs["temperature"] == 0.0
    insert = session.execute.call_args.args[0]
    # The whole cluster and each occurrence on its own: when the pool re-forms
    # one occurrence without the other, that set is answered already.
    assert len(insert.compile().params) >= 3 * 6
    assert [r["purpose"] for r in recorded] == ["confirm_event"]
    assert recorded[0]["result"] is RESULT


def test_one_retry_repairs_an_answer_that_dropped_an_id(recorded: list[dict[str, Any]]) -> None:
    articles = [_article("A"), _article("B"), _article("C")]
    client = Mock()
    client.structured.side_effect = [
        (_partition(["a1", "a2"]), RESULT),
        (_partition(["a1", "a2", "a3"]), RESULT),
    ]
    got = confirm.check_cluster(_session(), client, SETTINGS, articles)
    assert got is not None and len(got.groups[0]) == 3
    history = client.structured.call_args_list[1].kwargs["history"]
    assert "ids missing: ['a3']" in history[-1]["content"]
    assert len(recorded) == 2


def test_two_answers_against_the_rules_mint_nothing(recorded: list[dict[str, Any]]) -> None:
    articles = [_article("A"), _article("B"), _article("C")]
    client = Mock()
    client.structured.return_value = (_partition(["a1", "a7"]), RESULT)
    session = _session()
    assert confirm.check_cluster(session, client, SETTINGS, articles) is None
    session.execute.assert_not_called()
    assert "broke the rules twice" in recorded[-1]["error"]


@pytest.mark.parametrize("error", [LlmError("bad json"), ConnectionError("provider down")])
def test_a_failed_call_writes_no_verdict(recorded: list[dict[str, Any]], error: Exception) -> None:
    """The cluster waits for the next run instead of being minted unchecked."""
    client = Mock()
    client.structured.side_effect = error
    session = _session()
    assert confirm.check_cluster(session, client, SETTINGS, [_article("A"), _article("B")]) is None
    session.execute.assert_not_called()
    assert recorded[0]["error"]


def _verdicts(*pairs: tuple[str, str]) -> AttachmentVerdicts:
    return AttachmentVerdicts(
        verdicts=[AttachmentVerdict(article_id=h, relation=r, reason="r") for h, r in pairs]  # type: ignore[arg-type]
    )


def test_only_candidates_without_a_verdict_are_asked(recorded: list[dict[str, Any]]) -> None:
    story = uuid.uuid4()
    anchors = [_article("Festnahmen nahe RAF Fairford")]
    seen, new = _article("Iran dementiert", hours=30), _article("Sprengstoff in Eptingen", hours=1)
    known = [SimpleNamespace(article_id=seen.id, relation="same_event")]
    client = Mock()
    client.structured.return_value = (_verdicts(("c1", "different_event")), RESULT)

    got = confirm.check_attachments(
        _session(known=known),
        client,
        SETTINGS,
        story_id=story,
        anchors=anchors,
        candidates=[seen, new],
    )

    assert got == {seen.id: "same_event", new.id: "different_event"}
    user = client.structured.call_args.kwargs["user"]
    assert "Eptingen" in user and "Iran" not in user
    assert 'hours_after_first_founding="+1"' in user


def test_a_candidate_is_timed_from_both_ends_of_the_founding_coverage(
    recorded: list[dict[str, Any]],
) -> None:
    """A three-day debate is founded at its start; its decisions arrive at its end."""
    anchors = [
        _article("Ständerat beginnt EU-Debatte"),
        _article("Ständerat debattiert weiter", hours=30),
    ]
    decisions = _article(
        "Ständerat: Die wichtigsten Entscheide",
        hours=50,
        url="https://www.tagesanzeiger.ch/schweiz/staenderat-entscheide-123",
    )
    client = Mock()
    client.structured.return_value = (_verdicts(("c1", "same_event")), RESULT)

    confirm.check_attachments(
        _session(), client, SETTINGS, story_id=uuid.uuid4(), anchors=anchors, candidates=[decisions]
    )

    user = client.structured.call_args.kwargs["user"]
    assert 'hours_after_first_founding="+50"' in user
    assert 'hours_after_latest_founding="+20"' in user
    assert 'section="/schweiz/"' in user


def test_the_section_is_the_address_without_the_slug() -> None:
    nzz = "https://www.nzz.ch/meinung/kommentar/ein-text-ld.123"
    assert confirm._section(nzz) == "/meinung/kommentar/"
    assert confirm._section("https://www.letemps.ch/articles/un-titre") == "/articles/"
    assert confirm._section("https://www.srf.ch/") is None


@pytest.mark.parametrize(
    ("url", "section"),
    [
        # Live addresses whose headline slug sits in a directory of its own.
        (
            "https://www.blick.ch/fr/suisse/guy-parmelin-quelles-sont-les-raisons-de-sa-demission/qtmgddd",
            "/fr/suisse/",
        ),
        (
            "https://www.blick.ch/schweiz/graubuenden/zizers-gr-schuelerin-auf-fussgaengerstreifen-angefahren/5y2sgt6",
            "/schweiz/graubuenden/",
        ),
        ("https://www.woz.ch/2640/svp-in-der-krise/blocher-glaubt/!JQGGY3KQ63WC", None),
        ("https://www.republik.ch/2026/10/02/zaehne", None),
        ("https://www.tagesanzeiger.ch/svp-nachfolge-diese-kandidaten-258878699627", None),
        (
            "https://www.watson.ch/fr/suisse/conseil-federal/786501860-demission-de-parmelin",
            "/fr/suisse/conseil-federal/",
        ),
    ],
)
def test_a_section_never_carries_the_headline(url: str, section: str | None) -> None:
    """A headline slug passed as `section` reads to the model as the publisher's label."""
    assert confirm._section(url) == section


def test_hours_are_whole_and_never_negative_zero() -> None:
    from datetime import timedelta

    assert confirm._hours(timedelta(minutes=-18)) == "+0"
    assert confirm._hours(timedelta(hours=-5, minutes=-40)) == "-6"
    assert confirm._hours(timedelta(hours=26)) == "+26"


def test_only_the_same_occurrence_attaches_and_a_failure_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    a, b, c = (_article(t) for t in ("A", "B", "C"))
    replies = {s1: {a.id: "same_event", b.id: "new_event"}, s2: None}

    def fake(session: Any, client: Any, settings: Any, *, story_id: uuid.UUID, **_: Any) -> Any:
        return replies[story_id]

    monkeypatch.setattr(confirm, "check_attachments", fake)
    out = confirm.filter_attachments(
        Mock(),
        Mock(),
        SETTINGS,
        {a.id: s1, b.id: s1, c.id: s2},
        anchors_of={s1: [], s2: []},
        articles={x.id: x for x in (a, b, c)},
    )
    assert out.kept == {a.id: s1}
    assert out.held == {c.id}
    assert out.calls == 2 and out.calls_failed == 1
    assert dict(out.relations) == {"same_event": 1, "new_event": 1}


def test_a_verdict_list_must_name_every_candidate_once() -> None:
    problems = confirm.verdict_problems(
        _verdicts(("c1", "same_event"), ("c1", "commentary"), ("c4", "same_event")),
        ["c1", "c2"],
    )
    joined = " ".join(problems)
    assert "not given: ['c4']" in joined
    assert "more than once: ['c1']" in joined
    assert "missing: ['c2']" in joined


@pytest.mark.parametrize(
    "name", [confirm.EVENT_PROMPT, confirm.ATTACH_PROMPT, confirm.DEBATE_PROMPT]
)
def test_the_prompts_carry_no_specimen_answer(name: str) -> None:
    """A specimen answer in a prompt gets copied. The prompts state their
    contrasts as rules and describe the output shape in words."""
    template, _ = load_prompt(name)
    assert '"article_ids": ["' not in template
    assert '"relation": "' not in template
    assert '"question": "' not in template


def test_the_founding_check_asks_check_b_of_the_reports_and_keys_on_them(
    recorded: list[dict[str, Any]],
) -> None:
    """Before a story exists there is no story id to store the verdict under,
    so it is keyed on the founding reports: the cluster re-forming next hour
    with the same reports finds the answer (decision 0023)."""
    reports = [_article("Bundesrat beschliesst Fixpreis"), _article("Le Conseil fédéral", hours=1)]
    analysis, essay = _article("Was der Fixpreis bedeutet", hours=3), _article("Warum", hours=4)
    known = [SimpleNamespace(article_id=essay.id, relation="commentary")]
    client = Mock()
    client.structured.return_value = (_verdicts(("c1", "different_event")), RESULT)
    session = _session(known=known)

    got = confirm.check_founding(
        session, client, SETTINGS, reports=reports, perspectives=[analysis, essay]
    )

    assert got == {essay.id: "commentary", analysis.id: "different_event"}
    user = client.structured.call_args.kwargs["user"]
    assert "Fixpreis bedeutet" in user and "Warum" not in user, "only the unasked one"
    assert [r["purpose"] for r in recorded] == [confirm.FOUNDING_PURPOSE]
    insert = session.execute.call_args.args[0]
    assert insert.compile().params["founders_key_m0"] == confirm.member_key(r.id for r in reports)


def test_a_founding_check_without_reports_asks_nothing() -> None:
    """Check A can leave a part of perspectives alone; there is nothing to anchor on.

    On production (2026-10-02) such a part reached this function and failed
    story_gate with an IndexError on the empty anchors.
    """
    client = Mock()
    got = confirm.check_founding(
        Mock(), client, SETTINGS, reports=[], perspectives=[_article("Kommentar")]
    )
    assert got == {}
    client.structured.assert_not_called()


def test_a_founding_check_without_perspectives_costs_nothing() -> None:
    client = Mock()
    assert (
        confirm.check_founding(Mock(), client, SETTINGS, reports=[_article("A")], perspectives=[])
        == {}
    )
    client.structured.assert_not_called()


@pytest.mark.parametrize("error", [LlmError("bad json"), ConnectionError("provider down")])
def test_a_failed_founding_check_writes_nothing(
    recorded: list[dict[str, Any]], error: Exception
) -> None:
    client = Mock()
    client.structured.side_effect = error
    session = _session()
    got = confirm.check_founding(
        session, client, SETTINGS, reports=[_article("A")], perspectives=[_article("B")]
    )
    assert got is None
    session.execute.assert_not_called()
    assert recorded[0]["error"] and recorded[0]["purpose"] == confirm.FOUNDING_PURPOSE


def _questions(*groups: list[str], unrelated: list[str] | None = None) -> DebatePartition:
    return DebatePartition(
        questions=[DebateQuestion(question=f"q{i}?", article_ids=g) for i, g in enumerate(groups)],
        unrelated=unrelated or [],
    )


def test_a_debate_group_is_split_by_the_question_it_argues(recorded: list[dict[str, Any]]) -> None:
    """Three essays on one party argue three things; only a shared question
    makes a debate (decision 0023)."""
    pieces = [
        _article(t, hours=i)
        for i, t in enumerate(("AfD verbieten?", "Brandmauer", "Brandmauer halten", "Merz"))
    ]
    client = Mock()
    client.structured.return_value = (_questions(["p2", "p3"], unrelated=["p1", "p4"]), RESULT)
    session = _session()

    got = confirm.check_debate(session, client, SETTINGS, pieces)

    assert got is not None
    assert got.groups == ((pieces[1].id, pieces[2].id),)
    assert got.unrelated == (pieces[0].id, pieces[3].id)
    assert client.structured.call_args.kwargs["temperature"] == 0.0
    assert [r["purpose"] for r in recorded] == [confirm.DEBATE_PROMPT]
    session.execute.assert_called_once()


def test_a_stored_debate_verdict_is_reused(recorded: list[dict[str, Any]]) -> None:
    pieces = [_article("A"), _article("B")]
    stored = SimpleNamespace(
        questions=[{"question": "q?", "article_ids": [str(p.id) for p in pieces]}], unrelated=[]
    )
    client = Mock()
    got = confirm.check_debate(_session(stored), client, SETTINGS, pieces)
    assert got is not None and got.groups == ((pieces[0].id, pieces[1].id),)
    client.structured.assert_not_called()


def test_a_debate_answer_against_the_rules_is_refused() -> None:
    problems = confirm.question_problems(_questions(["p1"], unrelated=["p1", "p9"]), ["p1", "p2"])
    joined = " ".join(problems)
    assert "not given: ['p9']" in joined
    assert "more than once: ['p1']" in joined
    assert "missing: ['p2']" in joined
    assert "fewer than two" in joined


def test_a_match_report_never_reaches_a_story_founded_on_news(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The protest in the stands founds a news story; the match reports would
    otherwise attach to it and carry sport past the gate (2026-10-15 replay)."""
    story = uuid.uuid4()
    founders = [_article(t, url=f"https://www.rts.ch/info/regions/{t}") for t in ("P1", "P2", "P3")]
    match = _article("M", url="https://www.blick.ch/sport/fussball/nati-schlaegt-israel")
    protest = _article("P4", url="https://www.srf.ch/news/schweiz/protest-in-sion")
    asked: list[list[uuid.UUID]] = []

    def fake(session: Any, client: Any, settings: Any, *, candidates: Any, **_: Any) -> Any:
        asked.append([c.id for c in candidates])
        return {c.id: "same_event" for c in candidates}

    monkeypatch.setattr(confirm, "check_attachments", fake)
    out = confirm.filter_attachments(
        Mock(),
        Mock(),
        SETTINGS,
        {match.id: story, protest.id: story},
        anchors_of={story: founders},  # type: ignore[dict-item]
        articles={x.id: x for x in (match, protest)},  # type: ignore[misc]
    )
    assert asked == [[protest.id]], "the match report is not even asked about"
    assert out.kept == {protest.id: story}
    assert out.relations["sport_kept_out"] == 1


def test_a_sport_fragment_joins_only_a_story_founded_as_sport() -> None:
    from unbubble_pipeline.clustering.gate import sport_may_join

    news = ["https://www.rts.ch/info/regions/a", "https://lecourrier.ch/2026/10/13/b"]
    sport = ["https://www.blick.ch/sport/fussball/c", "https://www.srf.ch/sport/fussball/d"]
    assert not sport_may_join(sport, news, SETTINGS)
    assert sport_may_join(sport, sport, SETTINGS), "a story founded as sport predates the rule"
    assert sport_may_join(news, news, SETTINGS)
