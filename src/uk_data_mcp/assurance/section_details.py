"""Closely spaced road captions and openings on native engineering sheets.

Only use a value printed with a compatible local caption or witnessed
arrow. Geometry identifies the evidence, never the size. Each view must
stand on its own, including mirrored sections and repeated structures.
"""

from __future__ import annotations

import re

from .. import _bridge_layout as layout
from .. import printed_dimensions as printed
from . import dimension_lines, sections
from . import road_sections as road
from .section_chains import Rule, _horizontal
from .title_block import join

_LANE = re.compile(r"LANE ?([1-9])")
_METRES = re.compile(r"(?:0|[1-9][0-9]?)\.[0-9]{2,3}")
_BRIDGE = {"SECTION", "ELEVATION", "CARRIAGEWAY"}
_BORE = {"TUNNEL", "ROAD", "LEVEL", "CARRIAGEWAY", "ADDITIONAL", "CLEARANCE", "ZONE"}
_METRIC = {"TYPICAL", "CROSS", "SECTION"}


def pattern(tokens, note):
    if not note or note.get("method") != "layout":
        return
    if _METRIC <= tokens and sections.general_metres(note):
        if _BORE <= tokens:
            return "bores"
        if any(_LANE.fullmatch(k) or k == "LANE" for k in tokens):
            return "lanes"
    if note["unit"] == "mm" and _BRIDGE <= tokens:
        if {"UNDERPASS", "CHAMFER"} <= tokens:
            return "box"
        if {"BEARING", "BEARINGS", "BETWEEN"} <= tokens:
            return "supports"
        if {"UNDERPASS", "FOOTWAY", "SPAN"} <= tokens:
            return "route"
        if {"RAIL", "LAND", "FOOTWAY", "SPAN"} <= tokens:
            return "land"


def _one(options):
    return road._only(iter(options))


def _clear(layer, *words):
    return all(printed._clean(layer, w) and not layer.translucent(w) for w in words)


def _level(words, fig, *, step, radius):
    """Line in a short centred column. Include signs, qualifiers and stray digits."""
    h = fig.height
    return sorted(
        (
            w
            for w in words
            if abs(w.cy - fig.cy - step * h) < 0.24 * h
            and max(w.left - fig.cx, fig.cx - w.right) < radius * h
        ),
        key=lambda w: w.left,
    )


def _caption(words, fig):
    """Lane numbers may be attached, separate or stacked between word and value."""
    h = fig.height
    row = _level(words, fig, step=-0.8, radius=0.64)
    if not row or len(row) > 2:
        return
    lower = join(row)
    name = lower.text.upper()
    if re.fullmatch("[1-9]", name) or name in ("RESERVE", "SHOULDER", "STRIP"):
        top = _one(_level(words, fig, step=-2 * (fig.cy - lower.cy) / h, radius=0.55))
        if not top or abs(top.cx - fig.cx) > 0.16 * h:
            return
        row = [top, *row]
        name = join(row).text.upper()
    if abs(lower.cx - fig.cx) > 0.16 * h or any(abs(w.height - h) > 0.1 * h for w in row):
        return
    # Refuse reductions such as "Min Lane 1", "Existing verge" or
    # "Hard shoulder varies" whose extra words fall just outside the centre.
    for part in row:
        if any(
            w not in row
            and (
                (
                    abs(w.cy - part.cy) < 0.39 * h
                    and max(w.left - part.right, part.left - w.right) < 0.1 * h
                )
                or (
                    w.token
                    in (
                        "MIN",
                        "MINIMUM",
                        "MAX",
                        "MAXIMUM",
                        "VARIES",
                        "EXISTING",
                        "ABOVE",
                        "BELOW",
                        "APPROX",
                        "TYP",
                        "NOM",
                        "UP",
                        "TO",
                    )
                    and -0.39 < (part.cy - w.cy) / h < 1.3
                    and max(w.left - part.right, part.left - w.right) < 0.65 * h
                )
            )
            for w in words
        ):
            return
    if lane := _LANE.fullmatch(name):
        return int(lane[1]), f"Lane {lane[1]}", row
    label = {
        "VERGE": "Verge",
        "CENTRAL RESERVE": "Central reserve",
        "HARDSTRIP": "Hard strip",
        "HARD STRIP": "Hard strip",
        "HARD SHOULDER": "Hard shoulder",
    }.get(name)
    if label:
        return 0, label, row


