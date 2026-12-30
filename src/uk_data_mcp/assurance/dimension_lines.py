"""Associate a printed number with a pair of CAD dimension arrows or ticks.

Recognise a ruled line with opposing filled arrows and a printed value.
Geometry is used only for evidence location. No scaling.
"""

from __future__ import annotations

import math
import re
from collections import deque
from ctypes import byref, c_float, c_int

import pypdfium2 as pdf

from .bridge_sections import _clear


def _shape(obj, count, bounds, rotation, transform, *, leader=False):
    """Only two-point lines and filled, straight-sided triangles can participate."""
    fill, stroke = c_int(), c_int()
    if not pdf.raw.FPDFPath_GetDrawMode(obj, byref(fill), byref(stroke)):
        return
    if count == 2 or leader:
        if fill.value or not stroke.value:
            return
    elif not fill.value:
        return
    matrix = obj.get_matrix()
    points = []
    for i in range(count):
        segment = pdf.raw.FPDFPath_GetPathSegment(obj, i)
        expected = pdf.raw.FPDF_SEGMENT_LINETO if i else pdf.raw.FPDF_SEGMENT_MOVETO
        if not segment or pdf.raw.FPDFPathSegment_GetType(segment) != expected:
            return
        a, b = c_float(), c_float()
        if not pdf.raw.FPDFPathSegment_GetPoint(segment, byref(a), byref(b)):
            return
        x, y = matrix.on_point(a.value, b.value)
        u, v, _, _ = transform((x, y, x, y), bounds, rotation)
        if not (0 <= u <= 1000 and 0 <= v <= 1000):
            return
        points.append((u, v))
    if count == 4 and math.dist(points[0], points[-1]) > 0.1:
        return
    return points[:3]


def _arrow(points, direction, aspect):
    """Find the tip and centre of the short edge of a narrow symmetric triangle."""
    if not points or len(points) != 3:
        return
    for i, (x, y) in enumerate(points):
        (a, b), (c, d) = points[i - 2], points[i - 1]
        mid = (a + c) / 2
        length, width = (x - mid) * direction, abs(b - d) * aspect
        if (
            abs(a - c) < 0.16
            and abs(y - (b + d) / 2) < 0.18
            and 0.55 < length < 14
            and 0.12 < width / length < 0.66
        ):
            return mid, x, y, length


def _match(shafts, triangles, aspect):
    """Both arrow bases must meet the shafts. Return endpoints and the intervening text gap."""
    if not all(shafts) or not all(triangles):
        return
    heads = sorted(triangles, key=lambda tri: sum(p[0] for p in tri))
    left = _arrow(heads[0], -1, aspect)
    right = _arrow(heads[1], 1, aspect)
    if not left or not right or abs(left[2] - right[2]) > 0.25:
        return
    if abs(left[3] - right[3]) > 0.14 * left[3]:
        return
    axis = (left[2] + right[2]) / 2
    if any(abs(axis - y) > 0.22 for shaft in shafts for _, y in shaft):
        return
    parts = sorted(sorted(x for x, _ in shaft) for shaft in shafts)
    if abs(parts[0][0] - left[0]) > 0.23 or abs(parts[-1][1] - right[0]) > 0.23:
        return
    if any(b - a < 0.4 for a, b in parts):
        return
    # A crossing dimension can also interrupt this line. Only a gap
    # occupied by a single printed number can support a reading.
    gaps = [(b, c) for (_, b), (c, _) in zip(parts, parts[1:], strict=False)]
    if not all(3 < c - b < 65 for b, c in gaps):
        return
    return left[1], right[1], axis, gaps


