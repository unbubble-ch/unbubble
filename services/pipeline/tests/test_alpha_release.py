"""The private-alpha policy must not silently become a human-review gate."""

import uuid
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from unbubble_core.config import Settings
from unbubble_core.enums import StoryStatus, SynthesisStatus
from unbubble_pipeline.synthesis import triage


@pytest.mark.parametrize("failure", [False, True])
def test_alpha_publishes_despite_advisory_objection_or_outage(monkeypatch, failure):
    session = Mock()
    story = SimpleNamespace(
        id=uuid.uuid4(),
        slug="test",
        status=StoryStatus.CANDIDATE,
        source_revision=1,
        story_articles=[object(), object()],
    )
    draft = SimpleNamespace(
        id=uuid.uuid4(), status=SynthesisStatus.DRAFT, source_revision=1, output_md=""
    )
    client = Mock()
    # A block has to point at the words it objects to, or it is a note; the
    # draft text is what the grounding check reads.
    draft.output_md = "Die Interpretation der Zahlen ist strittig und wird nicht belegt."
    verdict = triage.ReviewVerdict(
        summary="Concern",
        de=triage.LanguageVerdict(
            issues=[
                triage.Issue(
                    severity="block",
                    text="Interpretation disputed",
                    sentence="Interpretation der Zahlen ist strittig",
                )
            ]
        ),
    )
    if failure:
        client.structured.side_effect = RuntimeError("Unavailable")
    else:
        client.structured.return_value = (verdict, Mock())
    monkeypatch.setattr(triage, "build_input", lambda *_: ("test", "version"))
    monkeypatch.setattr(triage, "record", Mock())
    outcome = triage.triage_story(
        session, story, {"de": draft}, client, Settings(release_policy="private_alpha")
    )
    assert outcome.published
    assert draft.status == SynthesisStatus.PUBLISHED
    assert story.status == StoryStatus.PUBLISHED
    reviews = [call.args[0] for call in session.add.call_args_list]
    assert any(r.reviewer == "policy:private_alpha" for r in reviews)
    assert any(r.reviewer.startswith("llm:") and r.verdict == "raise" for r in reviews)


@pytest.mark.parametrize("status", [StoryStatus.HELD, StoryStatus.RETRACTED])
def test_alpha_never_revives_operator_hold(status):
    story = SimpleNamespace(status=status)
    client = Mock()
    assert (
        triage.triage_story(
            Mock(),
            story,
            {"de": Mock(status=SynthesisStatus.DRAFT)},
            client,
            Settings(release_policy="private_alpha"),
        )
        is None
    )
    client.structured.assert_not_called()


def test_budget_cap_skips_advisory_not_publication():
    story = SimpleNamespace(
        slug="test",
        status=StoryStatus.CANDIDATE,
        source_revision=1,
        story_articles=[object(), object()],
    )
    draft = SimpleNamespace(
        id=uuid.uuid4(), status=SynthesisStatus.DRAFT, source_revision=1, output_md=""
    )
    client = Mock()
    result = triage.triage_story(
        Mock(),
        story,
        {"de": draft},
        client,
        Settings(release_policy="private_alpha"),
        advisory_enabled=False,
    )
    assert result.published
    client.structured.assert_not_called()


def test_reviewed_mode_does_not_publish_on_advisory_outage(monkeypatch):
    story = SimpleNamespace(
        id=uuid.uuid4(),
        slug="test",
        status=StoryStatus.CANDIDATE,
        source_revision=1,
        story_articles=[object(), object()],
    )
    draft = SimpleNamespace(
        id=uuid.uuid4(), status=SynthesisStatus.DRAFT, source_revision=1, output_md=""
    )
    client = Mock()
    client.structured.side_effect = RuntimeError("Unavailable")
    monkeypatch.setattr(triage, "build_input", lambda *_: ("test", "version"))
    monkeypatch.setattr(triage, "record", Mock())
    assert (
        triage.triage_story(
            Mock(),
            story,
            {"de": draft},
            client,
            Settings(release_policy="reviewed", review_auto_publish=True),
        )
        is None
    )
    assert draft.status == SynthesisStatus.DRAFT


def test_triage_refuses_drafts_from_an_older_source_set():
    story = SimpleNamespace(
        id=uuid.uuid4(), slug="test", status=StoryStatus.CANDIDATE, source_revision=2
    )
    draft = SimpleNamespace(
        id=uuid.uuid4(), status=SynthesisStatus.DRAFT, source_revision=1, output_md=""
    )
    client = Mock()

    assert (
        triage.triage_story(
            Mock(),
            story,
            {"de": draft},
            client,
            Settings(release_policy="private_alpha"),
        )
        is None
    )
    assert draft.status == SynthesisStatus.DRAFT
    client.structured.assert_not_called()


def test_a_single_voice_story_waits_for_a_person_even_in_alpha(monkeypatch):
    """One article is one newsroom's judgement wearing our badge, and the
    advisory review cannot tell a perspective from a daily digest: one such
    digest was published as a unique perspective on 2026-09-07."""
    session = Mock()
    story = SimpleNamespace(
        id=uuid.uuid4(),
        slug="allein",
        status=StoryStatus.CANDIDATE,
        source_revision=1,
        story_articles=[object()],
    )
    draft = SimpleNamespace(
        id=uuid.uuid4(), status=SynthesisStatus.DRAFT, source_revision=1, output_md=""
    )
    client = Mock()
    client.structured.return_value = (
        triage.ReviewVerdict(summary="fine", de=triage.LanguageVerdict(issues=[])),
        Mock(),
    )
    monkeypatch.setattr(triage, "build_input", lambda *_: ("test", "version"))
    monkeypatch.setattr(triage, "record", Mock())

    outcome = triage.triage_story(
        session, story, {"de": draft}, client, Settings(release_policy="private_alpha")
    )

    assert outcome.verdict == "approve"
    assert not outcome.published
    assert draft.status == SynthesisStatus.DRAFT
    assert story.status == StoryStatus.CANDIDATE
