"""Transcribe a ruled highway section on a monochrome engineering scan.

A long rule with two tips must sit over a chain of shorter arrowed bays.
Only labelled widths and the independently printed total are retained.
The sum includes the unlabelled edge readings but never supplies a digit.
"""

from __future__ import annotations

import re

from PIL import Image, ImageOps

from . import dimensions as dim
from . import outline_evidence as outline
from .ruled_scans import Panel, bands, profile
from .title_block import bbox, join

_LABEL = (
    r"(?:VERGE|HARDSTRIP|HARDSHOULDER|CENTRALRESERVE|[AMB]\d{1,4}(?:NORTH|SOUTH|EAST|WEST)BOUND)"
)
_WORDS = {
    "HARDSTRIP": "Hard strip",
    "HARDSHOULDER": "Hard shoulder",
    "VERGE": "Verge",
    "CENTRALRESERVE": "Central reserve",
}


def _units(image, api):
    from .recognition import region, tess_words

    box = (834, 22, 994, 136)
    matched = []
    for edge in (5000, 7000):
        words = tess_words(api, region(image, box, edge), box)
        rows = []
        for row in dim._segments(words):
            text = join(row)
            if re.fullmatch(
                r"(?:\d{1,2}\.?\s+)?ALL DIMENSIONS? ARE IN MILLIMETRES UNLESS (?:NOTED|STATED) OTHERWISE\.?",
                text.text,
                re.I,
            ):
                if row[0].token.isdigit():
                    row = row[1:]
                rows.append(join(row))
            elif re.search(r"\b(?:DIMS|DIMENSIONS?)\b", text.text, re.I):
                return
        if len(rows) != 1 or rows[0].confidence < 86:
            return
        matched.append(rows[0])
    first, second = matched
    if first.text.rstrip(".") != second.text.rstrip(".") or abs(first.cy - second.cy) > 2:
        return
    return {
        "raw": first.text,
        "unit": "mm",
        "method": "ocr",
        "confidence": min(v.confidence for v in matched),
        "bbox": bbox(first),
    }


def _rules(ink):
    pitch = ink.height / 70
    rows = [start for start, end in bands(profile(ink), 113) if end == start + 1]
    if not 2 <= len(rows) <= 65:
        return
    for top, lower in zip(rows, rows[1:]):
        if (
            not 0.61 * ink.height < top < 0.91 * ink.height
            or not 0.8 * pitch < lower - top < 1.2 * pitch
        ):
            continue

        def tips(y):
            return [
                (x + u) / 2
                for x, u in bands(profile(ink.crop((0, y - 3, ink.width, y + 3)), True), 123, 1)
                if 0.16 * pitch < u - x < 0.40 * pitch and x > 0.06 * ink.width
            ]

        main = tips(top)
        if len(main) != 2 or main[1] - main[0] < ink.width * 0.44:
            continue
        parts = tips(lower)
        if not 8 <= len(parts) <= 28:
            continue
        if abs(parts[0] - main[0]) > pitch or abs(parts[-1] - main[-1]) > pitch:
            continue
        yield top, lower, parts, main


def _cells(panel, y, pitch, labels=False):
    pad = round(pitch * 0.072)
    offset = round(pitch * 0.51)
    t, b = (y + pad, y + offset) if labels else (y - offset, y - pad)
    ink = panel.image.crop((0, t, panel.image.width, b))
    for x, r in bands(profile(ink, True), 3, round(pitch * (0.34 if labels else 0.14))):
        if not (0.45 * pitch < r - x < pitch * (5.5 if labels else 1.7)):
            continue
        cell = ink.crop((x, 0, r, b - t))
        lines = bands(profile(cell), 20 if labels else 23)
        if len(lines) != 1:
            continue
        a, z = lines[0]
        if not 0.22 * pitch < z - a < 0.39 * pitch:
            continue
        if labels:
            box = (x, t + a, r, t + z)
        else:
            cols = bands(profile(cell.crop((0, a, r - x, z)), True), 2)
            # An extension tick can cross either edge of an end cell.
            # Never remove isolated digits, punctuation or a thin prefix.
            if (
                len(cols) >= 5
                and cols[0] == (0, 1)
                and cols[-1] == (r - x - 1, r - x)
                and all(cell.getpixel((0, j)) for j in range(a))
                and a >= 2
                and z < cell.height
                and cell.getpixel((r - x - 1, z))
                and sum(bool(cell.getpixel((r - x - 1, j))) for j in range(cell.height)) >= 5
            ):
                x += cols[1][0]
                r -= cell.width - cols[-2][1]
                box = (x, t + a, r, t + z)
            else:
                box = (x, t, r, b)
                if not (bb := cell.getbbox()):
                    continue
                box = (x + bb[0], t + bb[1], x + bb[2], t + bb[3])
        bitmap = panel.image.crop(box)
        if 0.21 * pitch <= bitmap.height <= 0.39 * pitch:
            yield (box[0] + box[2]) / 2, (ImageOps.invert(bitmap), panel.box(box))


