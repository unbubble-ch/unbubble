"""The bot's buttons publish to a live site, so the guards get tests."""

import pytest

from unbubble_core.config import Settings
from unbubble_pipeline.telegram_bot import CALLBACK_LIMIT, Bot, Card, _keyboard


def _settings(**over: object) -> Settings:
    return Settings(_env_file=None, **over)  # type: ignore[arg-type]


class TestAuthorisation:
    """A bot token is effectively a public endpoint: anyone who learns the bot's
    username can message it. The allowlist is the entire authorisation model."""

    def test_it_refuses_to_start_without_an_allowlist(self) -> None:
        with pytest.raises(SystemExit, match="ALLOWED_CHAT_IDS is empty"):
            Bot(_settings(telegram_bot_token="123:abc", telegram_allowed_chat_ids=""))

    def test_no_token_disables_the_bot_cleanly(self) -> None:
        """Unconfigured is not broken. Exiting non-zero here would make the
        container restart forever for anyone who simply does not want the bot."""
        with pytest.raises(SystemExit) as exit_info:
            Bot(_settings(telegram_bot_token=None, telegram_allowed_chat_ids="42"))
        assert exit_info.value.code == 0

    def test_a_missing_allowlist_is_an_error_not_a_clean_exit(self) -> None:
        """The asymmetry is the point: off is fine, open is not."""
        with pytest.raises(SystemExit) as exit_info:
            Bot(_settings(telegram_bot_token="123:abc", telegram_allowed_chat_ids=""))
        assert exit_info.value.code != 0

    def test_the_allowlist_parses_a_comma_separated_list(self) -> None:
        settings = _settings(telegram_allowed_chat_ids=" 42, 77 ,")
        assert settings.telegram_chat_allowlist == frozenset({42, 77})

    def test_an_unset_allowlist_admits_nobody(self) -> None:
        """Failing closed matters more here than anywhere else in the codebase."""
        assert _settings().telegram_chat_allowlist == frozenset()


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