def _terminal_arrows(page, transform):
    """Read direct objects at the end of a dense CAD drawing without painting it.

    Some exporters draw the arrowheads, then a single line, directly
    followed by two extensions crossing the tips. Require that exact
    geometry. No form descent, content edit, path expansion or rendering.
    """
    raw = pdf.raw
    size = raw.FPDFPage_CountObjects(page)
    if size < 5:
        return
    frame, rotation = page.get_bbox(), page.get_rotation()
    wide, high = page.get_size()
    sequence = deque(maxlen=5)
    tested = 0
    for index in range(max(0, size - 8_000), size):
        obj = raw.FPDFPage_GetObject(page, index)
        if not obj or raw.FPDFPageObj_GetType(obj) != raw.FPDF_PAGEOBJ_PATH:
            sequence.clear()
            continue
        count = raw.FPDFPath_CountSegments(obj)
        sequence.append((obj, count))
        if len(sequence) != 5 or tuple(n for _, n in sequence) != (3, 3, 2, 2, 2):
            continue
        if tested >= 160:
            return
        tested += 1
        paths = [
            _shape(pdf.PdfObject(path, page=page, pdf=page.pdf), n, frame, rotation, transform)
            for path, n in sequence
        ]
        if not all(paths):
            continue
        data = _match([paths[2]], paths[:2], high / wide)
        if not data:
            continue
        lo, hi, axis, _ = data
        extensions = sorted(paths[3:], key=lambda line: line[0][0])
        if hi - lo < 14 or not all(
            max(abs(x - end), abs(u - end)) <= 0.18 and min(y, v) + 0.4 < axis < max(y, v) - 0.4
            for end, ((x, y), (u, v)) in zip((lo, hi), extensions, strict=True)
        ):
            continue
        yield lo, hi, axis


def dense_callouts(page, words, note, existing, candidate, transform, *, painted=False):
    """Read figures over CAD arrows. Distinguish pages where rendering is withheld."""
    if not note or note["unit"] != "mm" or note["method"] != "layout" or len(words) > 4000:
        return
    tokens = {w.token for w in words}
    if not (
        tokens & {"BRIDGE", "VIADUCT", "FOOTBRIDGE", "UNDERBRIDGE", "OVERBRIDGE", "CULVERT"}
        and tokens & {"ELEVATION", "SECTION", "PLAN", "SPAN"}
    ):
        return
    numbers = [w for w in words if re.fullmatch(r"[1-9]\d{2,5}", w.text) and 2 < w.height < 12]
    if not 1 <= len(numbers) <= 250:
        return
    occupied = [it["bbox"] for it in existing]
    rules = list(_terminal_arrows(page, transform))
    # On crowded sheets preserve the longest rules across views before
    # filling the page allowance with repeated small subdivisions. The
    # length only controls review order. Never scale a value from geometry.
    for lo, hi, axis in sorted(rules, key=lambda rule: rule[0] - rule[1]):
        found = [
            w
            for w in numbers
            if lo < w.left < w.right < hi
            and abs(w.cx - (lo + hi) / 2) < 0.42 * w.height
            and 0.62 * w.height < axis - w.cy < 1.17 * w.height
        ]
        if len(found) != 1:
            continue
        fig = found[0]
        if (
            not _clear(fig, words)
            or any(x - 1 < fig.cx < r + 1 and t - 1 < fig.cy < b + 1 for x, t, r, b in occupied)
            or any(
                w is not fig
                and abs(w.cy - fig.cy) < 0.64 * fig.height
                and max(fig.left - w.right, w.left - fig.right) < 1.75 * fig.height
                for w in words
            )
        ):
            continue
        item = candidate(
            "unassigned",
            "Printed dimension",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
        )
        if item:
            occupied.append(item["bbox"])
            yield {
                **item,
                "line_bbox": [
                    round(lo),
                    max(0, round(axis - 0.6)),
                    round(hi),
                    min(1000, round(axis + 0.6)),
                ],
                "context": (
                    "Printed figure above paired arrows with extension lines. Confirm the endpoints."
                    if painted
                    else "Embedded PDF text and dimension arrows. Page not rendered. Verify visibility on the original."
                ),
            }


def _tick_cross(strokes, expected, axis, aspect):
    """Two halves of a diagonal tick meet a two-part vertical extension."""
    if not all(strokes):
        return
    (x, y), _ = strokes[0]
    if abs(expected - x) > 4 or abs(y - axis) > 0.13:
        return
    for start, _ in strokes:
        if math.dist(start, (x, y)) > 0.11:
            return
    (a, b), (c, d), (e, f), (g, h) = [line[1] for line in strokes]
    if (
        abs(e - x) > 0.1
        or abs(g - x) > 0.1
        or (f - y) * (h - y) >= 0
        or not (0.35 < abs(f - h) * aspect < 6)
        or (a - x) * (c - x) >= 0
        or abs(a + c - 2 * x) > 0.17
        or abs(b + d - 2 * y) > 0.18
        or not 0.4 < abs(a - x) < 3.1
        or not 0.74 < abs((b - y) * aspect / (a - x)) < 1.35
    ):
        return
    return x, (a - x, b - y)


