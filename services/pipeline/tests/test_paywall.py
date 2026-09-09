"""Paywall detection. Conservative by design: when unsure, assume a wall."""

import pytest

from unbubble_pipeline.crawl.paywall import detect

BODY = "Ein vollstaendiger Artikel. " * 60  # ~1600 chars, comfortably free


def test_free_article_is_not_paywalled() -> None:
    assert not detect("<html></html>", BODY).paywalled


def test_jsonld_declaration_wins() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@type":"NewsArticle","isAccessibleForFree":false}</script>'
    )
    verdict = detect(html, BODY)
    assert verdict.paywalled
    assert "jsonld" in verdict.reason


def test_jsonld_true_keeps_a_free_article_free() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@type":"NewsArticle","isAccessibleForFree":true}</script>'
    )
    assert not detect(html, BODY).paywalled


def test_jsonld_flag_is_found_when_nested() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@graph":[{"@type":"NewsArticle","isAccessibleForFree":"False"}]}</script>'
    )
    assert detect(html, BODY).paywalled


def test_structural_marker_is_detected() -> None:
    verdict = detect('<html><body><div class="paywall"></div></body></html>', BODY)
    assert verdict.paywalled
    assert "marker" in verdict.reason


@pytest.mark.parametrize(
    "stub",
    [
        "Dieser Artikel ist Teil des Weltwoche-Magazins und nur fuer Abonnenten zugaenglich.",
        "Cet article est réservé aux abonnés du Temps.",
        "Contenuto riservato agli abbonati.",
    ],
)
def test_gate_phrases_are_caught_in_all_three_languages(stub: str) -> None:
    """Weltwoche served 1623 chars of nav chrome ending in exactly this, which
    cleared the length threshold and got stored. It must not happen again."""
    verdict = detect("<html></html>", "Werbung ABO " * 40 + stub)
    assert verdict.paywalled
    assert verdict.reason.startswith("gate_phrase")


def test_a_long_article_with_a_subscribe_footer_stays_free() -> None:
    """A call to action in the footer of a complete article is furniture, not
    a gate -- otherwise every free article on a commercial site is a false
    positive."""
    long_article = "Vollstaendiger Text. " * 200  # > GATE_PHRASE_MAX_CHARS
    assert not detect("<html></html>", long_article + " Jetzt Abo abschliessen.").paywalled


def test_short_body_on_a_hard_paywalled_outlet_is_a_wall() -> None:
    verdict = detect("<html></html>", "Nur der Anfang.", outlet_paywall_model="hard")
    assert verdict.paywalled
    assert "short_body" in verdict.reason


def test_a_full_free_article_is_kept_even_for_a_metered_outlet() -> None:
    verdict = detect("<html></html>", BODY, outlet_paywall_model="metered")
    assert not verdict.paywalled


def test_missing_extraction_counts_as_walled() -> None:
    assert detect("<html></html>", None, outlet_paywall_model="hard").paywalled


def test_malformed_html_does_not_raise() -> None:
    assert detect("<<<not html", BODY) is not None
