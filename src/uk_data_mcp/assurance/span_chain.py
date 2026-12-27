"""Read a chain of explicitly dimensioned bridge spans on a monochrome elevation.

Shaft positions locate the printed figures, never a scale or an inferred
distance. A pier name or abutment has to be read before using it as an end.
"""

from __future__ import annotations

import re

from PIL import Image

from .ruled_scans import Panel, _trim, bands, profile
from .scan_callouts import _INK, _PLAIN, _SHARP, _evidence, _read
from .title_block import join

_METRIC = re.compile(r"[1-9]\d{0,3}\.\d{1,3}m")


def _tip(ink, x, y, direction):
    """A short emerging arrowhead, followed by just the thin ruled line."""
    a, b = (x + 4, x + 17) if direction > 0 else (x - 17, x - 4)
    mass = profile(ink.crop((a, y - 13, b, y + 14)), True)
    if direction < 0:
        mass = mass[::-1]
    return (
        38 <= max(mass) <= 57
        and sum(v >= 28 for v in mass) >= 4
        and min(mass) > 0
        and max(mass[-3:]) <= 19
        and max(mass[4:10]) >= 38
    )


def _rules(ink, stop):
    """Long continuous rules with paired arrows at intervening extensions."""
    width = ink.width
    across = profile(ink)[:stop]
    check = [
        (a, b)
        for a, b in bands(across, 13, 5)
        if b - a <= 36 and a > 200 and max(across[a:b]) >= 17
    ]
    if len(check) > 40:
        return
    for lo, hi in check:
        y = (lo + hi) // 2
        vec = profile(ink.crop((0, y - 14, width, y + 15)), True)
        long = [(a, b) for a, b in bands(vec, 7, 4) if b - a > width / 2]
        if len(long) != 1:
            continue
        left, right = long[0]
        if not 60 < left < right < width - 60:
            continue
        vert = profile(ink.crop((0, y - 51, width, y + 49)), True)
        xs = [
            (a + b) // 2
            for a, b in bands(vert, 113, 2)
            if b - a < 7 and a >= left - 5 and b <= right + 5
        ]
        if not 2 <= len(xs) <= 48 or abs(xs[0] - left) > 3 or abs(xs[-1] - right) > 3:
            continue
        if not (_tip(ink, xs[0], y, 1) and _tip(ink, xs[-1], y, -1)):
            continue
        ends = [x for x in xs[1:-1] if _tip(ink, x, y, 1) and _tip(ink, x, y, -1)]
        if len(ends) <= 30 and all(b - a > 74 for a, b in zip(ends, ends[1:])):
            yield y, xs[0], xs[-1], ends


def _pier(panel, x, y):
    part = panel.image.crop((x - 28, y - 158, x - 2, y - 21)).transpose(Image.Transpose.ROTATE_270)
    box = _trim(part, (0, 0, *part.size))
    if not box or not 29 <= box[2] - box[0] <= 96:
        return
    local = Panel(part, (0, 0, 1000, 1000), panel.ocr)
    rect = (max(0, box[0] - 3), 0, min(part.width, box[2] + 2), part.height)
    names = []
    for style in (_SHARP, _PLAIN, ("original", 2.2, 2.6)):
        ws = _read(local, rect, style)
        if ws:
            label = join(ws, "")
            if label.confidence >= 78 and re.fullmatch(r"PIER[1-9]\d{0,2}", label.text):
                names.append(label.text)
    if len(names) >= 2 and len(set(names)) == 1:
        return int(names[0][4:])


def _abutment(panel, x, y):
    part = panel.image.crop((x - 42, round(y * 0.32), x - 2, round(y * 0.68))).transpose(
        Image.Transpose.ROTATE_270
    )
    for scale in (1.6, 2):
        view = part.resize(tuple(round(d * scale) for d in part.size))
        ws = panel.ocr(view, (0, 0, 1000, 1000))
        if sum(w.token == "ABUTMENT" and w.confidence >= 84 for w in ws) != 1:
            return False
    return True


