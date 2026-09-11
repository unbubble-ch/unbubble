"""Reading the structured data a publisher embeds in its own page.

Two callers need it and each had its own copy of the same pattern and the same
parse loop: the paywall detector reads `isAccessibleForFree`, which is the
publisher's own statement about whether an article is free, and the preview
reader takes the image the publisher nominated. Those are different questions
about the same block, and one of the two copies would eventually have been
fixed alone.

Scanning HTML with a regex is the right tool only because of what is being
asked. This does not parse the document; it finds one kind of script tag and
hands its contents to a JSON parser, which is where anything structural
actually happens. A malformed block is skipped rather than raising, because a
page with one broken script tag is not a page we should refuse to read.
"""

import json
import re
from collections.abc import Iterator

__all__ = ["blocks"]

#: `[^>]` throughout rather than `.`, so the scan for the closing angle bracket
#: cannot run past the tag it is reading. Input is capped upstream, which is
#: what bounds this on a page whose tag never closes.
_SCRIPT = re.compile(
    r'<script[^>]*\stype=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


def blocks(html_text: str) -> Iterator[object]:
    """Every JSON-LD block in the page that parses, in document order."""
    for raw in _SCRIPT.findall(html_text):
        try:
            yield json.loads(raw.strip())
        except (ValueError, TypeError):
            # One publisher's broken block says nothing about the next one's.
            continue
