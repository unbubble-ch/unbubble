"""Sentences that slip out of the reader-facing register the prompts ask for.

The prompts already forbid every one of these, and the model still writes them:
on a reading of 21 published texts after the re-synthesis of 2026-10-03,
roughly one in four carried at least one. They are a sentence each, the rest of
the text around them is sound, and a person can see every one of them at a
glance -- which is what makes them a mechanical check and not another paragraph
of prompt.

Five classes, one reason each:

- **Judging** words are a verdict on a newsroom or a piece in unbubble's own
  voice («alarmistisch», «tendancieux»), which CLAUDE.md rule 2 forbids. Only
  words that are always a verdict are listed: «einseitig» also means
  "unilateral" and «polémique» is also "the controversy", so neither is here.
- **English** words are the prompts' own vocabulary leaking into the reader's
  language («committen», «framing»), plus «Stück(e)» for an article, which is
  "piece" translated word for word and is not how German speaks of one.
- **Counting** three or more pieces or newsrooms in prose («in allen vier
  Berichten», «trois angles») repeats what the page already shows, and is wrong
  as soon as a new article joins the story or syndicated mastheads collapse into
  one. A pair is not a count (see `_NUMBER`).
- **A doubled word** across an opening quotation mark («d'un « un mirage »»)
  is the model gluing its own words to a term that already carried them.
- **Analysis scope** («aperçu public», «nur die öffentlich sichtbare
  Vorschau») in a newsroom's card is how we read the newsroom, not what the
  newsroom did. The source entry under the card already says so with its own
  hint, and in the card it reads as an excuse -- and was twice followed by a
  claim about the body it had just said it never saw. Only cards: in the
  insight the same words bound a comparison and stay.

A flag is never a deletion. It becomes an objection on that one sentence and
goes to the revision step the reviewer's objections already use, which rewrites
the sentence and nothing else (`unbubble_pipeline.synthesis.revision`).

The lists are per language and written natively, not translated from one
another: the words a model reaches for when it slips are different in each.
Anything inside quotation marks is ignored by the word classes, because a
quoted term is a speaker's or a newsroom's own word, and quoting
«alarmistisch» from a politician is reporting, not judging.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from unbubble_core.llm.guardrails.terms import _QUOTED
from unbubble_core.llm.guardrails.text import SENTENCE_END

SlipClass = Literal["judging", "english", "counting", "doubled", "scope"]


@dataclass(frozen=True, slots=True)
class Slip:
    """One flagged sentence, the class it fell into and the words that did it."""

    sentence: str
    kind: SlipClass
    match: str

    def objection(self) -> str:
        """The reason as a reviewer would write it, in German for the review card."""
        return f"{_REASONS[self.kind]} (Fundstelle: «{self.match}»)"


#: The reason each class gives the reviser. German because the review card a
#: person reads is German (prompts/revise.md says so to the model), and each
#: one asks for a rewrite, never a deletion: the sentence usually says
#: something true in the wrong words.
_REASONS: dict[SlipClass, str] = {
    "judging": (
        "Wertendes Wort in unserer eigenen Stimme. Beschreibe, was der Text tut "
        "(was er betont, wen er zitiert, wie er gewichtet), statt ihn zu bewerten; "
        "der Inhalt des Satzes bleibt."
    ),
    "english": (
        "Englisches oder wörtlich aus dem Englischen übertragenes Wort. Schreibe "
        "den Satz in idiomatischer Sprache des Textes neu; der Inhalt bleibt."
    ),
    "counting": (
        "Zählt Beiträge oder Redaktionen im Fliesstext. Die Seite zeigt die Zahl "
        "selbst; formuliere ohne Zahl (nenne die Redaktionen oder sprich von "
        "«den Beiträgen»), der Inhalt bleibt."
    ),
    "doubled": ("Dasselbe Wort steht vor und nach dem Anführungszeichen. Setze es nur einmal."),
    "scope": (
        "Spricht über die Grundlage unserer Analyse (Vorschau, Teaser, Auszüge), "
        "nicht über den Beitrag. Die Quellenliste weist das bereits aus. Beschreibe "
        "nur, was der Beitrag zeigt, ohne die Einschränkung zu erwähnen, und "
        "behaupte nichts über Teile, die nicht gelesen wurden."
    ),
}


def _words(*stems: str) -> str:
    return "|".join(stems)


# --- Judging ----------------------------------------------------------------
#
# Whole words with their inflections (`\w*` or spelled out), so a compound
# that only contains one is not read as one. Each word is a verdict in every
# use a news comparison could give it.
_JUDGING: dict[str, str] = {
    "de": _words(
        r"alarmistisch\w*",
        r"Alarmismus",
        r"tendenziös\w*",
        r"rei(?:ss|ß)erisch\w*",
        r"polemisch\w*",
        r"manipulativ\w*",
        r"unseriös\w*",
        r"voreingenommen\w*",
        r"unausgewogen\w*",
        r"effekthascherisch\w*",
        r"Effekthascherei",
        r"sensationsheischend\w*",
        r"sensationslüstern\w*",
        r"sensationalistisch\w*",
        r"Panikmache",
        r"Stimmungsmache",
        r"schönfärberisch\w*",
        r"Schönfärberei",
        r"Schlagseite",
        r"hämisch\w*",
        r"moralisierend\w*",
        r"distanzlos\w*",
    ),
    "fr": _words(
        r"alarmistes?",
        r"alarmisme",
        r"tendancieu(?:x|se|ses)",
        r"sensationnalistes?",
        r"sensationnalisme",
        r"racoleu(?:r|rs|se|ses)",
        r"manipulat(?:eur|eurs|rice|rices)",
        r"partiale?s?",
        r"partiaux",
        r"partialité",
        r"peu sérieu(?:x|se|ses)",
        r"déséquilibrée?s?",
        r"caricatura(?:l|le|les|ux)",
        r"orienté idéologiquement",
        r"moralisat(?:eur|eurs|rice|rices)",
        r"sans distance",
    ),
    "it": _words(
        r"allarmistic[oaie]",
        r"allarmistich[ei]",
        r"allarmismo",
        r"tendenzios[oaie]",
        r"sensazionalistic[oaie]",
        r"sensazionalistich[ei]",
        r"sensazionalismo",
        r"fazios[oaie]",
        r"faziosità",
        r"manipolator[ei]",
        r"manipolatori[oa]",
        r"scandalistic[oaie]",
        r"scandalistich[ei]",
        r"poco seri[oaie]",
        r"squilibrat[oaie]",
        r"moralistic[oaie]",
        r"moralistich[ei]",
        r"senza distanza",
    ),
}

# --- English ----------------------------------------------------------------
#
# The vocabulary of the prompts and of English-language media analysis, which
# is where a model slips from. Loanwords German, French and Italian readers use
# themselves -- «Teaser», «Paywall», «Lead», «Story», «Narrativ» -- are left out:
# they are not mistakes, they are the readers' own words.
_ENGLISH_COMMON = (
    r"commit(?:s|ted|ment)?",
    r"committen",
    r"committet",
    r"framing",
    r"framed",
    r"bias",
    r"biased",
    r"coverage",
    r"insights?",
    r"pieces?",
    r"outlets?",
    r"newsrooms?",
    r"takeaways?",
    r"wording",
    r"storyline",
    r"stance",
    r"tone",
    r"headlines?",
)
_ENGLISH: dict[str, str] = {
    "de": _words(
        *_ENGLISH_COMMON,
        # "piece" translated: «die zwei Stücke», «in beiden Stücken». Not «ein
        # Stück weit», «Stück für Stück» or «pro Stück», which are German. A
        # play («das Stück handelt von …») is German too and cannot be told
        # apart; no story in the measured corpus reviewed one.
        r"(?<!pro )Stück(?:e|en|s)?(?!\s+(?:weit|für|Land|Weg|Arbeit|Geschichte|Normalität))",
    ),
    "fr": _words(*_ENGLISH_COMMON, r"statements?", r"reporting"),
    "it": _words(*_ENGLISH_COMMON, r"statements?", r"reporting"),
}

# --- Counting ---------------------------------------------------------------
#
# A number from three up, written out or in digits, governing one of the nouns
# a text is counted in, with at most one word between («drei weitere
# Beiträge», «trois autres articles»). Two words admitted a date or a length
# («drei Tage nach dem Bericht»), which is not a count of anything on the page.
#
# A pair is not a count, in any of the three languages (owner's decision,
# 2026-10-04): «beide Texte», «zwei Beiträge», «les deux textes», «deux
# articles», «entrambi i testi», «due pezzi» name a pair the reader sees at a
# glance, and «both» alone was 374 of the 811 flags in this class's first pass.
# One rule, so «zwei» and «deux» are out with «beide», and a digit counts only
# from 3.
_FROM_THREE = r"[3-9]|[1-9]\d+"
_NUMBER: dict[str, str] = {
    "de": _words(
        _FROM_THREE,
        r"drei",
        r"vier",
        r"fünf",
        r"sechs",
        r"sieben",
        r"acht",
        r"neun",
        r"zehn",
        r"elf",
        r"zwölf",
    ),
    "fr": _words(
        _FROM_THREE,
        r"trois",
        r"quatre",
        r"cinq",
        r"six",
        r"sept",
        r"huit",
        r"neuf",
        r"dix",
        r"onze",
        r"douze",
    ),
    "it": _words(
        _FROM_THREE,
        r"tre",
        r"quattro",
        r"cinque",
        r"sei",
        r"sette",
        r"otto",
        r"nove",
        r"dieci",
        r"undici",
        r"dodici",
    ),
}
_COUNTED: dict[str, str] = {
    "de": _words(
        r"Berichte?n?",
        r"Beitr(?:ag|äge|ägen)",
        r"Artikeln?",
        r"Redaktionen",
        r"Texte?n?",
        r"Stücke?n?",
        r"Kommentare?n?",
        r"Quellen",
    ),
    "fr": _words(
        r"articles?",
        r"contributions?",
        r"rédactions?",
        r"textes?",
        r"angles?",
        r"pièces?",
        r"papiers?",
        r"commentaires?",
        r"sources",
    ),
    "it": _words(
        r"articol[oi]",
        r"contribut[oi]",
        r"redazion[ei]",
        r"test[oi]",
        r"pezz[oi]",
        r"testat[ae]",
        r"comment[oi]",
        r"font[ei]",
    ),
}

# --- Analysis scope ----------------------------------------------------------
#
# What we were able to read, said in the reader's text. The source list carries
# it per article (`limitedAssessment*` in the web app's locales); the prose
# needn't, and must not then contradict it.
#: French elides with either apostrophe, and a model writes both. Named once
#: because `RUF001` calls the typographic one ambiguous, which is the point.
_APOSTROPHE = "['’]"  # noqa: RUF001

_SCOPE: dict[str, str] = {
    "de": _words(
        r"öffentlich sichtbare\w*",
        r"öffentlich zugängliche\w*",
        r"(?:frei )?zugängliche\w* (?:Vorschau|Teil|Anriss)",
        # Not «eine Vorschau auf die Session», which is a kind of article.
        r"Vorschau(?!\s+auf)",
        r"Anriss",
        r"nur (?:den |die |der )?(?:Titel|Schlagzeile|Lead|Teaser)",
        r"(?:hinter|vor) der (?:Bezahlschranke|Paywall)",
        r"vorliegende\w* (?:Texte?n?|Beitr\w+|Auszüge?n?|Extrakte?n?|Material)",
        r"Auszüge?n?(?!\s+aus)",
        r"Extrakte?n?",
        r"Volltext",
    ),
    "fr": _words(
        rf"aperçus?(?! d(?:e|u|{_APOSTROPHE}))(?: publics?)?",
        rf"que (?:le titre et )?l{_APOSTROPHE}amorce",
        r"accessibles? au public",
        r"(?:pièces|textes|articles|extraits) fourni(?:e?s)",
        rf"extraits?(?!\s+d(?:e|u|{_APOSTROPHE}))",
        r"texte intégral",
        r"derrière (?:le|un) (?:paywall|mur payant)",
        rf"(?:on|nous) n{_APOSTROPHE}en (?:connaît|connaissons) que",
    ),
    "it": _words(
        r"anteprim[ae](?: pubblic[ah]e?)?",
        r"accessibil[ei] al pubblico",
        r"(?:testi|articoli|estratti|pezzi) fornit[ie]",
        r"estratt[oi](?!\s+d[ei])",
        r"testo integrale",
        r"dietro (?:il|un) paywall",
        r"solo (?:il )?titolo",
    ),
}

#: A word repeated across an opening quotation mark: «d'un « un mirage »»,
#: «im «im schlimmsten Fall»», «l'expertise « expertise psychiatrique »». The
#: model glued its own words to a term that already carried them. Any word
#: repeated that way is the slip, so it is not a list.
_DOUBLED = re.compile(r"\b(\w+)\s*[«„“\"‹]\s*\1\b", re.IGNORECASE)  # noqa: RUF001

#: A quoted term with the translation the prompts ask for right after it:
#: «trügerisch» (trompeur). The gloss is the newsroom's word in the reader's
#: language, so it is as much theirs as the quote and is blanked with it.
_GLOSSED = re.compile(rf"(?:{_QUOTED.pattern})(?:\s*\([^()]*\))?")

#: A judging word under a negation describes an absence of the verdict
#: («senza toni allarmistici», «ohne reisserischen Ton»), which grades nothing.
_NEGATED = re.compile(
    r"(?<!\w)(?:ohne|nicht|kein\w*|sans|ni|pas|senza|né|non)\s+(?:\w+\s+)?$", re.IGNORECASE
)


def _bounded(alternatives: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


_PATTERNS: dict[str, tuple[tuple[SlipClass, re.Pattern[str]], ...]] = {
    code: (
        ("judging", _bounded(_JUDGING[code])),
        ("english", _bounded(_ENGLISH[code])),
        (
            "counting",
            re.compile(
                rf"(?<!\w)(?:{_NUMBER[code]})\s+(?:[\w-]+\s+)?(?:{_COUNTED[code]})(?!\w)",
                re.IGNORECASE,
            ),
        ),
        ("scope", _bounded(_SCOPE[code])),
    )
    for code in ("de", "fr", "it")
}


def _unquoted(sentence: str) -> str:
    """The sentence with every quoted span and its gloss blanked out, at the same length."""
    return _GLOSSED.sub(lambda m: " " * len(m.group(0)), sentence)


def _first(kind: SlipClass, pattern: re.Pattern[str], bare: str) -> str | None:
    for found in pattern.finditer(bare):
        if kind == "judging" and _NEGATED.search(bare[: found.start()]):
            continue
        return found.group(0)
    return None


def sentences(text: str) -> list[str]:
    """The sentences of a text, as substrings of it, so a flag can be found again."""
    out: list[str] = []
    for paragraph in text.split("\n"):
        out.extend(s.strip() for s in SENTENCE_END.split(paragraph) if s.strip())
    return out


def voice_slips(text: str, language: str, *, scope: bool = True) -> list[Slip]:
    """Every sentence of ``text`` that falls into one of the classes, first class only.

    One flag per sentence: the reviser rewrites the sentence once, and a
    second reason for the same sentence would only lengthen the objection.

    ``scope`` is False for the insight. A card speaks for one newsroom, and the
    source entry under it already says when its basis was a preview; the
    insight compares newsrooms, has no such entry, and «in der Vorschau» there
    honestly bounds a claim that would otherwise reach into text nobody read
    (owner's decision, 2026-10-04).
    """
    patterns = _PATTERNS.get(language)
    if patterns is None:
        return []
    slips: list[Slip] = []
    for sentence in sentences(text):
        bare = _unquoted(sentence)
        doubled = _DOUBLED.search(sentence)
        if doubled:
            slips.append(Slip(sentence, "doubled", doubled.group(0)))
            continue
        for kind, pattern in patterns:
            if kind == "scope" and not scope:
                continue
            # Quoted words are a newsroom's or a speaker's own; only the
            # words in our voice are read, for every class: a number in a
            # quoted headline is the headline's count, not ours.
            found = _first(kind, pattern, bare)
            if found:
                slips.append(Slip(sentence, kind, found))
                break
    return slips


__all__ = ["Slip", "SlipClass", "sentences", "voice_slips"]
