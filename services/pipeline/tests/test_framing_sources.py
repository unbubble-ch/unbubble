from unbubble_core.config import Settings
from unbubble_core.enums import AnalysisScope, FulltextStatus
from unbubble_core.models import Article, ArticleContent
from unbubble_pipeline.synthesis.framing import MAX_FRAMING_BODY_CHARS, framing_source
from unbubble_pipeline.synthesis.prompting import render_extracts, representative_with_framing
from unbubble_pipeline.synthesis.stage1 import needs_framing


def article(*, body=None, teaser=None, extraction=None):
    item = Article(
        title="Headline",
        teaser=teaser,
        fulltext_status=FulltextStatus.FETCHED if body else FulltextStatus.TEASER_ONLY,
        extraction=extraction,
    )
    if body is not None:
        item.content = ArticleContent(fulltext=body)
    return item


def test_public_preview_is_usable_but_explicitly_limited() -> None:
    source = framing_source(article(teaser="Public abstract and opening paragraph."))
    assert source is not None
    assert source.scope == AnalysisScope.PUBLIC_PREVIEW
    assert source.paragraphs == ["Public abstract and opening paragraph."]


def test_long_text_is_bounded_instead_of_discarded() -> None:
    source = framing_source(article(body="x" * (MAX_FRAMING_BODY_CHARS + 50)))
    assert source is not None
    assert source.scope == AnalysisScope.TRUNCATED_TEXT
    assert len(source.paragraphs[0]) == MAX_FRAMING_BODY_CHARS


def test_inline_ellipsis_is_not_mistaken_for_a_page_cut() -> None:
    source = framing_source(article(body="The speaker said […] and continued."))
    assert source is not None
    assert source.scope == AnalysisScope.FULL_TEXT


def test_standalone_page_cut_uses_only_the_text_before_it() -> None:
    source = framing_source(article(body="Visible opening.\n[…]\nRelated-link teaser."))
    assert source is not None
    assert source.scope == AnalysisScope.TRUNCATED_TEXT
    assert source.paragraphs == ["Visible opening."]


def test_existing_failed_framing_gets_one_bounded_repair() -> None:
    item = article(
        teaser="Public preview.",
        extraction={
            "framing_status": "failed",
            "framing_prompt_version": "current",
        },
    )
    settings = Settings(release_policy="private_alpha")
    # The prompt digest is environment-independent but intentionally not copied
    # into this fixture; a stale prompt is also a valid reason to repair.
    assert needs_framing(item, settings)
    item.extraction["framing_attempts"] = 1
    from unbubble_core.llm.prompts import load_prompt

    item.extraction["framing_prompt_version"] = load_prompt("framing_evidence_v2")[1]
    assert not needs_framing(item, settings)


def test_representative_prefers_available_full_text_over_first_entry() -> None:
    entries = [
        {"extraction": {"framing": None, "framing_scope": None}},
        {
            "title": "Preview",
            "extraction": {"framing": {"findings": []}, "framing_scope": "public_preview"},
        },
        {
            "title": "Full",
            "extraction": {"framing": {"findings": []}, "framing_scope": "full_text"},
        },
    ]
    assert representative_with_framing(entries)["title"] == "Full"


def test_overall_synthesis_input_names_a_limited_framing_scope() -> None:
    rendered = render_extracts(
        {
            "story_slug": "test",
            "outlets": {
                "nzz": [
                    {
                        "outlet_name": "NZZ",
                        "newsroom": "NZZ",
                        "language": "de",
                        "lean_bucket": "right",
                        "title": "Headline",
                        "ratings": [],
                        "profile": {},
                        "extraction": {
                            "frame": "Headline emphasis",
                            "tone": "measured",
                            "key_claims": ["A claim."],
                            "framing": {"findings": [], "limits": "Public preview only."},
                            "framing_scope": "public_preview",
                        },
                    }
                ]
            },
        }
    )
    assert "Framing evidence scope: public_preview" in rendered
    assert "LIMITED INPUT" in rendered