def _read_num(patch, api):
    first = []
    for words in outline._reads(patch, api):
        if len(words) != 1:
            continue
        w = words[0]
        if w.confidence < 83 or not re.fullmatch(r"[1-9]\d{2,4}", w.text):
            continue
        if first and w.text != first[0].text:
            return
        first.append(w)
        if len(first) == 2:
            return min(first, key=lambda w: w.confidence)


def _chain(panel, top, y, tips, main, api, note):
    pitch = y - top
    centres = [v for v in _cells(panel, top, pitch) if abs(v[0] - sum(main) / 2) < 0.42 * pitch]
    if len(centres) != 1 or not (total := _read_num(centres[0][1], api)):
        return []
    parts = [
        v for v in _cells(panel, y, pitch) if main[0] - 0.4 * pitch < v[0] < main[-1] + 2 * pitch
    ]
    named = list(_cells(panel, y, pitch, True))
    if not 6 <= len(parts) <= 14 or not 2 * len(parts) - 3 <= len(tips) <= 2 * len(parts) + 2:
        return []
    pairs = []
    for x, patch in parts:
        if not (w := _read_num(patch, api)):
            return []
        candidates = [v for j, v in named if abs(x - j) < 0.33 * pitch]
        if not candidates and (x == parts[0][0] or x == parts[-1][0]):
            pairs.append((w, None))
            continue
        if len(candidates) != 1 or not (title := outline._text(candidates[0], api, _LABEL, 78)):
            return []
        pairs.append((w, title))
    # A narrow strip may be dimensioned a row below the rest.
    for left, right in zip(tips, tips[1:]):
        if not 1.4 * pitch < right - left < 4 * pitch or any(left < x < right for x, _ in parts):
            continue
        x = (left + right) / 2
        lo, hi = round(left), round(right)
        centre = y + pitch
        rows = [
            z
            for z in range(centre - 4, centre + 5)
            if len(
                [
                    p
                    for p in bands(panel.image.crop((lo, z, hi, z + 1)).tobytes(), 124, 1)
                    if p[1] - p[0] > 0.6 * (hi - lo)
                ]
            )
            == 1
        ]
        if len(rows) != 1:
            continue
        sub = rows[0]
        figures = [v for j, v in _cells(panel, sub, pitch) if abs(x - j) < 0.22 * pitch]
        titles = [v for j, v in _cells(panel, sub, pitch, True) if abs(x - j) < 0.22 * pitch]
        if len(figures) == len(titles) == 1 and (w := _read_num(figures[0], api)):
            if title := outline._text(titles[0], api, "HARDSTRIP", 82):
                pairs.append((w, title))
    return _widths(pairs, total, note)


def _widths(pairs, total, note):
    if sum(int(w.text) for w, _ in pairs) != int(total.text):
        return []
    captions = [v for _, v in pairs if v]
    if len(captions) < 5 or sum(v.text == "VERGE" for v in captions) < 2:
        return []
    routes = [re.fullmatch(r"([AMB]\d{1,4})(NORTH|SOUTH|EAST|WEST)BOUND", v.text) for v in captions]
    routes = [m for m in routes if m]
    if (
        len(routes) != 2
        or routes[0][1] != routes[1][1]
        or {m[2] for m in routes} not in ({"NORTH", "SOUTH"}, {"EAST", "WEST"})
    ):
        return []
    readings = []
    for num, label in pairs + [(total, None)]:
        if label is None and num != total:
            continue
        name = "Printed section width"
        if label:
            name = _WORDS.get(label.text)
            if not name:
                direction = next(m for m in routes if m[0] == label.text)
                name = f"{direction[1]} {direction[2].lower()}bound"
            name += " width"
        if item := dim._candidate(
            "width",
            name,
            num,
            num.text,
            "mm",
            "sheet_note",
            "ocr",
            ref=label or join(captions),
            note=note,
        ):
            item["context"] = (
                "Printed section widths and edge allowances add to the printed total. Verify the section, limits and general unit note."
            )
            readings.append(item)
    return readings


def read(source, api, hits, note):
    if (
        not isinstance(source, Image.Image)
        or not 3680 <= source.width <= 5600
        or not 0.65 < source.height / source.width < 0.75
        or not any(v["label"] == "Drawing number (two rows of components)" for v in hits or [])
        or note
        and note["unit"] != "mm"
    ):
        return []
    x = round(0.825 * source.width)
    ink = source.crop((0, 0, x, source.height)).convert("L").point(lambda v: 255 if v < 155 else 0)
    pairs = list(_rules(ink))
    if not 1 <= len(pairs) <= 2 or not (checked := _units(source, api)):
        return []
    panel = Panel(ink, (0, 0, 1000 * x / source.width, 1000), None)
    return [item for row in pairs for item in _chain(panel, *row, api, checked)]