def _lanes(layer, note):
    """Require adjacent numbered lanes and retain each local caption."""
    words = layer.words[0]
    values = [w for w in words if _METRES.fullmatch(w.text) and 4 < w.height < 19]
    if not 2 <= len(values) <= 96:
        return
    pairs = []
    for fig in values:
        h = fig.height
        if any(
            w is not fig
            and abs(w.cy - fig.cy) < 0.48 * h
            and max(w.left - fig.right, fig.left - w.right) < 0.43 * h
            for w in words
        ):
            continue
        found = _caption(words, fig)
        if not found:
            continue
        number, name, parts = found
        if _clear(layer, fig, *parts) and layer.clear(join(parts)):
            pairs.append((fig, number, name, parts))
    anchors = [
        f
        for f, n, _, _ in pairs
        if n
        and any(
            m
            and abs(m - n) == 1
            and abs(g.cy - f.cy) < 0.16 * f.height
            and abs(g.height - f.height) < 0.1 * f.height
            and 1.24 < abs(g.cx - f.cx) / f.height < 4.6
            for g, m, _, _ in pairs
        )
    ]
    if not anchors:
        return
    for fig, number, name, parts in pairs:
        if number and fig not in anchors:
            continue
        if not number and not any(
            abs(fig.height - w.height) < 0.1 * fig.height
            and 0.85 < abs(fig.cx - w.cx) / fig.height < 5.1
            and -0.4 < (fig.cy - w.cy) / fig.height < (4.2 if name == "Hard strip" else 1.6)
            for w in anchors
        ):
            continue
        item = printed._candidate(layer, note, fig, parts, "width", name + " width")
        if item:
            item.pop("text_rotation")
            item["context"] = "Printed cross section. Check the chainage, direction and issue."
            yield item


def _bores(layer, note):
    """Require a separate set of visible landmarks around each upright bore."""
    words = layer.words[0]
    if len(words) > 2400:
        return
    deck = [w for w in words if w.token == "CARRIAGEWAY"]
    if not 1 <= len(deck) <= 6:
        return
    for caption in deck:
        h = caption.height
        if not 6 < h < 20:
            continue
        # The vertical figure is between road level and the extra
        # clearance zone. Do not treat it as the posted headroom.
        choices = []
        for angle in (90, 270):
            for w in layer.words[angle]:
                point = layout.displayed(w, angle)
                if abs(point.cx - caption.cx) < 2 * h and 2.5 < (caption.cy - point.cy) / h < 7:
                    choices.append((w, point, angle))
        match = _one(choices)
        if not match:
            continue
        fig, point, angle = match
        if not _METRES.fullmatch(fig.text) or not printed._clean(layer, fig, angle):
            continue
        if layer.translucent(point) or any(
            w != fig
            and abs(w.cy - fig.cy) < fig.height
            and max(w.left - fig.right, fig.left - w.right) < 1.2 * fig.height
            for w in layer.words[angle]
        ):
            continue
        level = _one(
            w
            for w in words
            if w.token == "LEVEL"
            and 2 < abs(w.cx - point.cx) / h < 7
            and 0 < (point.cy - w.cy) / h < 2
        )
        if not level:
            continue
        road_name = _one(
            w
            for w in words
            if w.token == "ROAD"
            and abs(w.cx - level.cx) < 0.5 * h
            and 0.6 < (level.cy - w.cy) / h < 1.9
        )
        additional = _one(
            w
            for w in words
            if w.token == "ADDITIONAL"
            and abs(w.cx - point.cx) < 11 * h
            and 5 < (point.cy - w.cy) / h < 11
        )
        if not road_name or not additional:
            continue
        phrase = sorted(
            (
                w
                for w in words
                if abs(w.cy - additional.cy) < 0.2 * h
                and additional.left - 0.2 * h <= w.left <= additional.right + 6 * h
            ),
            key=lambda w: w.left,
        )
        if [w.token for w in phrase] != ["ADDITIONAL", "CLEARANCE", "ZONE"]:
            continue
        if not _clear(layer, road_name, level, caption, *phrase):
            continue
        item = printed._candidate(
            layer,
            note,
            fig,
            [road_name, level],
            "clearance",
            "Tunnel section clearance",
            angle=angle,
        )
        if item:
            item["rotate_ccw"] = item.pop("text_rotation")
            item["context"] = (
                "Vertical figure above the carriageway. Verify road level and the additional "
                "clearance zone separately. No vehicle limit or measured headroom is established."
            )
            yield item


