"""Stage 1 and Stage 2 helpers, tested without a model or a database."""

import uuid

import pytest

from unbubble_core.enums import Language
from unbubble_core.llm.schemas import PerspectiveParagraph, StorySynthesis
from unbubble_pipeline.synthesis.stage2 import _as_markdown, render_extracts


def snapshot(quote: str | None = "Das ist woertlich so gesagt worden.") -> dict:
    return {
        "story_slug": "test",
        "outlets": {
            "nzz": [
                {
                    "outlet_name": "Neue Zürcher Zeitung",
                    "newsroom": "NZZ Redaktion",
                    "language": "de",
                    "title": "Kosten der Vorlage",
                    "extraction": {
                        "frame": "Kosten",
                        "tone": "skeptisch",
                        "key_claims": ["Die Vorlage kostet zwei Milliarden."],
                        "notable_quote": quote,
                    },
                    "ratings": [
                        {
                            "dimension": "left_right",
                            "value": 17.0,
                            "scale": "foeg_-100_100",
                            "citation": {"study": "fög", "year": "2023"},
                        }
                    ],
                }
            ]
        },
    }


def test_quotable_material_is_labelled_for_the_model() -> None:
    rendered = render_extracts(snapshot())
    assert "Zitierfaehig (woertlich, nur dieser Satz):" in rendered
    assert "Das ist woertlich so gesagt worden." in rendered


def test_an_outlet_with_nothing_verbatim_is_told_so() -> None:
    """Otherwise the model condenses our own paraphrased claims into
    plausible-looking quotes and attributes them to the newsroom."""
    rendered = render_extracts(snapshot(quote=None))
    assert "Zitierfaehig: nichts" in rendered
    assert "darf nicht zitiert werden" in rendered


def test_the_rating_travels_with_its_citation() -> None:
    """A bare number must never reach the model either."""
    rendered = render_extracts(snapshot())
    assert "17.0" in rendered
    assert "foeg_-100_100" in rendered
    assert "fög" in rendered


def test_claims_are_offered_but_never_as_quotable() -> None:
    rendered = render_extracts(snapshot(quote=None))
    assert "Die Vorlage kostet zwei Milliarden." in rendered
    quotable_section = rendered.split("Zitierfaehig")[1]
    assert "zwei Milliarden" not in quotable_section


# -- markdown rendering -----------------------------------------------------


#: Real text per language: the guardrails now check that a synthesis is
#: actually written in the language it claims, so fixtures must be too.
HEADLINES = {
    Language.DE: "Parlament verabschiedet die Vorlage",
    Language.FR: "Le Parlement adopte le projet de loi",
    Language.IT: "Il Parlamento approva il progetto di legge",
}
FACTS = {
    Language.DE: "Das Parlament hat die Vorlage verabschiedet, und die Kosten sind umstritten.",
    Language.FR: "Le Parlement a adopté le projet et les coûts sont contestés par les partis.",
    Language.IT: "Il Parlamento ha approvato il progetto e i costi sono contestati dai partiti.",
}


def make(language: Language, quote: str | None = None) -> StorySynthesis:
    return StorySynthesis(
        language=language,
        headline=HEADLINES[language],
        shared_facts=FACTS[language],
        perspectives=[PerspectiveParagraph(outlet_slug="nzz", text=FACTS[language], quote=quote)],
        blind_spots=FACTS[language],
        claims=[],
    )


@pytest.mark.parametrize(
    ("language", "heading"),
    [
        (Language.DE, "## Worum es geht"),
        (Language.FR, "## De quoi il s'agit"),
        (Language.IT, "## Di cosa si tratta"),
    ],
)
def test_headings_are_in_the_output_language(language: Language, heading: str) -> None:
    rendered = _as_markdown(make(language))
    # The neutral headline comes first, then the fixed sections.
    assert rendered.startswith(f"# {HEADLINES[language]}")
    assert heading in rendered


def test_section_order_is_fixed() -> None:
    """The structure is a product constraint, not a stylistic preference."""
    rendered = _as_markdown(make(Language.DE))
    assert rendered.index("Worum es geht") < rendered.index("Perspektiven")
    assert rendered.index("Perspektiven") < rendered.index("Was fehlt")


def test_no_conclusion_section_is_ever_rendered() -> None:
    """unbubble renders no verdict, so there is nowhere for one to go."""
    rendered = _as_markdown(make(Language.DE)).lower()
    for forbidden in ("fazit", "schluss", "conclusion", "urteil", "bewertung"):
        assert forbidden not in rendered


def test_a_quote_is_rendered_as_a_blockquote() -> None:
    rendered = _as_markdown(make(Language.DE, quote="So steht es da."))
    assert "> So steht es da." in rendered


def test_absent_quote_produces_no_empty_blockquote() -> None:
    assert ">" not in _as_markdown(make(Language.DE))


# -- Stage 1 ----------------------------------------------------------------


def test_teaser_stands_in_when_there_is_no_full_text() -> None:
    """Paywalled outlets must stay in the comparison rather than drop out."""
    from unbubble_core.models import Article
    from unbubble_pipeline.synthesis.stage1 import body_for

    article = Article(url="https://x.ch/a", title="Titel", teaser="Ein Teaser.")
    assert body_for(article, None) == "Ein Teaser."


def test_full_text_is_capped() -> None:
    from unbubble_core.models import Article, ArticleContent
    from unbubble_pipeline.synthesis.stage1 import MAX_BODY_CHARS, body_for

    article = Article(url="https://x.ch/a", title="Titel", teaser="t")
    content = ArticleContent(article_id=uuid.uuid4(), fulltext="x" * 50_000)
    assert len(body_for(article, content)) == MAX_BODY_CHARS
