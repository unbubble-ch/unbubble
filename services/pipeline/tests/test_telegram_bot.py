"""The bot's buttons publish to a live site, so the guards get tests."""

import pytest
from pydantic import SecretStr, ValidationError

from unbubble_core.config import Settings
from unbubble_core.enums import Language, SynthesisStatus
from unbubble_core.models import Story, Synthesis
from unbubble_pipeline.review import newest_drafts
from unbubble_pipeline.telegram_bot import (
    CALLBACK_LIMIT,
    Bot,
    Card,
    _keyboard,
    is_quiet,
    nudge_due,
)


class TestAuthorisation:
    """A bot token is effectively a public endpoint: anyone who learns the bot's
    username can message it. The allowlist is the entire authorisation model."""

    def test_settings_refuse_a_token_without_an_allowlist(self, settings) -> None:  # type: ignore[no-untyped-def]
        """The first of two refusals, and the one that fires in practice."""
        with pytest.raises(ValidationError, match=r"allowed_chat_ids|ALLOWED_CHAT_IDS"):
            settings(telegram_bot_token="123:abc", telegram_allowed_chat_ids="")

    def test_the_bot_refuses_too_even_if_settings_did_not(self, settings) -> None:  # type: ignore[no-untyped-def]
        """The second refusal, reached by building a Settings that skips its own
        validator.

        Unusual, and deliberate. Two things guard this: `Settings` rejects a
        token with an empty allowlist, and the bot checks again on the way up.
        The second is unreachable through the normal path, so without a test
        that steps past the first it is uncovered code that nobody would notice
        rotting -- and it is the last thing between a bot token, which is
        effectively a public endpoint, and buttons that publish to a live site.

        `model_construct` is what makes the state reachable: it builds the
        object without running validation, which is exactly the situation this
        guard exists for -- a Settings that arrived some other way.
        """
        unvalidated = Settings.model_construct(
            telegram_bot_token=SecretStr("123:abc"), telegram_allowed_chat_ids=""
        )
        assert unvalidated.telegram_chat_allowlist == frozenset()

        with pytest.raises(SystemExit) as exit_info:
            Bot(unvalidated)
        assert exit_info.value.code != 0, "an open bot must not exit cleanly"
        assert "ALLOWED_CHAT_IDS" in str(exit_info.value)

    def test_no_token_disables_the_bot_cleanly(self, settings) -> None:  # type: ignore[no-untyped-def]
        """Unconfigured is not broken. Exiting non-zero here would make the
        container restart forever for anyone who simply does not want the bot."""
        unconfigured = settings(telegram_bot_token=None, telegram_allowed_chat_ids="42")
        with pytest.raises(SystemExit) as exit_info:
            Bot(unconfigured)
        assert exit_info.value.code == 0

    def test_a_missing_allowlist_is_an_error_not_a_clean_exit(self, settings) -> None:  # type: ignore[no-untyped-def]
        """The asymmetry is the point: off is fine, open is not."""
        # Settings themselves refuse the combination now, before the bot starts.
        with pytest.raises(ValidationError, match="allowed_chat_ids"):
            settings(telegram_bot_token="123:abc", telegram_allowed_chat_ids="")

    def test_the_allowlist_parses_a_comma_separated_list(self, settings) -> None:  # type: ignore[no-untyped-def]
        parsed = settings(telegram_allowed_chat_ids=" 42, 77 ,")
        assert parsed.telegram_chat_allowlist == frozenset({42, 77})

    def test_an_unset_allowlist_admits_nobody(self, settings) -> None:  # type: ignore[no-untyped-def]
        """Failing closed matters more here than anywhere else in the codebase."""
        assert settings().telegram_chat_allowlist == frozenset()


