#!/usr/bin/env python3
"""Build the language-region map asset from a Wikimedia cantons SVG.

Why this exists as a checked-in script rather than a hand-drawn shape: the map
answers the question the product is for -- did the other language regions
report this at all? -- so its outline should be Switzerland, not an
impression of it. It reads canton geometry from a published base map, groups
the cantons into the three language regions, and simplifies the result down to
something that can sit inside a story tile at 52px.

It is also the licence record. The base map is public domain, so no credit is
owed; we carry one anyway, and it travels inside the generated asset so it
cannot drift away from the geometry it describes. A CC BY-SA alternative is
kept in SOURCES and deliberately not used: it would have put a ShareAlike
obligation on our own derived geometry, which is a poor trade for a slightly
crisper eastern border on a map that renders 52px wide.

Regenerate with:
    uv run --with shapely python tools/geo/build_language_regions.py

shapely is pulled in ephemerally rather than added to the workspace: it is
needed to dissolve canton borders and nothing at runtime wants it. The SVG
path grammar is parsed here rather than with a library, because a build-time
dependency on an SVG library would outlive its usefulness.
"""

import argparse
import json
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from lxml import etree
from shapely.geometry import Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "apps" / "web" / "app" / "assets" / "geo" / "language-regions.json"

USER_AGENT = "UnbubbleBot/0.1 (+https://unbubble.ch/bot)"


@dataclass(frozen=True)
class Source:
    """A base map, with the provenance and the obligations that come with it."""

    key: str
    url: str
    page: str
    title: str
    author: str
    licence: str
    licence_url: str
    #: False for a public-domain base. Recorded rather than assumed, because it
    #: is the whole reason one base was chosen over the other.
    attribution_required: bool
    #: How the cantons are recovered from this particular file.
    extractor: str


#: Both candidates are kept so the choice stays visible and reversible.
#:
#: `kantone_der_schweiz` is the one we ship, and the reason is the licence, not
#: the geometry: the two are equivalent at the sizes we draw (same landmarks,
#: same language boundaries, within ~7% on output size). Commons reports it
#: `License=pd`, `Copyrighted=False`, `AttributionRequired=false`, so nothing
#: copyleft attaches to the map we derive from it. `suisse_cantons` is CC BY-SA
#: or GFDL, which would have obliged us to release our adapted geometry under
#: ShareAlike.
SOURCES = {
    "kantone_der_schweiz": Source(
        key="kantone_der_schweiz",
        url="https://upload.wikimedia.org/wikipedia/commons/8/8b/Kantone_der_Schweiz.svg",
        page="https://commons.wikimedia.org/wiki/File:Kantone_der_Schweiz.svg",
        title="Kantone der Schweiz.svg",
        author="KarzA",
        licence="Public domain",
        licence_url="https://commons.wikimedia.org/wiki/Template:PD-self",
        attribution_required=False,
        extractor="grundkarte_labels",
    ),
    "suisse_cantons": Source(
        key="suisse_cantons",
        url="https://upload.wikimedia.org/wikipedia/commons/f/f8/Suisse_cantons.svg",
        page="https://commons.wikimedia.org/wiki/File:Suisse_cantons.svg",
        title="Suisse cantons.svg",
        author="Pymouss44",
        licence="CC BY-SA 4.0",
        licence_url="https://creativecommons.org/licenses/by-sa/4.0/",
        attribution_required=True,
        extractor="path_ids",
    ),
}

#: Majority language per canton. Fribourg, Valais, Bern and Graubuenden are
#: multilingual and are assigned by majority -- which is also roughly how the
#: media markets divide, since RTS serves the Romandie including the francophone
#: Bernese Jura. The map is a coverage indicator, not a linguistic census, and
#: the methodology page says so.
REGIONS = {
    "fr": ["GE", "VD", "NE", "JU", "FR", "VS"],
    "it": ["TI"],
    "de": [
        "ZH",
        "BE",
        "LU",
        "UR",
        "SZ",
        "OW",
        "NW",
        "GL",
        "ZG",
        "SO",
        "BS",
        "BL",
        "SH",
        "AR",
        "AI",
        "SG",
        "GR",
        "AG",
        "TG",
    ],
}

