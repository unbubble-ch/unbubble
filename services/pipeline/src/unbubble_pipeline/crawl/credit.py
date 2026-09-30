"""Finding who a preview image belongs to.

## Why this exists

`preview.py` records the image a publisher nominates for third-party previews
and explains why storing that URL is not reproduction. It leaves one question
open, and it is the question a rightsholder actually asks: *whose photograph is
that?*

A press photo on a Swiss news page is usually not the publisher's own work. It
is licensed from Keystone-SDA, AFP, Reuters or a named freelancer, and the
licence the publisher holds covers the publisher's use. So the outlet is the
wrong answer to "who owns this", and an outlet-level permission cannot stand in
for one: a newsroom cannot consent on its agency's behalf. Art. 9 Abs. 1 URG
gives the photographer the right to be named, and naming is also the cheapest
thing that distinguishes a preview from an appropriation.

Hence: no credit, no image. This module decides which of those two it is.

## What it reads, in order of how much the publisher meant it

1. A CMS payload entry carrying the credit *next to the image's own id*. This
   is the only reading that binds a credit to a particular photograph rather
   than to the page, so it outranks everything below even though it means
   walking a framework's private data.
2. A schema.org `ImageObject` describing the nominated image -- `creditText`
   and `copyrightNotice` exist for exactly this and are maintained by the CMS.
3. The article's own `copyrightHolder` or `creditText`. Weaker: it may describe
   the text rather than the picture, so it is recorded as a distinct source and
   never silently promoted to a photo credit.
4. Meta tags that some CMSs emit for the same purpose.
5. The caption furniture around the image -- a `<figcaption>`, or an element
   whose class says `credit`, `copyright`, or (paired with caption or image
   furniture) `source`.

Each source is kept separately rather than merged, because a survey has to be
able to say *which* of them a publisher actually maintains before the pipeline
is made to depend on one.

## What it deliberately does not do

* No fetching of the image itself. IPTC metadata inside the JPEG would be the
  authoritative credit, and reading it would mean downloading the file -- which
  is the copy this whole design exists to avoid making.
* No reading a payload without binding it. A `"credit"` field somewhere in a
  page's data is not this photograph's credit; it is matched to the image id
  taken from the nominated URL or it is not used. If a publisher renames the
  field the credit goes missing, the image is not shown, and that is the
  correct outcome rather than a regression to work around.
* No guessing. An agency name found loose in the page is reported as a
  diagnostic, never returned as a credit: "Keystone appears somewhere on this
  page" is not the same statement as "this photograph is by Keystone", and
  printing the second from the first would invent an attribution.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from html import unescape
from typing import Any
from urllib.parse import unquote

from unbubble_pipeline.crawl import jsonld

__all__ = ["Credit", "agencies_mentioned", "attribution", "candidates", "find"]

#: Longest a credit can plausibly be. Anything longer is a caption that
#: happened to contain the word "Foto", not an attribution, and printing it
#: under a tile would leak a sentence of the publisher's prose.
MAX_CREDIT_CHARS = 120

#: Picture agencies whose names appearing on a page is worth counting while
#: deciding whether credits are reachable at all. Word-bounded: "ap" and "sda"
#: match inside ordinary German words otherwise.
_AGENCY = re.compile(
    r"\b(keystone(?:-sda)?|sda|ats|reuters|afp|ap|epa|imago|getty|dpa|"
    r"freshfocus|shutterstock|unsplash|pixabay)\b",
    re.I,
)

#: What turns a caption into an attribution. A `<figcaption>` is usually a
#: sentence describing the scene, and only part of it -- if any -- is a credit.
#: A word is a label only when it introduces something: requiring the colon or
#: dash is what separates "Foto: Imago" from a caption that merely contains the
#: word "image", which otherwise matched a whole paragraph of a publisher's
#: prose.
_CREDIT_LABEL = re.compile(
    r"(?:\b(?:foto|bild|photo|image|quelle|source|credit|cr\u00e9dit)\s*[:\u2013\u2014-]|\u00a9)",
    re.I,
)

#: A corporate rights notice names the house, not the photographer.
_RIGHTS_NOTICE = re.compile(
    r"all rights reserved|alle rechte vorbehalten|tous droits r\u00e9serv\u00e9s", re.I
)

#: How long a bare attribution can be. SRF ends its captions with "KEYSTONE /
#: ANTHONY ANEX" and no label, so a tail naming an agency counts as a credit
#: even unlabelled -- but only while it is short enough to be a name rather
#: than a sentence that happens to mention an agency.
MAX_UNLABELLED_CHARS = 60

#: Meta keys seen carrying a photo credit. Three kinds of key are left out on
#: purpose, each because it names the wrong party: `article:author` names who
#: wrote the text, and `copyright` and the Dublin Core rights keys carry the
#: site-wide notice ("2026 Neue Zuercher Zeitung AG, Schweiz"), a statement
#: about the page rather than about the photograph on it. Either one printed as
#: a credit would attribute every picture to somebody who did not take it.
_META_KEYS = (
    "image:credit",
    "photo_credit",
    "photo-credit",
    "image-credit",
)

_META = re.compile(
    r"""<meta\s[^>]*?(?:property|name|itemprop)\s*=\s*["'](?P<key>[^"']+)["'][^>]*?>""",
    re.I,
)
_CONTENT = re.compile(r"""content\s*=\s*["'](?P<value>[^"']*)["']""", re.I)

#: Bounded like the JSON-LD scanner next door, and for the same reason: input is
#: capped upstream, and `[^<]` cannot run past the element being read.
_FIGCAPTION = re.compile(r"<figcaption[^>]*>(?P<body>.*?)</figcaption>", re.I | re.S)
_CREDIT_ELEMENT = re.compile(
    r"""<(?P<tag>span|div|p|small|cite|figcaption)\s[^>]*?"""
    r"""(?:class|itemprop)\s*=\s*["'][^"']*(?:credit|copyright|urheber|bildquelle)[^"']*["']"""
    r"""[^>]*>(?P<body>[^<]{0,200})</(?P=tag)>""",
    re.I,
)

