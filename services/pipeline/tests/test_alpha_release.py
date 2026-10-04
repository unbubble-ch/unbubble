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
        id=uuid.uuid4(),
        status=SynthesisStatus.DRAFT,
        source_revision=1,
        output_md="",
        language="de",
        sections={},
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
        id=uuid.uuid4(),
        status=SynthesisStatus.DRAFT,
        source_revision=1,
        output_md="",
        language="de",
        sections={},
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
        id=uuid.uuid4(),
        status=SynthesisStatus.DRAFT,
        source_revision=1,
        output_md="",
        language="de",
        sections={},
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
        id=uuid.uuid4(),
        status=SynthesisStatus.DRAFT,
        source_revision=1,
        output_md="",
        language="de",
        sections={},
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
        id=uuid.uuid4(),
        status=SynthesisStatus.DRAFT,
        source_revision=1,
        output_md="",
        language="de",
        sections={},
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


class TestRevisionKeepsTheDraftSetComplete:
    """A revision that touches two of three languages must not hand the release
    a two-language set. On the first night, that refusal rolled back the whole
    story transaction, alpha publication included, and 76 stories sat in the
    queue by morning, re-triaged and rolled back every hour."""

    def test_unrevised_languages_keep_their_standing_drafts(self, monkeypatch, settings) -> None:  # type: ignore[no-untyped-def]
        from types import SimpleNamespace

        from unbubble_pipeline.assets import synthesis as asset
        from unbubble_pipeline.synthesis.triage import Issue, TriageOutcome

        old = {code: SimpleNamespace(language=code, version=1) for code in ("de", "fr", "it")}
        new_de = SimpleNamespace(language="de", version=2)
        story = SimpleNamespace(slug="s", syntheses=[])
        # Only the German draft was revised; `newest_drafts` therefore knows only it.
        monkeypatch.setattr(asset, "newest_drafts", lambda _story: {"de": new_de})
        monkeypatch.setattr(
            asset.revision,
            "revise_story",
            lambda *_a, **_k: [SimpleNamespace(kept=True, language="de")],
        )
        seen: list[dict[str, object]] = []

        def fake_triage(_session, _story, drafts, *_a, **_k):  # type: ignore[no-untyped-def]
            seen.append(drafts)
            return TriageOutcome("s", "approve", True, "fixed")

        monkeypatch.setattr(asset.triage, "triage_story", fake_triage)
        session = SimpleNamespace(flush=lambda: None, refresh=lambda _s: None)
        first = TriageOutcome(
            "s",
            "raise",
            True,
            "one block",
            blocks={
                "de": [Issue(severity="block", text="x", sentence="Ein Satz, der falsch ist.")]
            },
        )

        rounds, outcome, drafts = asset._revise_until_approved(
            session,  # type: ignore[arg-type]
            story,  # type: ignore[arg-type]
            old,  # type: ignore[arg-type]
            first,
            client=None,  # type: ignore[arg-type]
            settings=settings(),
            advisory_enabled=True,
        )

        assert (rounds, outcome.verdict) == (1, "approve")
        assert set(drafts) == {"de", "fr", "it"}, "complete, so the release can take it"
        assert drafts["de"] is new_de and drafts["fr"] is old["fr"]
        assert seen[0] is not old and set(seen[0]) == {"de", "fr", "it"}

    def test_a_published_standing_draft_is_still_triageable(self) -> None:
        """The unrevised languages were published by the previous round under
        the alpha policy; the next round must be allowed to review the set."""
        from types import SimpleNamespace

        from unbubble_core.enums import StoryStatus, SynthesisStatus
        from unbubble_pipeline.synthesis.triage import _is_triageable

        story = SimpleNamespace(status=StoryStatus.PUBLISHED, source_revision=3)
        drafts = {
            "de": SimpleNamespace(status=SynthesisStatus.DRAFT, source_revision=3),
            "fr": SimpleNamespace(status=SynthesisStatus.PUBLISHED, source_revision=3),
            "it": SimpleNamespace(status=SynthesisStatus.PUBLISHED, source_revision=3),
        }
        assert _is_triageable(story, drafts)  # type: ignore[arg-type]
        drafts["it"] = SimpleNamespace(status=SynthesisStatus.REJECTED, source_revision=3)
        assert not _is_triageable(story, drafts)  # type: ignore[arg-type]


def test_standing_versions_complete_a_review_set() -> None:
    """A revised draft in one language beside published versions in the others
    is a complete set once the standing versions fill the gaps; an older
    source revision and a rejected version are not standing."""
    from types import SimpleNamespace

    from unbubble_core.enums import Language, SynthesisStatus
    from unbubble_pipeline.review.queue import newest_drafts, standing_versions

    def row(
        lang: Language, version: int, status: SynthesisStatus, revision: int = 2
    ) -> SimpleNamespace:
        return SimpleNamespace(
            language=lang, version=version, status=status, source_revision=revision
        )

    story = SimpleNamespace(
        source_revision=2,
        syntheses=[
            row(Language.DE, 3, SynthesisStatus.PUBLISHED),
            row(Language.DE, 4, SynthesisStatus.DRAFT),  # the revision
            row(Language.FR, 3, SynthesisStatus.PUBLISHED),
            row(Language.FR, 2, SynthesisStatus.PUBLISHED),  # older, same revision
            row(Language.IT, 3, SynthesisStatus.PUBLISHED),
            row(Language.IT, 9, SynthesisStatus.PUBLISHED, revision=1),  # older sources
            row(Language.IT, 4, SynthesisStatus.REJECTED),
        ],
    )
    drafts = newest_drafts(story)  # type: ignore[arg-type]
    assert set(drafts) == {"de"}
    complete = {**standing_versions(story), **drafts}  # type: ignore[arg-type]
    assert {code: s.version for code, s in complete.items()} == {"de": 4, "fr": 3, "it": 3}
