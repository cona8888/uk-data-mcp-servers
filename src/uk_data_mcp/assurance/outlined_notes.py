"""Check small visible captions on outlined drawings at two render scales.

Use a PDF search layer only to choose crop centres. Never keep a character,
unit, location of a digit or role from the unpainted objects as evidence.
The OCR session and its time limits are shared with the normal page read.
"""

from __future__ import annotations

import math
import re

from . import dimensions as dim
from . import section_callouts as captions
from .title_block import join

_ANCHOR = re.compile(
    r"\b(?:DIMENSIONS|DIMS|HEADROOM|CLEARANCE|FREEBOARD|SURFACING|PARAPET|SPAN)\b", re.I
)
_UNITS = {"DIMENSIONS", "DIMS"}

# A search index can describe a different version. Retain only a handful
# of rectangles. The reader below has no access to any index text.
_LOCAL = re.compile(
    r"(?:^|[\r\n]) *(?:(?P<layer>[1-9]\d{1,2}mm (?:AC\d+|[1-9]F\d|TYPE 1)\b)"
    r"|(?:[1-9]\d?\.\d{1,3}m|(?:[1-9]\d{1,2}mm )?UPSTAND) *(?=[\r\n]|$))",
    re.I,
)


def areas(text, raw, bounds, rotation, transform):
    import pypdfium2 as pdf

    layers, other = [], []
    for i, match in enumerate(_LOCAL.finditer(raw)):
        if i >= 36:
            return []
        start = match.start() + len(match[0]) - len(match[0].lstrip())
        try:
            a, b, r, z = transform(text.get_charbox(start), bounds, rotation)
        except pdf.PdfiumError:
            continue
        angle = pdf.raw.FPDFText_GetCharAngle(text, start)
        if not math.isfinite(angle) or abs(math.remainder(math.degrees(angle) + rotation, 360)) > 2:
            continue
        if not (0 <= a < r <= 1000 and 0 <= b < z <= 1000 and 1 < z - b < 11):
            continue
        group = layers if match["layer"] else other
        group.append((round(a), round((b + z) / 2)))
    rects = []
    for x, y in sorted(layers, key=lambda p: p[1]):
        if any(left + 10 < x < left + 29 and t < y < b - 8 for left, t, _, b in rects):
            continue
        rects.append((max(0, x - 18), max(0, y - 27), min(1000, x + 186), min(1000, y + 103)))
    for x, y in other:
        rects.append((max(0, x - 52), max(0, y - 26), min(1000, x + 80), min(1000, y + 21)))
    return rects[:7]


def _section(words, rect):
    if not 2 <= len(words) <= 130:
        return
    left, t, r, b = rect
    rows = list(dim._segments(words))
    for row in rows:
        ref = join(row)
        if min(ref.left - left, r - ref.right, ref.top - t, b - ref.bottom) < 3:
            continue
        if ref.confidence is None or ref.confidence < 80:
            continue
        fig = row[0]
        if fig.confidence is None or fig.confidence < 88:
            continue
        if any(
            w not in row
            and abs(w.cy - fig.cy) < 0.5 * fig.height
            and ref.left - 12 < w.cx < ref.right + 12
            for w in words
        ):
            continue
        if re.fullmatch(r"[1-9]\d{1,2}mm", fig.text, re.I):
            if len(row) >= 3:
                if any(
                    abs(v.cy - fig.cy) < 2.15 * fig.height
                    and fig.left - 16 < v.cx < ref.right + 16
                    and re.search(
                        r"\b(?:MIN(?:IMUM)?|MAX(?:IMUM)?|VARIABLE|EXCEPT|OR|SUBJECT|APPROX\w*|IF|NOMINAL|CBR|UNLESS|NOT)\b|[±<>~%]",
                        v.text,
                        re.I,
                    )
                    for v in words
                ):
                    continue
                yield from dim._course(row, "ocr", paired=True)
                continue
            if len(row) == 2 and 0 < row[1].left - fig.right < fig.height:
                name = row[1]
            elif len(row) == 1:
                below = [
                    r[0]
                    for r in rows
                    if len(r) == 1
                    and abs(r[0].left - fig.left) <= 2
                    and 0.8 < (r[0].cy - fig.cy) / fig.height < 1.9
                ]
                if len(below) != 1:
                    continue
                name = below[0]
            else:
                continue
            if name.text.lower() != "upstand":
                continue
            kind, label, unit = "height", "Kerb upstand", "mm"
        elif len(row) == 1 and re.fullmatch(r"[1-9]\d?\.\d{1,3}m", fig.text, re.I):
            above = [
                r[0]
                for r in rows
                if len(r) == 1
                and abs(r[0].cx - fig.cx) <= 2
                and 0.8 < (fig.cy - r[0].cy) / fig.height < 2.1
            ]
            if len(above) != 1 or above[0].text.lower() not in {"carriageway", "layby", "footway"}:
                continue
            name = above[0]
            kind, label, unit = "width", name.text.capitalize() + " width", "m"
        else:
            continue
        if name.confidence is None or name.confidence < 85:
            continue
        box = join([name, fig])
        if min(box.left - left, r - box.right, box.top - t, b - box.bottom) < 4 or any(
            w not in (name, fig)
            and box.left - 12 < w.cx < box.right + 12
            and box.top - 8 < w.cy < box.bottom + 8
            and (
                box.top - 2 < w.cy < box.bottom + 2
                or re.search(r"[a-z]{2}|\d{2}|[<>±~%+-]", w.text, re.I)
            )
            for w in words
        ):
            continue
        if item := dim._candidate(
            kind, label, fig, fig.text[: -len(unit)], unit, "value", "ocr", ref=name
        ):
            yield item