#: "Source" alone is too common a class name to trust -- a `<source>` element,
#: a list of sources, an article's own sourcing note. Paired with caption or
#: image furniture it is unambiguous, and it is how SRF names its photographers
#: (`media-caption__source`).
_SOURCE_ELEMENT = re.compile(
    r"""<(?P<tag>span|div|p|small|cite)\s[^>]*?"""
    r"""class\s*=\s*["'][^"']*"""
    r"""(?:caption|image|media|figure|photo|bild)[^"']*(?:source|quelle)[^"']*["']"""
    r"""[^>]*>(?P<body>[^<]{0,200})</(?P=tag)>""",
    re.I,
)
#: Digit runs at least this long identify an image rather than coinciding with
#: one. Watson's `/imgdb/1a02/Z1200,675,.../7778742727712419` shares the trailing
#: id across every crop of the same photograph, which is what lets a credit in
#: the page's data be tied to the picture actually being shown.
MIN_IMAGE_ID_DIGITS = 8
_IMAGE_ID = re.compile(rf"\d{{{MIN_IMAGE_ID_DIGITS},}}")

#: How far the brace scan will walk looking for the object a credit sits in.
#: Bounded so a page whose braces never balance cannot hold the reader.
_PAYLOAD_SCAN_LIMIT = 6000

_PAYLOAD_CREDIT = re.compile(r'"credit"\s*:\s*"(?P<value>[^"]+)"')
_PAYLOAD_CREATOR = re.compile(r'"creator"\s*:\s*"(?P<value>[^"]*)"')

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


@dataclass(slots=True, frozen=True)
class Credit:
    """An attribution, and which part of the page it was stated in."""

    text: str
    #: One of the `_SOURCE_*` names. Kept so a measurement can report which
    #: mechanisms publishers actually maintain, and so a wrong credit in
    #: production can be traced to the reading that produced it.
    source: str


SOURCE_IMAGE_PAYLOAD = "image_payload"
SOURCE_JSONLD_IMAGE = "jsonld_image"
SOURCE_JSONLD_ARTICLE = "jsonld_article"
SOURCE_META = "meta"
SOURCE_FIGCAPTION = "figcaption"
SOURCE_CREDIT_ELEMENT = "credit_element"
SOURCE_CAPTION_SOURCE = "caption_source"

#: Most deliberate first. `find` takes the first hit in this order.
PREFERENCE = (
    SOURCE_IMAGE_PAYLOAD,
    SOURCE_JSONLD_IMAGE,
    SOURCE_CREDIT_ELEMENT,
    SOURCE_CAPTION_SOURCE,
    SOURCE_META,
    SOURCE_FIGCAPTION,
    SOURCE_JSONLD_ARTICLE,
)


def _clean(raw: str) -> str | None:
    text = _SPACE.sub(" ", unescape(_TAG.sub(" ", raw))).strip(" \t\r\n\u00b7|\u2013\u2014-:")
    if not text or len(text) > MAX_CREDIT_CHARS:
        return None
    return text