def _row_values(layer, note):
    """Read locally centred component labels just below millimetre values."""
    words = layer.words[0]
    choices = [v for v in words if road._NUM.fullmatch(v.text) and 2 < v.height < 12]
    if len(choices) > 180:
        return
    for fig in choices:
        h = fig.height
        start = _level(words, fig, step=1.24, radius=0.72)
        if not start:
            continue
        first = join(start)
        if not first.text.startswith("("):
            # The first word of a long parenthesised name need not
            # overlap the figure. Verify the complete line below.
            start = _level(words, fig, step=1.24, radius=6.0)
        if not start or len(start) > 4:
            continue
        parts = start
        line = join(start)
        if abs(line.cx - fig.cx) > 0.21 * h:
            continue
        name = line.text.upper()
        if name in ("(CENTRAL", "(HARD", "(SINGLE", "(DUAL"):
            extra = _one(_level(words, fig, step=2.5, radius=0.71))
            if not extra or abs(extra.cx - fig.cx) > 0.21 * h:
                continue
            parts = [*parts, extra]
            name = join(parts).text.upper()
        name = {
            "(FOOTWAY)": "Footway",
            "(SINGLE CARRIAGEWAY)": "Single carriageway",
            "(DUAL CARRIAGEWAY)": "Dual carriageway",
            "(COMBINED FOOTWAY / CYCLEWAY)": "Combined footway and cycleway",
            "(VERGE)": "Verge",
            "(HARD STRIP)": "Hard strip",
            "(CARRIAGEWAY)": "Carriageway",
            "(CENTRAL RESERVE)": "Central reserve",
            "(EXISTING NETWORK RAIL LAND)": "Existing rail land",
            "(FARM ACCESS)": "Farm access",
            "(FARM ACCESS": "Farm access",
        }.get(name)
        if not name or any(not 0.83 < h / w.height < 1.22 for w in parts):
            continue
        if not _clear(layer, fig, *parts) or len(_level(words, fig, step=0, radius=1.7)) != 1:
            continue
        if any(
            w not in parts
            and abs(w.cy - p.cy) < 0.31 * h
            and max(w.left - p.right, p.left - w.right) < 0.53 * h
            for p in parts
            for w in words
        ):
            continue
        if item := road._read(
            layer,
            fig,
            parts,
            name + " width",
            note,
            context="Width at the labelled section. Check adjacent components and limits.",
        ):
            yield name, fig, item


def _road_rows(pairs):
    """Two staggered rows. Require two carriageways straddling a central reserve."""
    for key, centre, _ in pairs:
        if key != "Central reserve":
            continue
        h = centre.height
        row = sorted(
            (
                v
                for v in pairs
                if abs(v[1].cy - centre.cy) < 0.3 * h and abs(v[1].cx - centre.cx) < 40 * h
            ),
            key=lambda v: v[1].cx,
        )
        if [v[0] for v in row] != [
            "Verge",
            "Carriageway",
            "Central reserve",
            "Carriageway",
            "Verge",
        ]:
            continue
        if not all(4 < (b[1].cx - a[1].cx) / h < 22 for a, b in zip(row, row[1:])):
            continue
        for _, _, item in row:
            yield item
        # Do not invent a partner for a missing hard strip.
        for a, b in zip(row, row[1:]):
            strip = _one(
                v
                for v in pairs
                if v[0] == "Hard strip"
                and a[1].cx < v[1].cx < b[1].cx
                and 3.1 < (centre.cy - v[1].cy) / h < 5.7
            )
            if strip:
                yield strip[2]


