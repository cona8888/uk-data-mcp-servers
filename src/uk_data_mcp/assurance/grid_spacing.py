"""Read a broken-font vector drawing through its diagonal dimension ticks.

The drawing may share a tick between adjacent grid bays, omit a repeated
extension, or draw a part in reverse order. Reconstruct the chains from
their common endpoints. No spacing is calculated from the drawing.
"""

from __future__ import annotations

import re
from collections import deque

import pypdfium2 as pdf
from PIL import ImageOps

from . import dimension_lines, dimensions
from .title_block import Word, bbox

_NOTE = (841, 44, 978, 96)


def _geometry(page):
    """Visit one bounded set of direct paths. Skip nested forms and polylines."""
    from .recognition import transform

    w, h = page.get_size()
    bounds, rotation = page.get_bbox(), page.get_rotation()
    recent = deque(maxlen=5)
    rules = []
    ticks = []
    circles = []
    checks = 0
    extra = None
    for i, obj in enumerate(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_PATH], max_depth=1)):
        if i >= 32000 or checks >= 380 or len(circles) > 180:
            return
        n = pdf.raw.FPDFPath_CountSegments(obj)
        if n == 13:
            x, y, r, b = transform(obj.get_bounds(), bounds, rotation)
            if (
                9 < r - x < 16
                and abs((b - y) * h / w - (r - x)) < 0.3
                and all(
                    pdf.raw.FPDFPathSegment_GetType(pdf.raw.FPDFPath_GetPathSegment(obj, k))
                    == pdf.raw.FPDF_SEGMENT_BEZIERTO
                    for k in range(1, 13)
                )
            ):
                circles.append(((x + r) / 2, (y + b) / 2))
        if n != 2:
            recent.clear()
            extra = None
            continue
        recent.append(obj)
        if extra is not None:
            extra.append(obj)
            if len(extra) == 4:
                strokes = [dimension_lines._shape(o, 2, bounds, rotation, transform) for o in extra]
                if strokes[0]:
                    a, t = strokes[0][0]
                    if dimension_lines._tick_cross(strokes, a, t, h / w):
                        ticks.append((a, t))
                extra = None
        if len(recent) != 5:
            continue
        x, y, r, b = transform(recent[0].get_bounds(), bounds, rotation)
        if b - y > 1 or not 18 < r - x < 240:
            continue
        u, t, v, z = transform(recent[1].get_bounds(), bounds, rotation)
        if not (
            0.6 < v - u < 4.5
            and 0.6 < z - t < 5
            and min(abs(x - u), abs(r - u)) < 6
            and abs(y - t) < 4
        ):
            continue
        checks += 1
        parts = [dimension_lines._shape(o, 2, bounds, rotation, transform) for o in recent]
        if not all(parts):
            continue
        (x, y), (r, b) = sorted(parts[0])
        if abs(y - b) > 0.24:
            continue
        a, t = parts[1][0]
        left = abs(a - x) < 4
        if not dimension_lines._tick_cross(parts[1:], x if left else r, y if left else b, h / w):
            continue
        ticks.append((a, t))
        rules.append((x, y, r, b))
        # A free end may have a second tick immediately after the first.
        # Otherwise the adjacent ruled interval supplies the next tick.
        extra = []
    if len(circles) >= 4 and len(rules) >= 3:
        return rules, ticks, circles


def _chains(rules, ticks, circles):
    if len(rules) > 135 or len(ticks) > 200:
        return
    supported = []
    for x, y, r, b in rules:
        ends = []
        for u, v in ((x, y), (r, b)):
            match = {(a, t) for a, t in ticks if abs(u - a) < 3 and abs(t - v) < 0.25}
            if len(match) != 1:
                break
            a, t = match.pop()
            near = [(cx, cy) for cx, cy in circles if abs(cx - a) < 0.5 and 10 < t - cy < 32]
            if len(near) != 1:
                break
            ends.append((a, t, *near[0]))
        if len(ends) == 2 and abs(ends[0][3] - ends[1][3]) < 0.6:
            supported.append(tuple(ends))
    for start, end in supported:
        if any(right == start for _, right in supported):
            continue
        if sum(left == start for left, _ in supported) != 1:
            continue
        chain = [start, end]
        while len(chain) < 24:
            rest = [right for left, right in supported if left == chain[-1]]
            if not rest:
                break
            if len(rest) != 1:
                chain = []
                break
            chain.extend(rest)
        if 4 <= len(chain) <= 22 and max(v[2] - u[2] for u, v in zip(chain, chain[1:])) < 115:
            yield chain


