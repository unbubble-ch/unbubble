from unbubble_pipeline.zefix_diff import _agrees


def test_legal_form_match_accepts_annotations() -> None:
    assert _agrees("Aktiengesellschaft (kotiert an der SIX Swiss Exchange)", "Aktiengesellschaft")


def test_legal_form_match_accepts_official_language_variants() -> None:
    assert _agrees("Association", "Verein")
    assert _agrees("Fondazione (Stiftung)", "Stiftung")


def test_legal_form_match_rejects_a_different_form() -> None:
    assert not _agrees("Genossenschaft", "Aktiengesellschaft")
