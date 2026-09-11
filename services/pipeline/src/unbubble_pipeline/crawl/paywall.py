"""Paywall detection.

Never circumvent a paywall or registration wall (docs/legal.md 2.1). The job here
is only to *recognise* one, so the article is recorded as ``teaser_only`` and
no full text is ever stored for it.

Detection is deliberately conservative: when unsure, treat the article as
paywalled. A false positive costs one article's worth of analysis depth. A
false negative means storing text we had no business storing.
"""

import re
from dataclasses import dataclass

import structlog
from lxml import etree
from lxml import html as lxml_html

from unbubble_pipeline.crawl import jsonld

log = structlog.get_logger(__name__)

#: schema.org's own signal, emitted by most Swiss publishers' JSON-LD.

#: Structural markers, as XPath rather than CSS: cssselect is an optional lxml
#: extra, and when it is missing `cssselect()` raises ImportError. This check
#: was silently dead until a test caught it, so it now uses only what lxml
#: guarantees.
_CLASS_MARKERS = ("paywall", "piano-offer", "pw-overlay", "paid-content")
_MARKER_XPATHS = (
    "//*[@data-paywall]",
    "//*[@id='paywall']",
    "//*[@data-testid='paywall']",
    *(
        f"//*[contains(concat(' ', normalize-space(@class), ' '), ' {name} ')]"
        for name in _CLASS_MARKERS
    ),
)

#: A body this short is a teaser, whatever the markup claims.
MIN_FREE_ARTICLE_CHARS = 900

#: Phrases that only appear on gated content, in all three languages. Found
#: the hard way: Weltwoche served 1623 characters of navigation chrome ending
#: in "nur fuer Abonnenten zugaenglich", which cleared the length threshold and
#: was stored as if it were an article.
_GATE_PHRASES = re.compile(
    r"(?:"
    # de
    r"nur f[uü]r abonnent|f[uü]r abonnenten zug[aä]nglich|nur mit abo"
    r"|weiterlesen mit|jetzt abo|abo abschliess|artikel ist teil des"
    # fr
    r"|r[ée]serv[ée] aux abonn[ée]s|cet article est r[ée]serv[ée]"
    r"|abonnez-vous pour|d[ée]j[àa] abonn[ée]"
    # it
    r"|riservato agli abbonati|contenuto riservato|gi[àa] abbonato"
    r"|abbonati per (?:continuare|leggere)"
    r")",
    re.I,
)

#: Above this length a subscription call-to-action is footer furniture on an
#: otherwise complete article, not a gate. Keeps long free pieces safe.
GATE_PHRASE_MAX_CHARS = 3000


@dataclass(slots=True)
class PaywallVerdict:
    paywalled: bool
    reason: str


def _iter_jsonld(html_text: str) -> list[object]:
    return list(jsonld.blocks(html_text))


def _accessible_flags(node: object) -> list[bool]:
    """Collect every ``isAccessibleForFree`` in a JSON-LD blob, at any depth."""
    found: list[bool] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key.lower() == "isaccessibleforfree":
                if isinstance(value, bool):
                    found.append(value)
                elif isinstance(value, str):
                    found.append(value.strip().lower() in ("true", "yes"))
            else:
                found.extend(_accessible_flags(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_accessible_flags(item))
    return found


def _declared_access(html_text: str) -> bool | None:
    """The publisher's own ``isAccessibleForFree``, from the first blob to state it.

    None when no JSON-LD block says anything either way, which is the common
    case and the reason the heuristics below exist at all.
    """
    for blob in _iter_jsonld(html_text):
        flags = _accessible_flags(blob)
        if flags:
            return all(flags)
    return None


def _structural_marker(html_text: str) -> str | None:
    """The first paywall marker in the markup, as the xpath that matched."""
    try:
        tree = lxml_html.fromstring(html_text)
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return None  # malformed markup is not itself a paywall signal
    for xpath in _MARKER_XPATHS:
        if tree.xpath(xpath):
            return xpath
    return None


def detect(
    html_text: str,
    extracted_text: str | None,
    *,
    outlet_paywall_model: str = "free",
    min_chars: int = MIN_FREE_ARTICLE_CHARS,
) -> PaywallVerdict:
    """Decide whether an article page is behind a wall."""
    # 1. The publisher's own declaration wins.
    declared = _declared_access(html_text)
    if declared is False:
        return PaywallVerdict(True, "jsonld:isAccessibleForFree=false")
    declared_free = declared is True

    # 2. Structural markers.
    marker = _structural_marker(html_text)
    if marker is not None:
        return PaywallVerdict(
            True, f"marker:{marker.split(chr(39))[1] if chr(39) in marker else marker}"
        )

    body_length = len(extracted_text or "")

    # 3. An explicit "subscribers only" notice inside what we would otherwise
    #    store. Length-guarded so a free article's footer CTA does not trip it.
    if extracted_text and body_length < GATE_PHRASE_MAX_CHARS:
        match = _GATE_PHRASES.search(extracted_text)
        if match:
            return PaywallVerdict(True, f"gate_phrase:{match.group(0).lower()[:40]}")

    # 4. Length, but only where the declared model makes a wall plausible. A
    #    walled outlet that served us a stub is the common case and exactly
    #    what the model predicts; an outlet we know is free serving a short
    #    page is a thin page, not a wall -- Blick's video pages yield 180-390
    #    characters. Inferring a paywall from length alone marked 210 articles
    #    from free outlets as "Bezahlartikel" in one week, several of them
    #    from a single transient fetch, and `paywalled` is supposed to record
    #    what the publisher does rather than what we managed to get.
    if body_length < min_chars and outlet_paywall_model != "free":
        if outlet_paywall_model == "hard" or not declared_free:
            return PaywallVerdict(True, f"short_body:{body_length}<{min_chars}")
        log.debug("paywall.short_but_declared_free", chars=body_length)

    return PaywallVerdict(False, "free")
