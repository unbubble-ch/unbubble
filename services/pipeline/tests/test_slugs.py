"""Story slugs are public URLs and must be stable."""

from typing import ClassVar

from unbubble_core.config import Settings
from unbubble_core.llm.client import CallResult
from unbubble_pipeline.slugs import SlugTitle, invented_words, neutral_slug, slugify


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


class _Session:
    def __init__(self, *scalar_results: object) -> None:
        self.scalar_results = list(scalar_results)
        self.added: list[object] = []

    def scalar(self, _statement: object) -> object:
        return self.scalar_results.pop(0)

    def add(self, value: object) -> None:
        self.added.append(value)


class _Client:
    called = False

    def structured(self, **_kwargs: object) -> tuple[SlugTitle, CallResult]:
        self.called = True
        return SlugTitle(title="Brand in Thusis"), CallResult(model="openai/test", cost_usd=0.01)


def test_slug_success_is_recorded_in_the_cost_ledger() -> None:
    # unpriced count, spend, then slug uniqueness lookup.
    session = _Session(0, 0.0, None)
    client = _Client()

    slug = neutral_slug(
        ["Brand in Thusis"],
        "Fallback",
        session,  # type: ignore[arg-type]
        client,  # type: ignore[arg-type]
        Settings(_env_file=None, model_extraction="test"),  # type: ignore[call-arg]
    )

    assert slug == "brand-in-thusis"
    assert client.called
    assert len(session.added) == 1
    assert session.added[0].purpose == "slug"  # type: ignore[attr-defined]
    assert session.added[0].cost_usd == 0.01  # type: ignore[attr-defined]


def test_slug_falls_back_without_calling_model_after_spend_cap() -> None:
    # unpriced count, spend at cap, then fallback slug uniqueness lookup.
    session = _Session(0, 0.25, None)
    client = _Client()

    slug = neutral_slug(
        ["Brand in Thusis"],
        "Fallback title",
        session,  # type: ignore[arg-type]
        client,  # type: ignore[arg-type]
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            model_extraction="test",
            UNBUBBLE_LLM_DAILY_SPEND_CAP_USD=0.25,
        ),
    )

    assert slug == "fallback-title"
    assert not client.called
    assert not session.added