def _centred(ink, x, y):
    """Recover all strokes, including a thin leading digit, before cropping."""
    left, top = x - 58, y - 34
    area = ink.crop((left, top, left + 116, y + 13))
    mass = profile(area)
    peak = max(range(17, len(mass)), key=lambda n: mass[n])
    if mass[peak] < 180:
        return
    rows = [(i, j) for i, j in bands(mass[: peak - 1], 15, 1) if j - i > 4]
    if not rows:
        return
    start, end = rows[-1]
    if not 8 <= end - start <= 21 or not 1 <= peak - end <= 9:
        return
    projection = profile(area.crop((0, start, 116, end)), True)
    # A distant crossing extension may continue through the search
    # strip. Never trim strokes close to the numeral itself.
    runs = [(a, b) for a, b in bands(projection, 8, 6) if a < 96 and b > 20 or b - a > 2]
    if len(runs) != 1:
        return
    a, b = runs[0]
    if 9 < a < b < 107 and 18 < b - a < 84 and abs((a + b) / 2 - 58) < 7:
        return left + a - 4, top + start - 3, left + b + 4, min(top + peak - 1, top + end + 2)


def _value(panel, ink, axis, lo, hi, whole, candidate):
    box = _centred(ink, round((lo + hi) / 2), axis)
    if not box or box[0] <= lo or box[2] >= hi:
        return
    # One complete decimal and its unit. Do not repair a missing decimal,
    # carry a unit down a row or choose between confident alternatives.
    readings = []
    for style in (_PLAIN, _INK, ("original", 3.4, 2.3), ("sharp", 2.7, 2.35)):
        ws = _read(panel, box, style)
        if not ws:
            continue
        v = join(ws, "")
        if v.confidence >= 70 and not _METRIC.fullmatch(v.text):
            return
        if _METRIC.fullmatch(v.text) and v.confidence >= 70:
            readings.append(v)
    if len(readings) < 3 or len({v.text for v in readings}) != 1:
        return
    fig = max(readings, key=lambda v: v.confidence)
    if fig.confidence < 86:
        return
    kind, title = (
        ("length", "Length between abutments") if whole else ("span", "Span between piers")
    )
    item = candidate(kind, title, fig, fig.text[:-1], "m", "value", "ocr")
    if item:
        return {
            **item,
            "line_bbox": _evidence(panel, (lo - 2, axis - 14, hi + 2, axis + 15)),
            "context": "Printed elevation dimension. Check the support lines and confirm the measurement basis.",
        }


def read(image, overview, ocr, candidate):
    """A sparse elevation above a plan on a legible, high-resolution sheet."""
    if (
        not isinstance(image, Image.Image)
        or image.mode != "L"
        or not (5200 <= image.width <= 6500 and 1.18 < image.width / image.height < 1.96)
    ):
        return
    tokens = {w.token for w in overview if w.confidence >= 66}
    if not {"BRIDGE", "ELEVATION", "PIER", "ABUTMENT", "PLAN"} <= tokens:
        return
    labels = [v for v in overview if v.token == "ELEVATION" and v.confidence >= 80]
    if len(labels) != 1 or not 160 < labels[0].cy < 650:
        return
    ink = image.point(lambda v: 255 if v < 176 else 0)
    rules = list(_rules(ink, int(labels[0].cy * image.height / 1000)))
    panel = Panel(image, (0, 0, 1000, 1000), ocr)
    for y, left, right, ends in rules:
        if not 4 <= len(ends) <= 30 or not 0.14 * image.height < y < 0.50 * image.height:
            continue
        if not _abutment(panel, left, y) or not _abutment(panel, right, y):
            continue
        supports = [(_pier(panel, x, y), x) for x in ends]
        pairs = [
            (a, b) for (i, a), (j, b) in zip(supports, supports[1:]) if i and j and abs(j - i) == 1
        ]
        if len(pairs) < 3:
            return
        for a, b in pairs:
            if item := _value(panel, ink, y, a, b, False, candidate):
                # Include both read support labels, separately from the rule.
                item["label_bbox"] = _evidence(panel, (a - 28, y - 158, b, y - 21))
                yield item
        totals = [
            (v, x, z)
            for v, x, z, inner in rules
            if not inner
            and 45 < v - y < image.height * 0.15
            and abs(x - left) < 4
            and abs(z - right) < 4
        ]
        if len(totals) == 1 and (item := _value(panel, ink, *totals[0], True, candidate)):
            item["label_bbox"] = _evidence(
                panel, (left - 42, round(y * 0.32), right, round(y * 0.68))
            )
            yield item
        return
