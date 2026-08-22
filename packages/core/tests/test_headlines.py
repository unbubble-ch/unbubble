"""A headline shown in the wrong language is the bubble, not a cosmetic bug."""

from unbubble_core.enums import Language
from unbubble_core.headlines import is_usable, missing, usable

FR = 'L\'initiative pour une neutralité "perpétuelle et armée" donnée perdante'


def test_the_untranslated_original_is_not_a_translation() -> None:
    """The live failure: the model hands back the French title in the German
    slot, and the page presents it as the German headline."""
    assert not is_usable(FR, original=FR, target=Language.DE)


def test_whitespace_does_not_disguise_the_original() -> None:
    assert not is_usable(f"  {FR}\n", original=FR, target=Language.DE)


def test_a_real_translation_is_kept() -> None:
    assert is_usable(
        "Initiative für eine bewaffnete Neutralität liegt zurück",
        original=FR,
        target=Language.DE,
    )


def test_a_short_headline_with_no_function_words_is_kept() -> None:
    """`langid` cannot identify these, and silence must not mean rejection --
    most headlines are short, so failing closed would discard nearly all of
    them."""
    assert is_usable("SRG-Umfrage: 54 Prozent Nein", original=FR, target=Language.DE)


def test_the_wrong_language_is_rejected_when_detectable() -> None:
    assert not is_usable(
        "Le sondage montre une majorité contre l'initiative dans les cantons",
        original=FR,
        target=Language.DE,
    )


def test_empty_and_absent_slots_are_both_unusable() -> None:
    for candidate in (None, "", "   "):
        assert not is_usable(candidate, original=FR, target=Language.DE)


def test_the_articles_own_language_keeps_its_slot() -> None:
    """It holds the original, so it cannot fail a translation test. Suppressing
    it is the renderer's job, not the store's -- and `missing` agrees, so the
    repair pass never tries to translate French into French."""
    got = usable(
        {"fr": FR, "it": "Iniziativa data per perdente"}, original=FR, language=Language.FR
    )
    assert set(got) == {"fr", "it"}
    # ...and it is never asked for again, so nothing translates French to French.
    assert missing(got, original=FR, language=Language.FR) == [Language.DE]


def test_an_unknown_language_code_is_ignored() -> None:
    assert usable({"en": "Whatever"}, original=FR, language=Language.FR) == {}


def test_a_degenerate_slot_counts_as_missing() -> None:
    """The whole point of the repair pass: the slot is *present*, so keying on
    absent dict keys left it in place forever."""
    assert missing({"de": FR}, original=FR, language=Language.FR) == [Language.DE, Language.IT]


def test_nothing_is_missing_once_both_slots_are_real() -> None:
    stored = {
        "de": "Umfrage sieht Neutralitätsinitiative hinten",
        "it": "Iniziativa data per perdente",
    }
    assert missing(stored, original=FR, language=Language.FR) == []
