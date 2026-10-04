"""The sentence check on the register of reader-facing text.

The positive cases are sentences from syntheses published after the
re-synthesis of 2026-10-03, verbatim; the negative ones are the false
positives the lists were tuned against on the same corpus
(docs/evaluations/2026-10-04-voice-slips.md).
"""

from __future__ import annotations

import pytest

from unbubble_core.llm.guardrails.voice import sentences, voice_slips


def _kinds(text: str, language: str) -> list[str]:
    return [slip.kind for slip in voice_slips(text, language)]


@pytest.mark.parametrize(
    ("language", "text", "kind"),
    [
        # Judging, in our own voice.
        ("de", "Blick Romandie bleibt in seinen Teasern knapp und alarmistisch.", "judging"),
        (
            "fr",
            "Le Tages-Anzeiger choisit un registre alarmiste : son titre associe le départ du "
            "CEO à l'effondrement du titre.",
            "judging",
        ),
        ("it", "Blick Romandie commenta il tema con tono allarmistico.", "judging"),
        (
            "fr",
            "Le texte affirme par ailleurs comme un fait, sans distance, que Jair Bolsonaro a "
            "planifié la tentative de coup d'État.",
            "judging",
        ),
        # English, and "piece" translated word for word.
        ("de", "Keiner der Texte ordnet den Umbau politisch ein, committen tut keiner.", "english"),
        (
            "de",
            "Die Stücke teilen die Ausgangslage, ziehen daraus aber andere Schlüsse.",
            "english",
        ),
        ("it", "La Romandie è presente con un solo outlet.", "english"),
        # Counting pieces and newsrooms.
        ("de", "In allen vier Berichten fehlt die Stimme der Betroffenen.", "counting"),
        ("de", "Die drei Texte setzen unterschiedliche Schwerpunkte.", "counting"),
        ("fr", "Les trois textes partagent une même attention aux failles.", "counting"),
        ("de", "Die NZZ berichtet in 4 Beiträgen über die Wahl.", "counting"),
        (
            "fr",
            "Aucune des trois rédactions ne donne la parole à la victime.",
            "counting",
        ),
        ("fr", "Le commentaire, lui, ouvre trois angles sur la même décision.", "counting"),
        ("it", "Tutte e tre le testate trattano la vicenda come uno scontro.", "counting"),
        ("it", "Blick commenta il tema in tre pezzi.", "counting"),
        # A word doubled across an opening quotation mark.
        (
            "fr",
            "Le vocabulaire est géopolitique, parlant d'un « un mirage » pour la voie solitaire.",
            "doubled",
        ),
        ("de", "Er fragt, ob die Abgabe im «im schlimmsten Fall» kommen könnte.", "doubled"),
        # Our analysis scope, told to the reader.
        (
            "fr",
            "Les deux articles du Tages-Anzeiger sur Swiss Steel sont des aperçus publics : on "
            "n'en connaît que le titre et l'amorce.",
            "scope",
        ),
        ("fr", "Le texte analysé n'est qu'un aperçu public, limité au titre.", "scope"),
        (
            "de",
            "Die Einschätzung stützt sich auf die öffentlich zugängliche Vorschau.",
            "scope",
        ),
        (
            "it",
            "Trattandosi di un'anteprima pubblica, solo titolo e apertura sono valutabili.",
            "scope",
        ),
    ],
)
def test_a_slip_is_flagged_in_its_class(language: str, text: str, kind: str) -> None:
    assert _kinds(text, language) == [kind]


@pytest.mark.parametrize(
    ("language", "text"),
    [
        # A judging word that is a speaker's or a newsroom's, quoted and glossed.
        (
            "fr",
            "Watson qualifie le record de «trügerisch» (trompeur) en rappelant les livraisons "
            "de Tesla.",
        ),
        ("de", "Der Text zitiert den Präsidenten, der den Bericht «alarmistisch» nennt."),
        # The absence of a verdict grades nothing.
        ("it", "Il registro è sobrio e procedurale, senza toni allarmistici."),
        # Italian words that only look English.
        ("it", "L'unica voce citata è quella del portavoce dell'organizzazione committente."),
        # German idioms with «Stück».
        ("de", "Die Regierung kommt den Kritikern ein Stück weit entgegen."),
        # Counts of things that are not pieces or newsrooms.
        ("de", "Zwei Tage nach dem Unfall meldet die Polizei weitere Details."),
        ("fr", "L'article 26 de la Constitution est cité deux fois."),
        # A pair is not a count, in any language and however it is spelled
        # (owner's decision, 2026-10-04).
        ("de", "Beide Texte setzen unterschiedliche Schwerpunkte."),
        ("de", "Die NZZ berichtet in zwei Beiträgen über die Wahl."),
        ("de", "Die NZZ berichtet in 2 Beiträgen über die Wahl."),
        ("it", "In entrambi i testi il fatto legale è enunciato come certo."),
        ("it", "Blick commenta il tema in due pezzi."),
        ("fr", "Les deux s'accordent sur les faits, pas sur leur portée."),
        ("fr", "Les deux textes partagent une même attention aux failles."),
        ("fr", "Dans ses deux articles, la Weltwoche s'appuie sur Poutine."),
        # Excerpts and previews that are subject matter, not our reading.
        ("fr", "C'est la seule rédaction à évoquer l'extrait de casier judiciaire obligatoire."),
        ("de", "Der Bericht ist eine Vorschau auf die Herbstsession."),
        # And ordinary sentences.
        (
            "de",
            "Die NZZ rückt die Wirtschaftsdelegation in den Mittelpunkt, Watson die Symbolik.",
        ),
    ],
)
def test_what_is_not_a_slip_is_left_alone(language: str, text: str) -> None:
    assert voice_slips(text, language) == []


def test_a_flagged_sentence_is_quoted_exactly_as_the_text_has_it() -> None:
    text = (
        "Die NZZ rückt die Delegation in den Mittelpunkt. Drei Texte setzen andere "
        "Schwerpunkte.\nRSI News bleibt nüchtern."
    )
    (slip,) = voice_slips(text, "de")
    assert slip.sentence == "Drei Texte setzen andere Schwerpunkte."
    assert slip.sentence in text
    assert "Fundstelle: «Drei Texte»" in slip.objection()


def test_one_flag_per_sentence() -> None:
    # Counting and scope in one sentence: the reviser rewrites it once.
    text = "Beide Texte sind nur als Vorschau einsehbar und bleiben alarmistisch."
    assert len(voice_slips(text, "de")) == 1


def test_scope_is_left_to_the_insight_when_asked() -> None:
    """In «Was auffällt» a preview remark bounds a comparison and stays."""
    text = "Le Tages-Anzeiger, dont seul l'aperçu est disponible, met en avant l'écart."
    assert [s.kind for s in voice_slips(text, "fr")] == ["scope"]
    assert voice_slips(text, "fr", scope=False) == []


def test_a_language_without_lists_is_not_checked() -> None:
    assert voice_slips("Both pieces are alarmist.", "en") == []


def test_sentences_are_substrings_of_the_text() -> None:
    text = "Erster Satz z.B. mit Abkürzung. Zweiter Satz!\nDritter."
    assert sentences(text) == ["Erster Satz z.B. mit Abkürzung.", "Zweiter Satz!", "Dritter."]