def _ticks(lines, aspect):
    """Require symmetrical ends of a single ruled, tick-marked dimension."""
    if len(lines) != 9 or not lines[0]:
        return
    (left, axis), (right, base) = sorted(lines[0])
    if abs(axis - base) > 0.12 or right - left < 12:
        return
    lhs = _tick_cross(lines[1:5], left, axis, aspect)
    rhs = _tick_cross(lines[5:], right, axis, aspect)
    if not lhs or not rhs or math.dist(lhs[1], rhs[1]) > 0.16:
        return
    x, y = lhs[0], rhs[0]
    if left <= x < y <= right and abs(x - left - (right - y)) < 0.2:
        return x, y, axis, []


def _extended(shapes, aspect):
    """A short vertical dimension can carry its caption on an extension."""
    leader = shapes[-3]
    if not (shapes[-4] and len(shapes[-4]) == len(leader) == 2):
        return
    rule = _match([shapes[-4]], shapes[-2:], aspect)
    if not rule:
        return
    lo, hi, x, _ = rule
    (start, a), (stop, b) = sorted(leader)
    if (
        abs(stop - lo) < 0.22
        and 12 < lo - start < 64
        and max(abs(a - x), abs(b - x)) < 0.22
        and 14 < hi - lo < 95
    ):
        return (start, lo, hi, x)


def _return_stroke(queue, bounds, rotation, transform, aspect, heads=None):
    """Resolve a short horizontal segment drawn twice in opposite directions.

    A mask shields the number, with a separate leader to the midpoint.
    When present, both outside arrowheads must meet the same endpoints.
    """
    from .section_chains import Rule

    shaft, mask, leader = queue[-1], queue[-2], queue[-3]
    if shaft[1] != 3 or mask[1] != 8 or leader[1] not in (2, 3):
        return
    axis = _shape(*shaft, bounds, rotation, transform, leader=True)
    if not axis or math.dist(axis[0], axis[2]) > 0.12 or abs(axis[0][1] - axis[1][1]) > 0.12:
        return
    a, b = sorted([axis[0][0], axis[1][0]])
    y = axis[0][1]
    if not 1.5 < b - a < 24 or not 2 < y < 998:
        return
    if heads is not None:
        if not all(heads):
            return
        h1, h2 = sorted(heads, key=lambda v: sum(p[0] for p in v))
        left, right = _arrow(h1, 1, aspect), _arrow(h2, -1, aspect)
        if not (
            left
            and right
            and abs(left[1] - a) < 0.2
            and abs(right[1] - b) < 0.2
            and abs(left[2] - y) < 0.18
            and abs(right[2] - y) < 0.18
        ):
            return
    else:
        # A cramped annotation can omit both heads. Verify a pair of
        # perpendicular witness lines bracketing the short segment.
        if len(queue) < 5 or any(q[1] != 2 for q in queue[-5:-3]):
            return
        sides = [_shape(*q, bounds, rotation, transform) for q in queue[-5:-3]]
        if not all(sides):
            return
        for pair, x in zip(sorted(sides, key=lambda z: z[0][0]), (a, b)):
            top, base = sorted(v for u, v in pair)
            if not (all(abs(u - x) < 0.18 for u, v in pair) and top < y < base and base - top > 4):
                return
    callout = _shape(*leader, bounds, rotation, transform, leader=True)
    if not callout:
        return
    if len(callout) == 3:
        (x, t), (u, v), (r, z) = callout
        if not (
            abs(t - y) < 0.2
            and abs(x - (a + b) / 2) < 0.3
            and abs(x - u) < 0.5 * abs(t - v)
            and 2 < abs(t - v) < 36
            and abs(z - v) < 0.14
        ):
            return
    elif heads:
        (r, z), (u, v) = sorted(callout, key=lambda q: abs(q[0] - (a + b) / 2), reverse=True)
        if min(abs(u - a), abs(u - b)) > 0.18 or abs(z - y) > 0.18 or abs(v - y) > 0.18:
            return
    else:
        return
    lo, hi = sorted((u, r))
    x, t, right, base = transform(mask[0].get_bounds(), bounds, rotation)
    if not (
        2 < hi - lo < 46
        and 2 < right - x < 35
        and 2 < base - t < 15
        and lo - 0.5 < x < right < hi + 0.5
        and 0 <= v - base < 3
    ):
        return
    return Rule(a, b, y, (lo, hi, v))