CANTONS = [code for codes in REGIONS.values() for code in codes]

#: Simplification tolerance in source user units. The map renders between 36px
#: and 180px wide from a ~1050-unit-wide box, so detail finer than this is
#: invisible at every size we ever draw it -- and paid for in bundle bytes on
#: every page that shows a story tile.
EPS = 2.2

#: Drops slivers and tiny enclaves. Switzerland has real exclaves, but none
#: that survive being drawn two pixels across.
MIN_AREA = 90.0

#: Bezier flattening resolution. Cantons are drawn with long, gentle curves, so
#: eight segments is already finer than EPS will keep.
BEZIER_STEPS = 8

# Upper case only: `re.I` already covers the lower half, and spelling both
# made every letter a duplicate in its own class. The flag has to stay for
# the exponent, where a path may write `2E-3`.
TOKEN = re.compile(r"([MZLHVCSQTA])|(-?\d*\.?\d+(?:e[-+]?\d+)?)", re.I)

#: A path is tokenised to a flat list where a str is a command letter and a
#: float is a coordinate. Flat rather than tagged pairs so the types stay
#: checkable without a tagged-union dance at every read.
Token = str | float
Point2 = tuple[float, float]
Ring = list[Point2]


def fetch(source: Source) -> str:
    if not source.url.startswith("https://"):
        raise SystemExit(f"refusing to fetch a non-https base map: {source.url}")
    request = urllib.request.Request(source.url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        return response.read().decode("utf-8", errors="replace")


def extract_by_path_id(svg: str) -> dict[str, list[Ring]]:
    """Cantons that carry their own two-letter `id`, which is the easy case."""
    outlines: dict[str, list[Ring]] = {}
    for code in CANTONS:
        element = re.search(rf'<path[^>]*?\bid="{code}".*?(?:/>|</path>)', svg, re.S)
        if not element:
            raise SystemExit(f"canton {code} not found in the base map")
        data = re.search(r'\bd="([^"]+)"', element.group(0))
        if not data:
            raise SystemExit(f"canton {code} has no path data")
        outlines[code] = flatten(data.group(1))
    return outlines


#: The base map's six-colour cantonal palette. Everything else on the
#: Grundkarte layer is a river (fill:none) or a sub-pixel crumb left behind by
#: the label layer, and must not be mistaken for territory.
PASTEL = {"#fffa99", "#ccecc1", "#cce4f7", "#fcca6c", "#e3bbe2", "#f9a690"}

#: Geneva carries no abbreviation label at all, and the baselines of
#: Basel-Stadt's and Schaffhausen's labels fall just outside their small
#: polygons. Three hand-picked interior points, in source coordinates.
SEEDS = {"GE": (100.0, 525.0), "BS": (404.0, 125.0), "SH": (564.0, 86.0)}

INKSCAPE_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
SVG_NS = "{http://www.w3.org/2000/svg}"


def _translation(transform: str | None) -> Point2:
    """The accumulated offset of a transform attribute.

    Only translations appear in this file, and the assert is there so that a
    future re-upload introducing a matrix or a scale fails loudly instead of
    silently drawing Switzerland in the wrong place.
    """
    dx = dy = 0.0
    if transform:
        if re.search(r"matrix|scale|rotate", transform):
            raise SystemExit(f"unsupported transform in the base map: {transform}")
        for match in re.finditer(r"translate\(([^)]*)\)", transform):
            values = [float(v) for v in re.split(r"[,\s]+", match.group(1).strip()) if v]
            dx += values[0]
            dy += values[1] if len(values) > 1 else 0.0
    return dx, dy


def extract_from_grundkarte(svg: str) -> dict[str, list[Ring]]:
    """Cantons recovered by geometry, for a base map whose paths carry no ids.

    The file is an Inkscape drawing: the cantons are anonymous filled paths on a
    `Grundkarte` layer, and the only per-canton handles anywhere in it are the
    two-letter text labels on the `Abkuerzung` layer. So each label is matched
    to the polygon containing it. Everything else in the file -- lakes, border
    contours, capital-city dots, the legend, and 26 coats of arms that account
    for most of its 2.9 MB -- is ignored.
    """
    # Entity resolution off: the same posture as the sitemap parsing, and this
    # reads a 2.9 MB file off the public internet.
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(svg.encode("utf-8"), parser=parser)
    layers = {group.get(INKSCAPE_LABEL): group for group in root if group.tag == SVG_NS + "g"}
    for required in ("Grundkarte", "Abkuerzung"):
        if required not in layers:
            raise SystemExit(f"base map has no {required!r} layer; it was probably re-drawn")

    labels: dict[str, Point2] = {}
    for text in layers["Abkuerzung"].iter(SVG_NS + "text"):
        code = "".join(text.itertext()).strip()
        x, y = text.get("x"), text.get("y")
        if code and x and y:
            labels[code] = (float(x), float(y))
    labels.update(SEEDS)

    # Each entry is one path element's rings, kept together: a canton drawn as
    # mainland plus exclaves is one piece and must be owned as one.
    pieces: list[list[Ring]] = []

    def walk(node: etree._Element, dx: float, dy: float) -> None:
        for child in node:
            ox, oy = _translation(child.get("transform"))
            if child.tag == SVG_NS + "path":
                style = child.get("style") or ""
                fill = re.search(r"fill:(#[0-9a-fA-F]{6})", style)
                if not fill or fill.group(1).lower() not in PASTEL:
                    continue
                data = child.get("d")
                if not data:
                    continue
                rings = [[(x + dx + ox, y + dy + oy) for x, y in ring] for ring in flatten(data)]
                if rings:
                    pieces.append(rings)
            elif child.tag == SVG_NS + "g":
                walk(child, dx + ox, dy + oy)

    walk(layers["Grundkarte"], *_translation(layers["Grundkarte"].get("transform")))

    shapes = [unary_union(_polygons(rings)) for rings in pieces]

    # A label can fall inside more than one piece: St. Gallen is drawn as a
    # solid shape *under* the two Appenzells, so it contains their labels too.
    # The smallest containing piece is the real owner.
    owner: dict[int, str] = {}
    for code, position in labels.items():
        point = Point(position)
        hits = [i for i, shape in enumerate(shapes) if shape.contains(point)]
        if not hits:
            raise SystemExit(f"no polygon contains the label for {code}")
        owner[min(hits, key=lambda i: shapes[i].area)] = code

    # What is left over are exclaves and enclaves, which have no label of their
    # own. Each goes to whichever canton it lies closest to.
    for index, shape in enumerate(shapes):
        if index in owner:
            continue
        nearest = min(owner, key=lambda i: shapes[i].distance(shape))
        owner[index] = owner[nearest]

    outlines: dict[str, list[Ring]] = {}
    for index, rings in enumerate(pieces):
        outlines.setdefault(owner[index], []).extend(rings)

    missing = [code for code in CANTONS if code not in outlines]
    if missing:
        raise SystemExit(f"cantons not recovered from the base map: {missing}")
    return outlines


EXTRACTORS = {
    "path_ids": extract_by_path_id,
    "grundkarte_labels": extract_from_grundkarte,
}


def _tokenize(d: str) -> list[Token]:
    tokens: list[Token] = []
    for match in TOKEN.finditer(d):
        tokens.append(match.group(1) if match.group(1) else float(match.group(2)))
    return tokens


def _bezier(p0: Point2, p1: Point2, p2: Point2, p3: Point2) -> Ring:
    points: Ring = []
    for step in range(1, BEZIER_STEPS + 1):
        t = step / BEZIER_STEPS
        u = 1 - t
        points.append(
            (
                u * u * u * p0[0]
                + 3 * u * u * t * p1[0]
                + 3 * u * t * t * p2[0]
                + t * t * t * p3[0],
                u * u * u * p0[1]
                + 3 * u * u * t * p1[1]
                + 3 * u * t * t * p2[1]
                + t * t * t * p3[1],
            )
        )
    return points


def flatten(d: str) -> list[Ring]:
    """Path data -> closed polylines in absolute coordinates."""
    tokens = _tokenize(d)
    index = 0
    subpaths: list[Ring] = []
    current: Ring = []
    cursor: Point2 = (0.0, 0.0)
    start: Point2 = (0.0, 0.0)
    command: str | None = None
    last_control: Point2 | None = None

    def read(count: int) -> list[float]:
        """The next `count` coordinates, skipping a repeated command letter."""
        nonlocal index
        values: list[float] = []
        for _ in range(count):
            while isinstance(tokens[index], str):
                index += 1
            values.append(float(tokens[index]))
            index += 1
        return values

    while index < len(tokens):
        token = tokens[index]
        if isinstance(token, str):
            command = token
            index += 1
            if command in "Zz":
                if len(current) > 2:
                    subpaths.append(current)
                current = []
                cursor = start
                continue
        if command is None:
            index += 1
            continue
        relative = command.islower()
        letter = command.upper()

        if letter == "M":
            x, y = read(2)
            cursor = (cursor[0] + x, cursor[1] + y) if relative else (x, y)
            start = cursor
            if len(current) > 2:
                subpaths.append(current)
            current = [cursor]
            # An implicit lineto follows a moveto, per the SVG grammar.
            command = "l" if relative else "L"
        elif letter == "L":
            x, y = read(2)
            cursor = (cursor[0] + x, cursor[1] + y) if relative else (x, y)
            current.append(cursor)
        elif letter == "H":
            (x,) = read(1)
            cursor = (cursor[0] + x, cursor[1]) if relative else (x, cursor[1])
            current.append(cursor)
        elif letter == "V":
            (y,) = read(1)
            cursor = (cursor[0], cursor[1] + y) if relative else (cursor[0], y)
            current.append(cursor)
        elif letter == "C":
            x1, y1, x2, y2, x, y = read(6)
            if relative:
                c1 = (cursor[0] + x1, cursor[1] + y1)
                c2 = (cursor[0] + x2, cursor[1] + y2)
                end = (cursor[0] + x, cursor[1] + y)
            else:
                c1, c2, end = (x1, y1), (x2, y2), (x, y)
            current.extend(_bezier(cursor, c1, c2, end))
            last_control, cursor = c2, end
        elif letter == "S":
            x2, y2, x, y = read(4)
            if relative:
                c2 = (cursor[0] + x2, cursor[1] + y2)
                end = (cursor[0] + x, cursor[1] + y)
            else:
                c2, end = (x2, y2), (x, y)
            c1 = (
                (2 * cursor[0] - last_control[0], 2 * cursor[1] - last_control[1])
                if last_control
                else cursor
            )
            current.extend(_bezier(cursor, c1, c2, end))
            last_control, cursor = c2, end
        elif letter in "QT":
            if letter == "Q":
                x1, y1, x, y = read(4)
                control = (cursor[0] + x1, cursor[1] + y1) if relative else (x1, y1)
                end = (cursor[0] + x, cursor[1] + y) if relative else (x, y)
            else:
                x, y = read(2)
                control = cursor
                end = (cursor[0] + x, cursor[1] + y) if relative else (x, y)
            c1 = (
                cursor[0] + 2 / 3 * (control[0] - cursor[0]),
                cursor[1] + 2 / 3 * (control[1] - cursor[1]),
            )
            c2 = (end[0] + 2 / 3 * (control[0] - end[0]), end[1] + 2 / 3 * (control[1] - end[1]))
            current.extend(_bezier(cursor, c1, c2, end))
            cursor = end
        elif letter == "A":
            values = read(7)
            end = values[5], values[6]
            cursor = (cursor[0] + end[0], cursor[1] + end[1]) if relative else end
            current.append(cursor)
        else:
            index += 1

    if len(current) > 2:
        subpaths.append(current)
    return subpaths


def _polygons(rings: list[Ring]) -> list[Polygon]:
    """Rings -> valid shapely polygons, small fragments dropped."""
    shapes: list[Polygon] = []
    for ring in rings:
        if len(ring) < 4:
            continue
        polygon = Polygon(ring)
        if not polygon.is_valid:
            # Traced outlines self-intersect here and there; buffer(0) is the
            # standard repair and leaves valid geometry untouched.
            polygon = polygon.buffer(0)
        if polygon.is_empty:
            continue
        shapes.extend(
            part for part in getattr(polygon, "geoms", [polygon]) if part.area >= MIN_AREA
        )
    return shapes


def _rings(geometry: BaseGeometry) -> list[Ring]:
    """Flatten a (Multi)Polygon into rings, holes included."""
    rings: list[Ring] = []
    for part in getattr(geometry, "geoms", [geometry]):
        if part.is_empty or part.area < MIN_AREA:
            continue
        rings.append(list(part.exterior.coords))
        rings.extend(list(hole.coords) for hole in part.interiors if Polygon(hole).area >= MIN_AREA)
    return rings


def build(source: Source) -> dict[str, object]:
    raw = EXTRACTORS[source.extractor](fetch(source))

    # Dissolve the canton borders inside each region *before* simplifying.
    # Simplifying the cantons individually and concatenating them, which is the
    # obvious order, is wrong twice over: the internal borders survive as
    # strokeable outlines and turn a 52px map into lace, and neighbouring
    # cantons drift apart under independent simplification, opening slivers
    # along the Roestigraben where the two regions are supposed to meet.
    merged = {
        region: unary_union([shape for code in codes for shape in _polygons(raw[code])]).simplify(
            EPS, preserve_topology=True
        )
        for region, codes in REGIONS.items()
    }

    # The country as one shape: painted underneath, so any residual drift
    # between two simplified regions shows a neutral tone rather than a white
    # crack, and so the outline can be stroked without tracing every seam.
    country = unary_union(list(merged.values())).simplify(EPS, preserve_topology=True)

    geometry = {**merged, "country": country}
    rings = {name: _rings(shape) for name, shape in geometry.items()}

    every = [point for group in rings.values() for ring in group for point in ring]
    min_x = min(p[0] for p in every)
    max_x = max(p[0] for p in every)
    min_y = min(p[1] for p in every)
    max_y = max(p[1] for p in every)
    scale = 100.0 / (max_x - min_x)

    def emit(ring: Ring) -> str:
        scaled = [((x - min_x) * scale, (y - min_y) * scale) for x, y in ring]
        head = f"M{scaled[0][0]:.1f} {scaled[0][1]:.1f}"
        return head + "".join(f"L{x:.1f} {y:.1f}" for x, y in scaled[1:]) + "Z"

    paths = {name: "".join(emit(ring) for ring in group) for name, group in rings.items()}

    print(f"{source.key}:")
    for name, data in paths.items():
        print(f"  {name:>7}: {len(rings[name]):>2} rings, {len(data):>6} chars")
    print(f"  total: {sum(len(d) for d in paths.values())} chars")

    return {
        "_comment": (
            "GENERATED by tools/geo/build_language_regions.py -- do not edit by hand. "
            "Cantons dissolved into language regions by majority language, then "
            "simplified for display at 36-180px. Rings use fill-rule evenodd."
        ),
        "attribution": {
            "title": source.title,
            "author": source.author,
            "source": source.page,
            "licence": source.licence,
            "licence_url": source.licence_url,
            "required": source.attribution_required,
            "changes": (
                "Cantons dissolved into the three language regions, curves flattened to "
                "polygons, geometry simplified, small enclaves removed, recoloured."
            ),
        },
        "width": 100,
        "height": round((max_y - min_y) * scale, 1),
        "paths": paths,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=sorted(SOURCES), default="kantone_der_schweiz")
    parser.add_argument("--out", type=Path, default=OUT)
    arguments = parser.parse_args()

    asset = build(SOURCES[arguments.source])
    arguments.out.parent.mkdir(parents=True, exist_ok=True)
    arguments.out.write_text(json.dumps(asset, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {arguments.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
