"""Headline translation, and the slots that have to be thrown away.

A French headline sitting in the German slot is worse than an absent one: the
page presents it as the German headline, so a reader who cannot read French is
told they are reading their own language and is back in the bubble -- only now
misinformed about whose words they are looking at.
"""

import uuid

from unbubble_core.enums import Cadence, Language, PaywallModel
from unbubble_core.llm.schemas import ArticleExtraction, Trilingual
from unbubble_core.models import Article, Newsroom, Outlet, Owner
from unbubble_pipeline.synthesis.stage1 import _apply

FRENCH_ORIGINAL = "En direct, guerre en Ukraine – l'ex-ministre appelle à des élections"


def make_article(language: Language, title: str) -> Article:
    owner = Owner(id=uuid.uuid4(), name="Fondation", slug="fondation")
    desk = Newsroom(id=uuid.uuid4(), name="Le Temps", slug="le-temps", owner=owner)
    outlet = Outlet(
        id=uuid.uuid4(),
        newsroom_id=desk.id,
        newsroom=desk,
        name="Le Temps",
        slug="le-temps",
        url="https://letemps.example",
        language=language,
        paywall_model=PaywallModel.FREE,
        cadence=Cadence.DAILY,
    )
    return Article(
        id=uuid.uuid4(),
        outlet=outlet,
        title=title,
        url="https://letemps.example/a",
        language=language,
    )


def extraction(headlines: Trilingual, **overrides: object) -> ArticleExtraction:
    payload: dict[str, object] = {
        "key_claims": ["Un ex-ministre demande des élections."],
        "frame": "démocratie",
        "tone": "neutre",
        "notable_quote": None,
        "is_opinion": False,
        "topic_tags": [],
        "gists": Trilingual(
            de="Ein Ex-Minister fordert Wahlen.",
            fr="Un ex-ministre demande des élections.",
            it="Un ex ministro chiede elezioni.",
        ),
        "headlines": headlines,
        "diction": "mène avec des chiffres",
        "omissions": [],
    }
    payload.update(overrides)
    return ArticleExtraction(**payload)  # type: ignore[arg-type]


def test_an_untranslated_slot_is_dropped_not_stored() -> None:
    """The live-ticker case seen in production: the model returned the French
    original for all three languages."""
    article = make_article(Language.FR, FRENCH_ORIGINAL)
    _apply(
        article,
        extraction(Trilingual(de=FRENCH_ORIGINAL, fr=FRENCH_ORIGINAL, it=FRENCH_ORIGINAL)),
        "v2",
        had_fulltext=True,
    )
    assert article.title_translations is not None
    assert "de" not in article.title_translations
    assert "it" not in article.title_translations
    # The article's own language keeps its slot: it is not a translation.
    assert article.title_translations["fr"] == FRENCH_ORIGINAL


def test_a_slot_written_in_the_wrong_language_is_dropped() -> None:
    """Not merely a copy: a German sentence in the Italian slot is caught by
    detecting the language rather than comparing strings."""
    article = make_article(Language.FR, FRENCH_ORIGINAL)
    _apply(
        article,
        extraction(
            Trilingual(
                de="Der entlassene Minister fordert Wahlen in der Ukraine.",
                fr=FRENCH_ORIGINAL,
                it="Der entlassene Minister fordert Wahlen in der Ukraine.",
            )
        ),
        "v2",
        had_fulltext=True,
    )
    assert article.title_translations is not None
    assert "de" in article.title_translations
    assert "it" not in article.title_translations


def test_genuine_translations_are_kept() -> None:
    article = make_article(Language.FR, FRENCH_ORIGINAL)
    _apply(
        article,
        extraction(
            Trilingual(
                de="Der entlassene Minister fordert Wahlen in der Ukraine.",
                fr=FRENCH_ORIGINAL,
                it="L'ex ministro chiede elezioni in Ucraina mentre la legge lo vieta.",
            )
        ),
        "v2",
        had_fulltext=True,
    )
    assert set(article.title_translations or {}) == {"de", "fr", "it"}


def test_omissions_from_a_teaser_are_discarded() -> None:
    """An omission found in a paywalled teaser is a fact about our access, not
    about the newsroom."""
    article = make_article(Language.FR, FRENCH_ORIGINAL)
    _apply(
        article,
        extraction(
            Trilingual(
                de="Der Minister fordert Wahlen.",
                fr=FRENCH_ORIGINAL,
                it="Il ministro chiede elezioni.",
            ),
            omissions=["Aucune voix de l'opposition n'est citée"],
        ),
        "v2",
        had_fulltext=False,
    )
    assert (article.extraction or {})["omissions"] == []