class TestKeyboard:
    def _card(self, languages: tuple[str, ...], shown: str) -> Card:
        return Card(
            # A real uuid: the buttons carry the story id precisely because a
            # slug can exceed Telegram's 64-byte callback_data limit.
            story_id="0b2f5a34-9c1e-4f7a-8d3b-2e6c1a9f4b58",
            slug="ruecktritt-nach-zehn-jahren-srg-verwaltungsratspraesident-jean-michel-2",
            text="body",
            languages=languages,
            shown=shown,
            # Six hex characters, which is what the real fingerprint is. The
            # callback-limit test below only means something if this is the real
            # width.
            fingerprint="d34422",
        )

    def test_every_button_fits_telegrams_callback_limit(self) -> None:
        """The slug alone is 70 characters, which is why ids are used."""
        keyboard = _keyboard(self._card(("de", "fr", "it"), "de"))
        for row in keyboard["inline_keyboard"]:
            for button in row:
                assert len(button["callback_data"].encode()) <= CALLBACK_LIMIT

    def test_the_other_languages_are_one_tap_away(self) -> None:
        """Approving publishes all three, so making two of them hard to read
        would be dishonest."""
        keyboard = _keyboard(self._card(("de", "fr", "it"), "de"))
        labels = [b["text"] for row in keyboard["inline_keyboard"] for b in row]
        assert "FR lesen" in labels
        assert "IT lesen" in labels
        assert "DE lesen" not in labels, "no button to re-read what is on screen"

    def test_a_single_language_story_gets_no_language_row(self) -> None:
        keyboard = _keyboard(self._card(("de",), "de"))
        labels = [b["text"] for row in keyboard["inline_keyboard"] for b in row]
        assert labels == ["Freigeben", "Ablehnen", "Spaeter"]

    def test_approve_and_reject_carry_different_actions(self) -> None:
        keyboard = _keyboard(self._card(("de",), "de"))
        actions = {
            b["text"]: b["callback_data"].split(":")[0]
            for row in keyboard["inline_keyboard"]
            for b in row
        }
        assert actions == {"Freigeben": "a", "Ablehnen": "r", "Spaeter": "s"}


class TestOneClickFlow:
    """The judgement is binary, so the queue is one tap per story.

    An earlier version asked for a 1-to-5 score after Freigeben. It was the same
    question twice -- a reviewer who does not think a synthesis is good enough
    does not approve it -- and it doubled the taps on a queue whose bottleneck is
    human attention (docs/project-status.md 9).
    """

    STORY = "0b2f5a34-9c1e-4f7a-8d3b-2e6c1a9f4b58"

    def test_the_story_id_always_comes_first(self) -> None:
        """The invariant is the *order*, not the field count.

        This test used to assert one field only. Approve and reject now carry a
        second -- the fingerprint of the drafts the card showed, so a stale card
        cannot act on text that has since been rewritten -- and that is fine
        precisely because it comes after the uuid.

        The original bug was a payload shaped `f:<score>:<uuid>`, where the id
        was resolved before the shape was known, so "5:<uuid>" reached a UUID
        constructor. Anything appended after the id cannot reproduce it; anything
        prepended can. So this asserts the ordering rule that makes the parse
        safe rather than a field count that was only ever a proxy for it.
        """
        card = Card(
            story_id=self.STORY,
            slug="a-story",
            text="body",
            languages=("de",),
            shown="de",
            fingerprint="d34422",
        )
        data = [b["callback_data"] for row in _keyboard(card)["inline_keyboard"] for b in row]
        assert data == [
            f"a:{self.STORY}:d34422",
            f"r:{self.STORY}:d34422",
            f"s:{self.STORY}",
        ]
        for payload in data:
            action, _, rest = payload.partition(":")
            assert action in {"a", "r", "s"}
            story_id, _, extra = rest.partition(":")
            assert story_id == self.STORY, "the id is always the first field after the action"
            assert extra in {"", "d34422"}

    def test_a_stale_card_is_refused_rather_than_obeyed(self) -> None:
        """The situation that produced this: a story was queued with an empty
        Perspektiven section, the bug was fixed, the story was re-synthesised,
        and the old card was still in the chat. Its "Ablehnen" button would have
        rejected the *repaired* text -- and with two attempts already recorded
        against that prompt, a third would have locked the story out of
        re-synthesis permanently.
        """
        import inspect

        from unbubble_pipeline import telegram_bot

        source = inspect.getsource(telegram_bot.Bot.handle_callback)
        assert "draft_fingerprint(newest_drafts(story))" in source
        # Compared before either action runs, not after.
        assert source.index("if current != stamped") < source.index('if action == "a"')

    def test_approving_records_no_invented_score(self) -> None:
        """`faithfulness` is optional and a one-click decision leaves it unset.
        The old default of 4 is why all 137 early reviews read exactly 4.00."""
        import inspect

        from unbubble_pipeline import review, telegram_bot

        assert "approve_story(slug, self.settings.telegram_reviewer)" in inspect.getsource(
            telegram_bot.Bot.handle_callback
        )
        signature = inspect.signature(review.approve_story)
        assert signature.parameters["faithfulness"].default is None