def details(source, api, rects):
    from .recognition import region, tess_words

    for rect in rects:
        first = list(_section(tess_words(api, region(source, rect, 5100), rect), rect))
        if not first:
            continue
        second = list(_section(tess_words(api, region(source, rect, 6400), rect), rect))
        for a in first:
            same = [b for b in second if _near(a["bbox"], b["bbox"], 2)]
            if len(same) != 1:
                continue
            b = same[0]
            if all(
                a[k] == b[k] for k in ("kind", "label", "raw", "value_mm", "printed_unit")
            ) and _near(a["label_bbox"], b["label_bbox"], 3):
                yield {**min((a, b), key=lambda item: item["confidence"]), "pass": "detail"}


def locations(text, raw, bounds, rotation, transform):
    import pypdfium2 as pdf

    notes = []
    spots = []
    for i, match in enumerate(_ANCHOR.finditer(raw)):
        if i >= 80:
            return []
        offset = (match.start() + match.end()) // 2
        try:
            a, b, r, z = transform(text.get_charbox(offset), bounds, rotation)
        except pdf.PdfiumError:
            continue
        if not (0 <= a < r <= 1000 and 0 <= b < z <= 1000 and 1 < z - b < 13):
            continue
        angle = pdf.raw.FPDFText_GetCharAngle(text, offset)
        if not math.isfinite(angle) or abs(math.remainder(math.degrees(angle) + rotation, 360)) > 2:
            continue
        x, y = round((a + r) / 2), round((b + z) / 2)
        group = notes if match[0].upper() in _UNITS else spots
        if not any(abs(x - j) < 10 and abs(y - k) < 6 for j, k in group):
            group.append((x, y))
    if not spots or len(notes) > 3:
        return []
    return [(True, *p) for p in notes] + [(False, *p) for p in spots[:10]]


def _near(a, b, margin):
    return max(abs(i - j) for i, j in zip(a, b)) <= margin


def _unit(left, right):
    first, second = (dim.unit_notes(ws, "ocr") for ws in (left, right))
    if len(first) == len(second) == 1:
        a, b = first[0], second[0]
        if a["unit"] == b["unit"] and a["raw"] == b["raw"] and _near(a["bbox"], b["bbox"], 3):
            return min((a, b), key=lambda n: n["confidence"])


def _visible(words, note):
    if not 2 <= len(words) <= 95:
        return
    rows = list(dim._segments(words))
    # Only complete captions with local units and explicit clearance or
    # opening labels can be checked in a small area. Exclude span chains.
    candidates = list(captions._minimums(words, rows, note))
    candidates.extend(captions._specified(rows, words, None))
    for item in candidates:
        if item["kind"] not in {"height", "thickness", "clearance", "span"}:
            continue
        if item.get("confidence") is None or item["confidence"] < 75:
            continue
        yield {**item, "method": "ocr", "pass": "detail"}


def _pair(first, second, note):
    second = list(_visible(second, note))
    for a in _visible(first, note):
        same = [b for b in second if _near(a["bbox"], b["bbox"], 2)]
        if len(same) != 1:
            continue
        b = same[0]
        if (
            max(a["confidence"], b["confidence"]) >= 88
            and all(
                a[k] == b[k] for k in ("label", "raw", "value_mm", "printed_unit", "unit_basis")
            )
            and _near(a["label_bbox"], b["label_bbox"], 3)
        ):
            yield min((a, b), key=lambda item: item["confidence"])


def read(source, api, spots, note, issues):
    from .recognition import region, tess_words

    def check(x, y):
        bounds = (max(0, x - 64), max(0, y - 25), min(1000, x + 109), min(1000, y + 31))
        return [tess_words(api, region(source, bounds, edge), bounds) for edge in (5100, 6900)]

    notes = [_unit(*check(x, y)) for units, x, y in spots if units]
    if note:
        notes.append(note)
    if len({v["unit"] for v in notes if v}) > 1:
        issues.append("check_dimension_units")
        return
    agreed = notes[0] if notes and all(notes) else None
    for units, x, y in spots:
        if units:
            continue
        for item in _pair(*check(x, y), agreed):
            a, b, r, z = item["label_bbox"]
            if a - 4 <= x <= r + 4 and b - 4 <= y <= z + 4:
                yield item