def _name(value: object) -> Iterator[str]:
    """The human-readable names in a schema.org value of any shape."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key in ("name", "creditText", "copyrightNotice"):
            found = value.get(key)
            if isinstance(found, str):
                yield found
    elif isinstance(value, list):
        for item in value:
            yield from _name(item)


_IMAGE_CREDIT_KEYS = ("creditText", "copyrightNotice", "copyrightHolder", "author", "creator")


def _image_nodes(node: object) -> Iterator[dict[str, Any]]:
    """Every dict in the tree that describes an image."""
    if isinstance(node, dict):
        node_type = node.get("@type")
        types = node_type if isinstance(node_type, list) else [node_type]
        if "ImageObject" in types:
            yield node
        for key, value in node.items():
            if key.lower() == "image" and isinstance(value, dict):
                yield value
            yield from _image_nodes(value)
    elif isinstance(node, list):
        for item in node:
            yield from _image_nodes(item)


#: Shorter than this a shared word is a coincidence ("AP", "der", "SDA" inside
#: another agency's name) rather than the same party named twice.
MIN_SHARED_NAME_CHARS = 4
_WORD = re.compile(rf"[^\W_]{{{MIN_SHARED_NAME_CHARS},}}", re.UNICODE)


def _already_named(creator: str, credit: str) -> bool:
    """Whether the credit line already names this person or agency."""
    haystack = credit.casefold()
    return any(word.casefold() in haystack for word in _WORD.findall(creator))


def _enclosing_object(text: str, pos: int) -> str | None:
    """The `{...}` that encloses `pos`, found by counting braces outward.

    A regex cannot do this: the object holding a credit contains nested
    objects, and `[^{}]` stops at the first one. Bounded in both directions so
    unbalanced braces in third-party data cannot hold the reader.
    """
    start, depth = pos, 0
    while start > 0 and pos - start < _PAYLOAD_SCAN_LIMIT:
        start -= 1
        if text[start] == "}":
            depth += 1
        elif text[start] == "{":
            if depth == 0:
                break
            depth -= 1
    else:
        return None
    end, depth = pos, 0
    while end < len(text) and end - pos < _PAYLOAD_SCAN_LIMIT:
        if text[end] == "{":
            depth += 1
        elif text[end] == "}":
            if depth == 0:
                return text[start : end + 1]
            depth -= 1
        end += 1
    return None


def _from_image_payload(html_text: str, image_url: str | None) -> Iterator[Credit]:
    """A credit stated in the page's own data, beside the image's id.

    Watson ships an entry per photograph -- url, creator, credit, description --
    URL-encoded inside an attribute. Unlike every other reading here, it can be
    *bound*: the nominated image URL carries an id that appears in the same
    object, so the credit belongs to the picture being shown rather than to
    whichever photograph the page mentioned first.

    An entry with an empty `credit` yields nothing, which is how a publisher
    that stops stating one stops having its images displayed.
    """
    if image_url is None or ('"credit"' not in html_text and "%22credit%22" not in html_text):
        return
    identifiers = set(_IMAGE_ID.findall(image_url))
    if not identifiers:
        return
    decoded = unquote(html_text)
    for match in _PAYLOAD_CREDIT.finditer(decoded):
        obj = _enclosing_object(decoded, match.start())
        if obj is None or not identifiers & set(_IMAGE_ID.findall(obj)):
            continue
        credit = match.group("value").strip()
        creator_match = _PAYLOAD_CREATOR.search(obj)
        creator = creator_match.group("value").strip() if creator_match else ""
        # The agency licensed it and the photographer took it; both belong in
        # the line. Not when the credit already names them, which publishers do
        # in every combination: "IMAGO/Rolf Poss" beside a creator of "imago
        # images", or the photographer's name in both fields.
        if creator and not _already_named(creator, credit):
            credit = f"{credit} / {creator}"
        cleaned = _clean(credit)
        if cleaned:
            yield Credit(cleaned, SOURCE_IMAGE_PAYLOAD)


def _from_jsonld_image(html_text: str) -> Iterator[Credit]:
    for blob in jsonld.blocks(html_text):
        for image in _image_nodes(blob):
            for key in _IMAGE_CREDIT_KEYS:
                for raw in _name(image.get(key)):
                    cleaned = _clean(raw)
                    if cleaned:
                        yield Credit(cleaned, SOURCE_JSONLD_IMAGE)


def _from_jsonld_article(html_text: str) -> Iterator[Credit]:
    for blob in jsonld.blocks(html_text):
        nodes = blob if isinstance(blob, list) else [blob]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            for key in ("creditText", "copyrightNotice", "copyrightHolder"):
                for raw in _name(node.get(key)):
                    cleaned = _clean(raw)
                    if cleaned:
                        yield Credit(cleaned, SOURCE_JSONLD_ARTICLE)


def _from_meta(html_text: str) -> Iterator[Credit]:
    for match in _META.finditer(html_text):
        if match.group("key").strip().lower() not in _META_KEYS:
            continue
        content = _CONTENT.search(match.group(0))
        if content is None:
            continue
        cleaned = _clean(content.group("value"))
        if cleaned:
            yield Credit(cleaned, SOURCE_META)


def _from_credit_element(html_text: str) -> Iterator[Credit]:
    for match in _CREDIT_ELEMENT.finditer(html_text):
        cleaned = _clean(match.group("body"))
        if cleaned is None:
            continue
        # The class says "credit"; the content still has to be one. RTS files
        # its translation byline ("Adaptation web: ld") under the same class,
        # and a translator printed under a photograph is a false attribution.
        found = attribution(cleaned)
        if found:
            yield Credit(found, SOURCE_CREDIT_ELEMENT)


def _from_source_element(html_text: str) -> Iterator[Credit]:
    for match in _SOURCE_ELEMENT.finditer(html_text):
        cleaned = _clean(match.group("body"))
        if cleaned:
            yield Credit(cleaned, SOURCE_CAPTION_SOURCE)


def attribution(text: str) -> str | None:
    """The part of a caption or element that attributes, or None.

    A figcaption is a sentence about the scene and the credit is a fragment of
    it, so this cuts rather than accepts: from the label where there is one,
    otherwise from the last separator. Taking the whole caption would reproduce
    the publisher's prose under our tile, which is the opposite of the point.
    """
    if _RIGHTS_NOTICE.search(text):
        return None
    tail = re.split(r"\s[\u2013\u2014|\u00b7-]\s|(?<=[a-z)\]])\.\s(?=[A-Z\[])", text)[-1].strip()
    label = _CREDIT_LABEL.search(tail)
    if label is not None:
        found = tail[label.start() :].strip()
        return found if found and len(found) <= MAX_CREDIT_CHARS else None
    # Unlabelled, it counts only when it names a picture agency and is short
    # enough to be that name: publishers printing "KEYSTONE / NAME" with no
    # "Foto:" in front of it are stating a credit just as plainly.
    if _AGENCY.search(tail) and len(tail) <= MAX_UNLABELLED_CHARS:
        return tail
    return None


def _from_figcaption(html_text: str) -> Iterator[Credit]:
    for match in _FIGCAPTION.finditer(html_text):
        cleaned = _clean(match.group("body"))
        if cleaned is None:
            continue
        found = attribution(cleaned)
        if found:
            yield Credit(found, SOURCE_FIGCAPTION)


_READERS = {
    SOURCE_JSONLD_IMAGE: _from_jsonld_image,
    SOURCE_JSONLD_ARTICLE: _from_jsonld_article,
    SOURCE_META: _from_meta,
    SOURCE_CREDIT_ELEMENT: _from_credit_element,
    SOURCE_CAPTION_SOURCE: _from_source_element,
    SOURCE_FIGCAPTION: _from_figcaption,
}


def candidates(html_text: str, image_url: str | None = None) -> list[Credit]:
    """Every attribution the page states, in preference order, deduplicated.

    All of them rather than the best one, because deciding which mechanisms are
    worth depending on requires knowing which ones fired.

    Without `image_url` the payload reading is skipped: it is the one reading
    that binds a credit to a particular photograph, and unbound it would be a
    guess dressed as the most trustworthy source available.
    """
    found: list[Credit] = []
    seen: set[tuple[str, str]] = set()
    for source in PREFERENCE:
        reader = (
            _from_image_payload(html_text, image_url)
            if source == SOURCE_IMAGE_PAYLOAD
            else _READERS[source](html_text)
        )
        for credit in reader:
            key = (credit.source, credit.text.casefold())
            if key not in seen:
                seen.add(key)
                found.append(credit)
    return found


def find(html_text: str, image_url: str | None = None) -> Credit | None:
    """The attribution to print, or None when the page states none.

    None means the image is not shown. That is the intended outcome rather than
    a degraded one: an uncredited photograph is the case this module exists to
    catch.
    """
    for credit in candidates(html_text, image_url):
        # An article-level rights holder describes the text and only maybe the
        # picture. It is surveyed, but it is not allowed to become the caption
        # under someone's photograph on its own.
        if credit.source != SOURCE_JSONLD_ARTICLE:
            return credit
    return None


def agencies_mentioned(html_text: str) -> set[str]:
    """Picture agencies named anywhere on the page. A diagnostic, not a credit.

    Answers "is an attribution present in this page at all", which is what
    separates "the publisher states no credit" from "we cannot read the one it
    states" -- two findings with opposite consequences.
    """
    return {match.group(1).lower() for match in _AGENCY.finditer(html_text)}