def _route(pairs, rules, existing):
    """Centre component and adjacent footways beside an underpass span."""
    for key, mid, item in pairs:
        if key not in ("Single carriageway", "Dual carriageway"):
            continue
        h = mid.height
        main = _one(
            r for r in rules if abs(r.x - mid.cx) < 0.16 * h and 0.35 < (r.y - mid.cy) / h < 0.9
        )
        if not main:
            continue
        span = _one(
            r
            for r in rules
            if r.left < main.left < main.right < r.right
            and 3 * h < main.y - r.y < 22 * h
            and any(
                q["kind"] == "span"
                and q["method"] == "layout"
                and abs((q["bbox"][0] + q["bbox"][2]) / 2 - r.x) < h
                and 0 < r.y - q["bbox"][1] < 3 * h
                for q in existing
            )
        )
        if not span:
            continue
        # Side callouts can be outside a narrow pair of arrows.
        for sign, outer, inner in ((-1, span.left, main.left), (1, span.right, main.right)):
            if not 1.9 < abs(outer - inner) / h < 18:
                continue
            side = _one(
                v
                for v in pairs
                if v[0] in ("Footway", "Combined footway and cycleway")
                and abs(v[1].cy - mid.cy) < 0.25 * h
                and sign * (v[1].cx - inner) > 0
                and sign * (v[1].cx - outer) < 11 * h
            )
            if side:
                yield side[2]
        yield {**item, "line_bbox": main.box}


def _rail_land(pairs, rules):
    for key, mid, item in pairs:
        if key != "Existing rail land":
            continue
        h = mid.height
        main = _one(
            r for r in rules if abs(r.x - mid.cx) < 0.2 * h and 1.7 < (r.y - mid.cy) / h < 2.4
        )
        if not main:
            continue
        for outer in (main.left, main.right):
            edge = _one(
                r
                for r in rules
                if r != main
                and abs(r.y - main.y) < 0.3
                and min(abs(r.left - outer), abs(r.right - outer)) < 0.3
            )
            if not edge:
                continue
            neighbour = _one(
                q
                for name, fig, q in pairs
                if name in ("Farm access", "Footway")
                and abs(fig.cx - edge.x) < 0.2 * h
                and abs(fig.cy - mid.cy) < 0.2 * h
            )
            if neighbour:
                yield {**neighbour, "line_bbox": edge.box}
        yield {
            **item,
            "line_bbox": main.box,
            "context": "Width labelled as rail land on the drawing. Verify legal boundaries separately.",
        }


def _bearings(layer, note, rules):
    """A stated bearing-centre span with both supports identified."""
    from dataclasses import replace

    words = layer.words[0]
    # The conventional centre-line mark superimposes C and L. Resolve
    # exactly that pair, with identical bounds in this view. Other
    # overprints, including any intersecting numeral, still block it.
    symbols = {(v.left, v.top, v.right, v.bottom) for v in words if v.text == "CL"}
    layer = replace(
        layer,
        suspects=[
            s
            for s in layer.suspects
            if s.text != "C L" or (s.left, s.top, s.right, s.bottom) not in symbols
        ],
    )
    for ruler in rules:
        row = sorted(
            (
                w
                for w in words
                if ruler.left < w.cx < ruler.right and 0.25 < (ruler.y - w.cy) / w.height < 0.84
            ),
            key=lambda w: w.cx,
        )
        if len(row) != 5 or [w.token for w in row[1:]] != ["BETWEEN", "CL", "OF", "BEARINGS"]:
            continue
        fig = row[0]
        h = fig.height
        if abs(join(row).cx - ruler.x) > 0.32 * h or not _clear(layer, *row):
            continue
        if not all(
            _one(
                w
                for w in words
                if w.token == "BEARING"
                and abs(w.cx - x) < 0.4 * h
                and 1.3 < (ruler.y - w.cy) / h < 3
                and _clear(layer, w)
            )
            and _one(
                w
                for w in words
                if w.token == "CL"
                and abs(w.cx - x) < 0.4 * h
                and 2.8 < (ruler.y - w.cy) / h < 4.1
                and _clear(layer, w)
            )
            for x in (ruler.left, ruler.right)
        ):
            continue
        yield road._read(
            layer,
            fig,
            row[1:],
            "Span between bearing centres",
            note,
            kind="span",
            rule=ruler,
            context="Bearing centre spacing. Check the supports and direction separately.",
        )