def _section_pair(queue, bounds, rotation, transform, aspect, heads):
    """An ink leader or small text mask can be painted before a pair of arrowheads."""
    from .section_chains import Rule

    if not all(heads):
        return
    if len(queue) >= 5 and queue[-3][1] == 3 and queue[-4][1] == 8:
        if rule := _return_stroke(list(queue)[:-2], bounds, rotation, transform, aspect, heads):
            return rule
    front, back = sorted(heads, key=lambda a: sum(p[0] for p in a))
    leader = None
    index = -3
    mask = None
    while queue[index][1] in (3, 8) and len(queue) + index > 0:
        if queue[index][1] == 8 and not mask:
            x, y, b, t = transform(queue[index][0].get_bounds(), bounds, rotation)
            if b - x > 42 or t - y > 18 or abs(y - front[0][1]) > 41:
                return
            mask = (x, b)
        elif queue[index][1] == 3 and not leader:
            leader = _shape(*queue[index], bounds, rotation, transform, leader=True)
            if not leader:
                return
        else:
            return
        index -= 1
    if queue[index][1] != 2:
        return
    shaft = _shape(*queue[index], bounds, rotation, transform)
    if not shaft:
        return
    normal = _match([shaft], heads, aspect)
    if not normal and index == -3 and len(queue) >= 4 and queue[-4][1] == 2:
        # A short, unbroken dimension with a separate extension behind
        # its first head for the printed number.
        inner = _shape(*queue[-4], bounds, rotation, transform)
        match = _match([inner], heads, aspect)
        if match:
            a, b, y, _ = match
            lo, hi = sorted(t for t, v in shaft)
            if (
                all(abs(v - y) < 0.18 for t, v in shaft)
                and 4 < hi - lo < 36
                and min(abs(hi - a), abs(lo - b)) < 0.18
            ):
                return Rule(a, b, y, (lo, hi, y))
    if normal:
        a, b, y, _ = normal
    else:
        # For small widths the arrowheads can sit *outside* the dimension.
        # Require a line joining the tips as well as both external tails.
        left, right = _arrow(front, 1, aspect), _arrow(back, -1, aspect)
        if not left or not right or len(queue) + index < 2:
            return
        a, b, y = left[1], right[1], left[2]
        if (
            abs(y - right[2]) > 0.16
            or abs(left[3] - right[3]) > 0.15 * left[3]
            or not 1.5 < b - a < 45
            or any(abs(t - y) > 0.15 for x, t in shaft)
            or any(abs(x - c) > 0.18 for (x, _), c in zip(sorted(shaft), (a, b)))
        ):
            return
        # Some exports place the leader immediately before the joining line.
        if not leader and queue[index - 1][1] == 3:
            leader = _shape(*queue[index - 1], bounds, rotation, transform, leader=True)
            if not leader:
                return
        edges = [pair for pair in list(queue)[0 : len(queue) + index] if pair[1] == 2]
        if len(edges) < 2:
            return
        strokes = [_shape(*pair, bounds, rotation, transform) for pair in edges[-2:]]
        if not all(strokes) or any(abs(t - y) > 0.18 for s in strokes for _, t in s):
            return
        first, last = sorted(sorted(x for x, _ in q) for q in strokes)
        if abs(first[-1] - left[0]) > 0.20 or abs(last[0] - right[0]) > 0.20:
            return
        if first[-1] - first[0] > 2 * left[3] or last[1] - last[0] > 2 * right[3]:
            leader = tuple(first if first[-1] - first[0] > last[1] - last[0] else last) + (y,)
    if isinstance(leader, list):
        (x, t), (u, v), (r, bottom) = leader
        if (
            abs(t - y) > 0.25
            or abs(x - (a + b) / 2) > 1
            or abs(u - x) > max(1, 0.35 * abs(v - y))
            or abs(bottom - v) > 0.15
            or not 2 < abs(v - y) < 42
            or not 1 < abs(u - r) < 44
            or abs(u - x) > 1
            and not (mask and min(u, r) - 0.5 < min(mask) < max(mask) < max(u, r) + 0.5)
        ):
            return
        leader = (min(u, r), max(u, r), v)
    if mask and not (
        min(mask) <= b + 2
        and max(mask) >= a - 2
        or leader
        and min(mask) <= leader[1] + 2
        and max(mask) >= leader[0] - 2
    ):
        return
    if 0 < a < b < 1000 and 1 < y < 999:
        return Rule(a, b, y, leader)


