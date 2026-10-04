"""Turning publisher markup into the plain text it stands for.

One rule shared by ingestion, which decodes what a feed delivers, and by the
migrations that repair what was stored before ingestion decoded it. Two copies
of it would drift, and a teaser repaired one way and ingested another reads
differently depending only on when it arrived.
"""

import html

__all__ = ["MAX_DECODE_PASSES", "decode_entities"]

#: How many layers of escaping are undone. A feed that escapes an already
#: escaped summary delivers «&amp;nbsp;», which one pass turns into the
#: «&nbsp;» a reader then sees: one Le Temps teaser among 27,134 articles on
#: production on 2026-10-04 was stored that way. No stored text needed more
#: than two passes; the third is margin. Bounded so a string that keeps
#: producing entities cannot loop, though `html.unescape` never lengthens one.
MAX_DECODE_PASSES = 3


def decode_entities(text: str) -> str:
    """Decode character references until the text stops changing.

    A literal ampersand that starts no reference («M&A», «Procter & Gamble»)
    is left as it is, so decoding text that holds no entity changes nothing.
    """
    for _ in range(MAX_DECODE_PASSES):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text