def _box(layer, note, arrows):
    """Check a rectangular opening with paired wall and slab thickness callouts."""
    words = layer.words[0]
    for turn, (left, right, axis, gaps) in arrows:
        if turn or len(gaps) != 1:
            continue
        start, end = gaps[0]
        figure = _one(w for w in words if start < w.cx < end and abs(w.cy - axis) < 0.26 * w.height)
        if not figure or not road._NUM.fullmatch(figure.text):
            continue
        h = figure.height
        if abs(figure.cx - (left + right) / 2) > 0.24 * h or not 7 < (right - left) / h < 42:
            continue
        wall = [
            _one(
                w
                for w in words
                if road._NUM.fullmatch(w.text)
                and 0.35 < sign * (w.cx - x) / h < 2.5
                and 1.2 < (w.cy - axis) / h < 2.5
            )
            for x, sign in ((left, -1), (right, 1))
        ]
        if not all(wall) or wall[0].text != wall[1].text or abs(wall[0].cy - wall[1].cy) > 0.2 * h:
            continue
        tag = _one(
            w
            for w in words
            if w.token == "UNDERPASS" and left < w.cx < right and 2 * h < axis - w.cy < 10 * h
        )
        cut = _one(
            w
            for w in words
            if w.token == "CHAMFER" and left < w.cx < right and 4 * h < axis - w.cy < 14 * h
        )
        if not tag or not cut or not _clear(layer, tag, cut, figure, *wall):
            continue
        for vertical, (top, bottom, x, breaks) in arrows:
            if not vertical or len(breaks) != 1 or not top < cut.cy < tag.cy < axis < bottom:
                continue
            if not 1.9 < (x - right) / h < 6 or not 0.6 < (bottom - top) / (right - left) < 3:
                continue
            a, b = breaks[0]
            height = _one(
                f
                for f in layer.words[270]
                if a < 1000 - f.cx < b and abs(f.cy - x) < 0.3 * f.height
            )
            if not height or not road._NUM.fullmatch(height.text):
                continue
            # Require arrows through both slabs at the upper and lower faces.
            if not all(
                _one(
                    side
                    for side, (u, v, y, g) in arrows
                    if side
                    and not g
                    and left < y < right
                    and abs(face - (v if face == top else u)) < 0.4
                    and 0.7 * h < v - u < 4 * h
                )
                for face in (top, bottom)
            ):
                continue
            width = road._read(
                layer, figure, [tag], "Internal underpass width", note, rule=Rule(left, right, axis)
            )
            size = road._read(
                layer,
                height,
                [tag],
                "Internal underpass height",
                note,
                kind="height",
                angle=270,
                rule=Rule(top, bottom, x),
            )
            if width and size:
                for item in (width, size):
                    item["context"] = (
                        "Structural opening at the section. Check chamfers, services, surfacing and usable headroom separately."
                    )
                    yield item


def _deck_tips(page, transform):
    """Ends of a dimension drawn in two pieces across a break in the view.

    Each piece must have a witness crossing its tip, an intact shaft and
    a filled arrowhead, in that paint order. Never join a pair of open
    ends by extending one of the lines.
    """
    from collections import deque

    import pypdfium2 as pdf

    bounds, rotation = page.get_bbox(), page.get_rotation()
    aspect = page.get_height() / page.get_width()
    queue = deque(maxlen=3)
    probes = 0
    for index, obj in enumerate(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_PATH], max_depth=1)):
        if index >= 12000 or probes >= 300:
            return
        queue.append((obj, pdf.raw.FPDFPath_CountSegments(obj)))
        if len(queue) != 3 or queue[0][1] != 2 or queue[1][1] != 2 or queue[2][1] not in (3, 4):
            continue
        probes += 1
        witness, line, head = [
            dimension_lines._shape(q, n, bounds, rotation, transform) for q, n in queue
        ]
        if not witness or not line or not head:
            continue
        for sign in (-1, 1):
            end = dimension_lines._arrow(head, sign, aspect)
            if not end:
                continue
            base, tip, y, length = end
            if (
                abs(witness[0][0] - tip) > 0.2
                or abs(witness[1][0] - tip) > 0.2
                or not min(v for _, v in witness) + 0.5 < y < max(v for _, v in witness) - 0.5
                or abs(line[0][1] - y) > 0.16
                or abs(line[1][1] - y) > 0.16
            ):
                continue
            a, b = sorted(x for x, _ in line)
            inner, other = (a, b) if sign == -1 else (b, a)
            if abs(inner - base) < 0.15 and b - a > 8 * length:
                yield sign, tip, y, other, length


