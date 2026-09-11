"""Finding an article's preview image.

## Why this is not the same question as headlines and teasers

unbubble's display store holds headlines, teasers and links. That rests on
brevity: a headline is too short to attract copyright protection, so quoting it
is safe. **A photograph has no brevity defence.** A press photo is a separately
protected work, usually licensed from an agency (Keystone-SDA, AFP, Reuters),
and there is no "short excerpt" of an image -- you either show it or you do not.
So the argument that covers our text does not extend to pictures, and this is
squarely a question for the pre-launch legal session (docs/legal.md 2, Phase 6).

## What this module does, and why that part is safe

It records the URL of the image the publisher *itself* nominates for third-party
previews: `og:image`, or `twitter:image`, or the JSON-LD `image`. That tag exists
so that messengers, social networks and search engines can render a link
preview; publishing it is an invitation to do exactly that.

Storing a URL is not reproduction. Nothing is copied, resized or re-hosted, and
`display_preview_images` decides whether the URL is ever handed to a browser.
When it is, the reader's browser fetches the file from the publisher's own
server, so the publisher serves it, counts it, and can withdraw it at any time
by changing one header.

## What it deliberately does not do

* No images from the article body -- only the tag the publisher nominated.
* No copying, caching, resizing or re-hosting.
* No image where the publisher nominated none. A missing picture is a missing
  picture; substituting a stock photo would misrepresent the source.
"""

import json
import re
from html import unescape
from urllib.parse import urljoin

import structlog

log = structlog.get_logger(__name__)

_META = re.compile(
    r"""<meta\s[^>]*?(?:property|name)\s*=\s*["'](?P<key>og:image(?::secure_url|:url)?
        |twitter:image(?::src)?)["'][^>]*?>""",
    re.I | re.X,
)
_CONTENT = re.compile(r"""content\s*=\s*["'](?P<value>[^"']+)["']""", re.I)
_JSONLD = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S
)

#: Tracking pixels, logos and sharing badges masquerading as preview images.
_REJECT = re.compile(r"(sprite|logo|placeholder|default|1x1|pixel|blank|avatar)", re.I)

#: Order of preference: the tags publishers maintain most carefully first.
_PREFERRED = (
    "og:image:secure_url",
    "og:image:url",
    "og:image",
    "twitter:image",
    "twitter:image:src",
)


def _plausible(url: str) -> bool:
    if not url or len(url) > 1000:
        return False
    if not url.startswith(("http://", "https://", "//", "/")):
        return False
    return not _REJECT.search(url)


def _from_jsonld(html_text: str, base_url: str) -> str | None:
    for raw in _JSONLD.findall(html_text):
        try:
            blob = json.loads(raw.strip())
        except (ValueError, TypeError):
            continue
        for candidate in _walk_images(blob):
            # Same reason as the meta path: a URL inside JSON-LD embedded in
            # HTML can still carry encoded ampersands.
            decoded = unescape(candidate)
            if _plausible(decoded):
                return urljoin(base_url, decoded)
    return None


def _walk_images(node: object) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key.lower() == "image":
                if isinstance(value, str):
                    found.append(value)
                elif isinstance(value, dict) and isinstance(value.get("url"), str):
                    found.append(value["url"])
                elif isinstance(value, list):
                    found.extend(item for item in value if isinstance(item, str))
                    found.extend(
                        item["url"]
                        for item in value
                        if isinstance(item, dict) and isinstance(item.get("url"), str)
                    )
            else:
                found.extend(_walk_images(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_images(item))
    return found


def find(html_text: str, base_url: str) -> str | None:
    """The publisher's own nominated preview image URL, or None."""
    candidates: dict[str, str] = {}
    for match in _META.finditer(html_text):
        content = _CONTENT.search(match.group(0))
        if content is None:
            continue
        # The attribute is read with a regex, so HTML entities arrive raw and
        # have to be decoded here. Blick's og:image carries five query
        # parameters separated by `&amp;`, and leaving them encoded produced a
        # URL that 404s -- every Blick preview silently fell back to the
        # branded placeholder, including in the front-page hero, which read as
        # a broken page rather than a missing image.
        candidates.setdefault(match.group("key").lower(), unescape(content.group("value")).strip())

    for key in _PREFERRED:
        url = candidates.get(key)
        if url and _plausible(url):
            return urljoin(base_url, url)

    return _from_jsonld(html_text, base_url)
