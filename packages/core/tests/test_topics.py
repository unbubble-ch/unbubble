from __future__ import annotations

from unbubble_core.topics import is_sport_url, sport_share


def test_a_sport_section_in_the_path_counts() -> None:
    assert is_sport_url("https://www.blick.ch/sport/fussball/super-league/fcz-verliert-id123.html")
    assert is_sport_url("https://www.rsi.ch/sport/calcio/x--123.html")
    assert is_sport_url("https://www.srf.ch/sport/ski-alpin/odermatt-gewinnt")


def test_the_word_outside_the_path_does_not_count() -> None:
    assert not is_sport_url("https://sport.example.ch/politik/bundesrat")  # hostname
    assert not is_sport_url(
        "https://www.nzz.ch/schweiz/sportminister-tritt-zurueck-ld.1"
    )  # word inside a slug
    assert not is_sport_url("https://www.blick.ch/politik/artikel?ref=sport")  # query string


def test_share_is_a_fraction_of_members() -> None:
    urls = [
        "https://a.ch/sport/x",
        "https://b.ch/politik/y",
        "https://c.ch/fussball/z",
        "https://d.ch/wirtschaft/w",
    ]
    assert sport_share(urls) == 0.5
    assert sport_share([]) == 0.0