def _note(page, api):
    from .recognition import region, tess_words

    notes = []
    for edge in (4910, 6320):
        words = tess_words(api, region(page, _NOTE, edge), _NOTE)
        candidates = dimensions.unit_notes(words, "ocr")
        if (
            len(candidates) != 1
            or candidates[0]["unit"] != "mm"
            or candidates[0]["confidence"] < 85
        ):
            return
        note = candidates[0]
        if note["raw"].upper() != "ALL DIMENSIONS ARE IN MILLIMETRES.":
            return
        if not {"GENERAL", "SCALE", "FIGURED", "LEVELS"} <= {w.token for w in words}:
            return
        notes.append(note)
    if max(abs(a - b) for a, b in zip(notes[0]["bbox"], notes[1]["bbox"])) < 3:
        return notes[0]


def _read(page, api, box, edge):
    from .recognition import region, tess_words

    x, t, r, b = box
    im = region(page, box, edge)
    dx, dy = 11 * (r - x) / im.width, 11 * (b - t) / im.height
    return tess_words(api, ImageOps.expand(im, 11, 255), (x - dx, t - dy, r + dx, b + dy), 7)


def _figure(page, api, a, b, note):
    x, y = round((a[0] + b[0]) / 2), round((a[1] + b[1]) / 2)
    width = min(14, int((b[0] - a[0]) / 2) - 3)
    if width < 8 or x - width < 0 or y < 10 or x + width > 1000:
        return
    box = (x - width, y - 8, x + width, y - 1)
    readings = []
    for edge in (4910, 6320):
        words = _read(page, api, box, edge)
        if len(words) != 1 or not re.fullmatch(r"[1-9]\d{3,4}", words[0].text):
            return
        v = words[0]
        if (
            v.confidence < 82
            or abs(v.cx - x) > 1.7
            or v.left <= box[0] + 1
            or v.right >= box[2] - 1
        ):
            return
        readings.append(v)
    first, second = readings
    if first.text != second.text or max(abs(u - v) for u, v in zip(bbox(first), bbox(second))) > 1:
        return
    grid = Word("", a[2] - 6, a[3] - 9, b[2] + 6, b[3] + 9)
    if min(grid.left, grid.top) < 0 or max(grid.right, grid.bottom) > 1000:
        return
    item = dimensions._candidate(
        "spacing", "Grid spacing", first, first.text, "mm", "sheet_note", "ocr", note=note, ref=grid
    )
    if item:
        item["confidence"] = min(item["confidence"], second.confidence)
        item["line_bbox"] = [
            round(a[0]),
            round(min(a[1], b[1])),
            round(b[0]),
            round(max(a[1], b[1])),
        ]
        item["context"] = (
            "Adjacent circled grid marks with crossed ticks. Check grid references, view and issue. "
            "No missing interval filled from neighbouring figures."
        )
        return item


def read(page, api):
    """Only for the stacked issue panel and a broken PDF font map."""
    if not 450 <= pdf.raw.FPDFPage_CountObjects(page) <= 32000:
        return
    data = _geometry(page)
    if not data:
        return
    chains = sorted(_chains(*data), key=len, reverse=True)
    if not chains or not (note := _note(page, api)):
        return
    tried = 0
    for chain in chains:
        for a, b in zip(chain, chain[1:]):
            if tried >= dimensions.MAX_PER_PAGE:
                return
            tried += 1
            if candidate := _figure(page, api, a, b, note):
                yield candidate
