"""Story slugs are public URLs and must be stable."""

from perspekt_pipeline.slugs import slugify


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