def _across_break(layer, note, page, transform, rules, existing):
    """An overall dimension printed above several explicit component widths."""
    words = layer.words[0]
    if not {"DECK", "BRIDGE", "CARRIAGEWAY", "VERGE"} <= {w.token for w in words}:
        return
    ends = list(_deck_tips(page, transform))
    if not 2 <= len(ends) <= 48:
        return
    for sign, left, y, tail, size in ends:
        if sign != -1:
            continue
        end = _one(
            t
            for t in ends
            if t[0] == 1
            and abs(t[2] - y) < 0.15
            and abs(t[4] - size) < 0.1 * size
            and 0 < t[1] - left < 900
        )
        if not end:
            continue
        _, right, _, other, _ = end
        if not left < other < tail < right:
            continue
        # Overlapping shafts alone cannot establish what is dimensioned.
        # Require an explicit deck section and the same left witness.
        first = _one(
            r for r in rules if abs(r.left - left) < 0.3 and 3 * size < r.y - y < 13 * size
        )
        if not first:
            continue
        letters = [w for w in words if left < w.cx < right and abs(w.cy - y) < 1.2 * size]
        if len(letters) != 1 or not road._NUM.fullmatch(letters[0].text):
            continue
        fig = letters[0]
        if (
            not 0.31 < (y - fig.cy) / fig.height < 0.9
            or abs(fig.cx - (left + right) / 2) > fig.height
        ):
            continue
        components = {
            tuple(q["bbox"])
            for q in existing
            if q["kind"] == "width"
            and q["method"] == "layout"
            and q.get("label_bbox")
            and left < q["bbox"][0] < right
            and y < q["bbox"][1] < first.y
        }
        tag = _one(
            w
            for w in words
            if w.token == "CARRIAGEWAY"
            and left < w.cx < right
            and 1.2 < (y - w.cy) / fig.height < 3
        )
        bridge = _one(
            w
            for w in words
            if w.token == "BRIDGE" and left < w.cx < right and 1.2 < (y - w.cy) / fig.height < 3
        )
        if len(components) < 4 or not bridge or not tag or not _clear(layer, fig, tag):
            continue
        yield road._read(
            layer,
            fig,
            [tag],
            "Overall deck width",
            note,
            rule=Rule(left, right, y),
            context="Full printed width across a break. Do not mirror the components. Verify the limits at both ends.",
        )


def _structures(layer, page, transform, note, kind, existing):
    extra = []
    arrows = list(dimension_lines._rules(page, transform, sections=extra, short_vertical=True))
    rules = _horizontal(arrows, extra)
    if kind == "box":
        yield from _box(layer, note, arrows)
    elif kind == "supports":
        yield from _bearings(layer, note, rules)
    else:
        pairs = list(_row_values(layer, note))
        if len(pairs) > 64:
            return
        if kind == "land":
            yield from _rail_land(pairs, rules)
            yield from _across_break(layer, note, page, transform, rules, existing)
        if kind == "route":
            yield from _route(pairs, rules, existing)
            yield from _road_rows(pairs)


def read(layer, page, transform, note, existing):
    if (
        layer.hidden
        or layer.orientation
        or not note
        or printed._note(layer) != note
        or note.get("method") != "layout"
    ):
        return []
    kind = pattern({w.token for w in layer.words[0]}, note)
    if kind == "lanes":
        candidates = _lanes(layer, note)
    elif kind == "bores":
        candidates = _bores(layer, note)
    elif kind:
        candidates = _structures(layer, page, transform, note, kind, existing)
    else:
        return []
    result = {}
    for item in candidates:
        if not item:
            continue
        x, y, r, b = rect = tuple(item["bbox"])
        near = [
            q
            for q in existing
            if min(q["bbox"][2], r) > max(q["bbox"][0], x)
            and min(q["bbox"][3], b) > max(q["bbox"][1], y)
        ]
        if any(
            q["kind"] != "unassigned"
            or q["bbox"] != item["bbox"]
            or q["value_mm"] != item["value_mm"]
            for q in near
        ):
            continue
        if rect in result or len(result) >= 48:
            return []
        result[rect] = item
    return list(result.values())
