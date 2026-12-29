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

_ANCHOR = re.compile(
    r"\b(?:DIMENSIONS|DIMS|HEADROOM|CLEARANCE|FREEBOARD|SURFACING|PARAPET|SPAN)\b", re.I
)
_UNITS = {"DIMENSIONS", "DIMS"}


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