def _outside_heads(shapes, aspect):
    """Short shaft with an inward arrow and an extension beyond each end."""
    if len(shapes) != 5 or not all(shapes) or any(len(q) != 2 for q in shapes[:3]):
        return
    front, back = sorted(shapes[-2:], key=lambda q: sum(p[0] for p in q))
    left, right = _arrow(front, 1, aspect), _arrow(back, -1, aspect)
    if not left or not right or abs(left[2] - right[2]) > 0.16:
        return
    lo, hi, axis = left[1], right[1], left[2]
    if not 1.5 < hi - lo < 45 or abs(left[3] - right[3]) > 0.15 * left[3]:
        return
    if any(abs(y - axis) > 0.15 for pair in shapes[:3] for _, y in pair):
        return
    a, b = sorted(x for x, _ in shapes[2])
    first, last = sorted(sorted(x for x, _ in pair) for pair in shapes[:2])
    if (
        abs(a - lo) <= 0.18
        and abs(b - hi) <= 0.18
        and abs(first[1] - left[0]) <= 0.2
        and abs(last[0] - right[0]) <= 0.2
        and all(0.5 < end - start <= 2 * left[3] for start, end in (first, last))
    ):
        return lo, hi, axis, []


def _rules(
    page,
    transform,
    ticks=False,
    extended=None,
    sections=None,
    *,
    horizontal_only=False,
    bedding=None,
    short_vertical=False,
):
    # Read a short sequence in PDF paint order, using only direct page
    # objects. Nested forms have additional transforms. The cheap segment
    # count avoids traversing a map's complete path geometry in Python.
    bounds, rotation = page.get_bbox(), page.get_rotation()
    wide, high = page.get_size()
    queue = deque(maxlen=9 if ticks else (7 if sections is not None or bedding is not None else 5))
    tick_checks = 0
    probes = 0
    examined = candidates = 0
    for index, obj in enumerate(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_PATH], max_depth=1)):
        if index >= (115_000 if ticks else 90_000) or examined >= 4_000 or candidates >= 380:
            return
        queue.append((obj, pdf.raw.FPDFPath_CountSegments(obj)))
        if (
            bedding is not None
            and len(queue) >= 6
            and len(bedding) < 60
            and tuple(q[1] for q in list(queue)[-6:]) == (2, 2, 2, 3, 4, 4)
            and probes < 6000
        ):
            from .drainage_arrows import side_leader

            probes += 1
            paths = [
                _shape(o, n, bounds, rotation, transform, leader=n == 3)
                for o, n in list(queue)[-6:]
            ]
            if item := side_leader(paths, high / wide, _arrow):
                bedding.append(item)
        if (
            horizontal_only
            and sections is not None
            and len(queue) >= 5
            and queue[-1][1] == 3
            and queue[-2][1] == 8
            and queue[-3][1] == 3
            and len(sections) < 200
            and probes < 6000
        ):
            probes += 1
            if rule := _return_stroke(list(queue), bounds, rotation, transform, high / wide):
                sections.append(rule)
        if ticks and len(queue) == 9 and tick_checks < 300 and all(n == 2 for _, n in queue):
            # Test only long, nearly horizontal paths followed by much
            # shorter paths. Sloping or interrupted strokes are excluded.
            x, y, u, v = transform(queue[0][0].get_bounds(), bounds, rotation)
            if u - x > 12 and v - y < 2:
                a, t, b, z = transform(queue[1][0].get_bounds(), bounds, rotation)
                if b - a > 6 or z - t > 9 or z - t < 0.4 or abs((a + b) / 2 - x) > 5:
                    continue
                tick_checks += 1
                segments = [_shape(o, 2, bounds, rotation, transform) for o, _ in queue]
                if edges := _ticks(segments, high / wide):
                    yield False, edges
        if (
            sections is not None
            and len(queue) >= 4
            and queue[-2][1] in (3, 4)
            and queue[-1][1] in (3, 4)
            and queue[-3][1] in (2, 3, 8)
            and len(sections) < 200
            and probes < 6000
        ):
            if horizontal_only:
                # Eliminate long hatching and dots before walking their
                # paths. Reserve the probe budget for possible arrowheads.
                x, t, u, b = transform(obj.get_bounds(), bounds, rotation)
                if not (
                    0.5 < u - x < 16 and 0 < b - t < 15 and (b - t) * high / wide < 0.95 * (u - x)
                ):
                    continue
            probes += 1
            last = _shape(*queue[-1], bounds, rotation, transform)
            if last and (_arrow(last, 1, high / wide) or _arrow(last, -1, high / wide)):
                heads = [_shape(*queue[-2], bounds, rotation, transform), last]
                if check := _section_pair(queue, bounds, rotation, transform, high / wide, heads):
                    sections.append(check)
        # Decimal cross-sections need only the horizontal pairs above.
        if horizontal_only:
            continue
        if (
            len(queue) < 3
            or queue[-3][1] != 2
            or queue[-2][1] not in (3, 4)
            or queue[-1][1] not in (3, 4)
        ):
            continue
        examined += 1
        # Most matching object sequences in maps are hatching or symbols.
        # Reject those before decoding all the other path coordinates.
        last = _shape(*queue[-1], bounds, rotation, transform)
        if not last:
            continue
        if not (_arrow(last, 1, high / wide) or _arrow(last, -1, high / wide)):
            swapped = [(y, x) for x, y in last]
            if not (_arrow(swapped, 1, wide / high) or _arrow(swapped, -1, wide / high)):
                continue
        candidates += 1
        shapes = [
            _shape(path, n, bounds, rotation, transform) if 2 <= n <= 4 else None
            for path, n in list(queue)[-5:-1]
        ] + [last]
        if not all(shapes[-3:]):
            continue
        for vertical in (False, True):
            if vertical:
                shapes = [[(y, x) for x, y in obj] if obj else None for obj in shapes]
            data = None
            for size in range(len(shapes), 2, -1):
                shafts = shapes[-size:-2]
                if not all(part and len(part) == 2 for part in shafts):
                    continue
                data = _match(shafts, shapes[-2:], wide / high if vertical else high / wide)
                if data:
                    break
            if not data and vertical and short_vertical:
                data = _outside_heads(shapes, wide / high)
            if data:
                yield vertical, data
                break
            if vertical and extended is not None and (ext := _extended(shapes, wide / high)):
                extended.append(ext)