def test_a_rejection_is_one_judgement_per_language() -> None:
    """A single decision about one story wrote six faithfulness-1 rows, because
    every stale draft got a review. The rolling average docs/ARCHITECTURE.md 7.4 relies on
    was then weighted by how many superseded drafts a story had.

    Asserted on the shape rather than the database: `reject_story` records only
    the drafts `newest_drafts` returns, which is exactly what `show` displayed
    and what `approve_story` would have published.
    """
    import inspect

    from unbubble_pipeline import review

    source = inspect.getsource(review.reject_story)
    assert "newest_drafts(story)" in source
    assert "judged.get(synthesis.language.value) is synthesis" in source


def _synthesis(language: str, version: int, status: SynthesisStatus) -> Synthesis:
    return Synthesis(language=Language(language), version=version, status=status)


def test_an_approved_story_leaves_the_queue() -> None:
    """Approving publishes the newest draft and leaves the ones it superseded at
    `draft`, because syntheses are append-only and never rewritten (docs/ARCHITECTURE.md 6).

    The queue counted any story holding a draft, so every story that had ever
    been approved came straight back with its own history attached -- 54 stories
    of work where 12 were real. And the draft it offered was then an *older*
    version than the published one, so approving published stale text beside the
    good text and filed a review of a decision nobody had made.
    """
    story = Story(
        syntheses=[
            _synthesis("de", 11, SynthesisStatus.PUBLISHED),
            _synthesis("de", 10, SynthesisStatus.DRAFT),
            _synthesis("de", 9, SynthesisStatus.DRAFT),
        ]
    )
    assert newest_drafts(story) == {}


def test_a_resynthesis_comes_back_for_review() -> None:
    """The other half of the same rule, and the reason it compares versions
    rather than skipping any story with published syntheses: a prompt-improvement
    backfill writes v12 over a published v11, and that genuinely needs reviewing.
    """
    newer = _synthesis("de", 12, SynthesisStatus.DRAFT)
    story = Story(
        syntheses=[
            _synthesis("de", 11, SynthesisStatus.PUBLISHED),
            newer,
            _synthesis("fr", 4, SynthesisStatus.DRAFT),
        ]
    )
    drafts = newest_drafts(story)
    assert drafts["de"] is newer
    # French was never published, so its draft still counts.
    assert drafts["fr"].version == 4


def test_a_draft_from_an_old_source_set_never_reaches_review() -> None:
    stale = _synthesis("de", 12, SynthesisStatus.DRAFT)
    stale.source_revision = 1
    story = Story(source_revision=2, syntheses=[stale])

    assert newest_drafts(story) == {}


# -- the proactive nudge ---------------------------------------------------


def test_quiet_hours_wrap_around_midnight() -> None:
    """22:00-08:00 is the useful window and the one a naive comparison gets
    wrong: `22 <= h < 8` is never true, so the guard would silently never fire
    and the bot would happily ping at 03:00.
    """
    for hour in (22, 23, 0, 3, 7):
        assert is_quiet(hour, 22, 8), hour
    for hour in (8, 9, 14, 21):
        assert not is_quiet(hour, 22, 8), hour


def test_a_window_that_does_not_wrap_is_the_ordinary_comparison() -> None:
    assert is_quiet(3, 1, 5)
    assert not is_quiet(6, 1, 5)


def test_equal_bounds_mean_no_quiet_hours() -> None:
    """Not a 24-hour blackout. Someone setting both to the same value means
    "never mind the quiet hours", and reading it as "always quiet" would
    disable the feature they had just switched on.
    """
    assert not is_quiet(3, 0, 0)
    assert not is_quiet(15, 9, 9)


def test_zero_interval_disables_the_nudge() -> None:
    """The escape hatch back to reply-only behaviour, so it gets a test rather
    than a comment.
    """
    assert not nudge_due(idle_seconds=10_000_000, interval_hours=0, quiet=False)


def test_quiet_hours_defer_a_nudge_rather_than_cancelling_it() -> None:
    """A nudge that falls due at 02:00 must arrive at 08:00, not be lost. The
    caller only advances its clock when it actually sends, so the same overdue
    idle time still qualifies once the window ends -- asserted here as the pair
    of answers that behaviour depends on.
    """
    overdue = {"idle_seconds": 9 * 3600, "interval_hours": 4.0}
    assert not nudge_due(**overdue, quiet=True)
    assert nudge_due(**overdue, quiet=False)


def test_an_active_reviewer_is_not_interrupted() -> None:
    assert not nudge_due(idle_seconds=60, interval_hours=4.0, quiet=False)
