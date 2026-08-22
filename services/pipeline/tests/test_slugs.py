"""Story slugs are public URLs and must be stable."""

from typing import ClassVar

from unbubble_pipeline.slugs import invented_words, slugify


def test_umlauts_transliterate_the_german_way() -> None:
    assert slugify("Zürichsee-Fähre gesperrt") == "zuerichsee-faehre-gesperrt"
    assert slugify("Grüezi mitenand") == "grueezi-mitenand"


def test_french_and_italian_accents_are_stripped() -> None:
    assert slugify("Valérie Dittli se représente") == "valerie-dittli-se-represente"
    assert slugify("Società più sportiva") == "societa-piu-sportiva"


def test_punctuation_and_quotes_disappear() -> None:
    assert slugify("«Keine 50°C-Sommer!»: Allianz ruft auf") == "keine-50-c-sommer-allianz-ruft-auf"


def test_length_is_bounded() -> None:
    slug = slugify("Ein " * 60)
    assert len(slug) <= 80
    assert not slug.endswith("-")


def test_empty_title_still_yields_a_slug() -> None:
    assert slugify("---") == "story"
    assert slugify("") == "story"


class TestInventedWords:
    """The one check that matters for a permanent URL.

    A model asked to name an event will supply a plausible place or number, and
    a wrong proper noun in a URL cannot be corrected later without breaking the
    link (CLAUDE.md 6).
    """

    HEADLINES: ClassVar[list[str]] = [
        "Grossbrand in Thusis GR – Restaurant brennt vollständig aus – fünf Personen vermisst",
        "Cinq personnes portées disparues à Thusis après un violent incendie",
        "Grave incendio a Thusis, cinque dispersi",
    ]

    def test_a_faithful_title_passes(self) -> None:
        assert invented_words("Grossbrand in Thusis zerstoert Restaurant", self.HEADLINES) == []

    def test_an_invented_place_is_caught(self) -> None:
        assert invented_words("Grossbrand in Chur zerstoert Restaurant", self.HEADLINES) == ["chur"]

    def test_verbs_and_glue_are_not_checked(self) -> None:
        """Only capitalised words and numbers are claims about the world. German
        capitalises every noun, which covers places, people and organisations
        while leaving the model free to write a verb it chose itself."""
        assert invented_words("Grossbrand in Thusis zerstoert Restaurant", self.HEADLINES) == []

    def test_a_german_compound_counts_as_written(self) -> None:
        """A newsroom wrote "Grossbrand"; "Brand" is the more neutral word and
        must not be rejected for it."""
        assert invented_words("Brand in Thusis", self.HEADLINES) == []

    def test_an_invented_number_is_caught(self) -> None:
        assert invented_words("Sieben Personen vermisst in Thusis", self.HEADLINES) == ["sieben"]

    def test_it_reads_across_all_languages(self) -> None:
        """The headlines are in three languages and any of them is evidence: a
        word only the Italian newsroom used is still a word a newsroom used."""
        assert invented_words("Incendio in Thusis", self.HEADLINES) == []

    def test_umlauts_match_their_transliteration(self) -> None:
        """`slugify` writes ä as ae, so the comparison has to happen after it --
        otherwise every German compound looks invented."""
        assert invented_words("Fuenf Personen vermisst", self.HEADLINES) == []