def framed_sections(page, words, note, transform, vertical_text, *, arrows=None):
    """Locate printed dimensions using only direct paths and positioned glyphs."""
    if len(words) > 2600 or note["unit"] != "mm" or note["method"] != "layout":
        return
    tokens = {w.token for w in words}
    if not (
        {"FOOTBRIDGE", "TRUSS", "SECTION", "PLAN"} <= tokens
        or {"GANTRY", "LEG", "ELEVATION"} <= tokens
        or {"CLEARANCE", "ENVELOPE", "ELEVATION", "SPAN"} <= tokens
        or {"HEADROOM", "ENVELOPE", "ELEVATION", "SPAN"} <= tokens
    ):
        return
    from .frame_dimensions import read

    yield from read(
        words,
        vertical_text or {},
        note,
        tokens,
        list(_rules(page, transform)) if arrows is None else arrows,
    )


def road_chains(page, words, note, transform):
    from .section_chains import road, road_sheet

    if road_sheet(words, {v.token for v in words}):
        extra = []
        arrows = list(_rules(page, transform, sections=extra, horizontal_only=True))
        yield from road(words, note, arrows, extra)


def interrupted(page, words, note, existing, candidate, transform, oblique=(), vertical_text=None):
    if not note or note["method"] != "layout" or len(words) > 4000:
        return
    tokens = {w.token for w in words}
    if note["unit"] == "m":
        yield from road_chains(page, words, note, transform)
        return
    if note["unit"] != "mm":
        return
    if (
        len(words) <= 1800
        and "SECTION" in tokens
        and ({"GULLY", "GRATING", "KERB"} <= tokens or {"BEDDING", "TRENCH", "TYPE"} <= tokens)
    ):
        from .drainage_arrows import drainage

        bedding = []
        rules = list(_rules(page, transform, bedding=bedding))
        yield from drainage(
            words, note, rules, bedding, tokens, page.get_height() / page.get_width()
        )
    if not (
        tokens
        & {
            "CULVERT",
            "BRIDGE",
            "SLUICE",
            "UNDERPASS",
            "VIADUCT",
            "FOOTBRIDGE",
            "OVERBRIDGE",
            "UNDERBRIDGE",
            "GANTRY",
        }
        and tokens & {"ELEVATION", "SECTION", "PLAN", "SPAN"}
    ):
        return
    culvert = {"CULVERT", "BOX", "SECTION"} <= tokens
    numbers = [
        v
        for v in words
        if re.fullmatch("[1-9][0-9]{2,5}", v.text) and 2 <= v.height <= (17 if culvert else 14)
    ]
    elevation = {"ELEVATION", "PIER"} <= tokens and any(
        re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{1,3})?m", w.text) for w in words
    )
    if not (1 <= len(numbers) <= 250 or elevation):
        return
    seen = [v["bbox"] for v in existing]
    leaders = [] if {"ELEVATION", "PIER", "VIADUCT", "MAINLINE"} <= tokens else None
    sections = [] if (len(words) <= 2600 and "CARRIAGEWAY" in tokens) else None
    arrows = list(
        _rules(
            page,
            transform,
            extended=leaders,
            sections=sections,
            ticks="PARAPET" in tokens
            and bool(tokens & {"BRIDGE", "FOOTBRIDGE", "OVERBRIDGE", "UNDERBRIDGE"}),
        )
    )
    yield from framed_sections(page, words, note, transform, vertical_text, arrows=arrows)
    if vertical_text and "PARAPET" in tokens:
        from .structure_sizes import vertical_limits

        yield from vertical_limits(words, vertical_text.get(270, ()), note, arrows, tokens)
    if len(words) <= 2600 and tokens & {"CARRIAGEWAY", "SPAN", "GIRDER"}:
        from .section_chains import bridge

        yield from bridge(words, note, arrows, tokens, sections or ())
    if leaders and vertical_text:
        from .frame_dimensions import rail_minimum

        yield from rail_minimum(words, vertical_text.get(270, ()), note, leaders)
    if "GANTRY" in tokens and not tokens & {
        "BRIDGE",
        "OVERBRIDGE",
        "UNDERBRIDGE",
        "FOOTBRIDGE",
        "VIADUCT",
        "SLUICE",
        "UNDERPASS",
        "CULVERT",
    }:
        return
    if elevation:
        from .bridge_elevations import metric

        yield from metric(words, arrows, candidate)
    if culvert:
        from .culvert_section import openings

        for item in openings(words, numbers, arrows, oblique, note, candidate):
            seen.append(item["bbox"])
            yield item
    if not 1 <= len(numbers) <= 250:
        return
    for vertical, (lo, hi, axis, gaps) in arrows:
        matches = []
        for word in numbers:
            across, along = (word.cx, word.cy) if vertical else (word.cy, word.cx)
            span = word.height if vertical else word.right - word.left
            if not (along - span / 2 > lo and along + span / 2 < hi):
                continue
            if (
                gaps
                and abs(axis - across) < 0.31 * word.height
                and any(
                    abs(along - (start + end) / 2) < 0.24 * word.height
                    and 0.7 * span < end - start < 2.4 * span
                    for start, end in gaps
                )
            ):
                matches.append(word)
            elif (
                not gaps
                and not vertical
                and (0.34 if culvert else 0.48) * word.height < axis - across < 0.88 * word.height
                and abs(along - (lo + hi) / 2) < min(1.1 * word.height, 0.12 * (hi - lo))
            ):
                matches.append(word)
        if len(matches) != 1:
            continue
        fig = matches[0]
        if any(x - 1 <= fig.cx <= r + 1 and t - 1 <= fig.cy <= b + 1 for x, t, r, b in seen):
            continue
        if not _clear(fig, words) or any(
            v is not fig
            and abs(v.cy - fig.cy) < 0.54 * fig.height
            and max(v.left - fig.right, fig.left - v.right) < 1.05 * fig.height
            for v in words
        ):
            continue
        item = candidate(
            "unassigned",
            "Vertical dimension" if vertical else "Horizontal dimension",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
        )
        if item:
            a = max(0, axis - 0.6)
            b = min(1000, axis + 0.6)
            line = (a, lo, b, hi) if vertical else (lo, a, hi, b)
            seen.append(item["bbox"])
            yield {
                **item,
                "line_bbox": [round(v) for v in line],
                "context": "Printed beside a dimension line. Verify the endpoints and measurement basis.",
            }
