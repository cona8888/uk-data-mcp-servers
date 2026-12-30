"""Read rotated dimension callouts printed as outlines in a PDF section.

Use the invisible index solely to nominate search areas. Independently
locate the note, number, qualifier and dimension line in the rendered ink.
"""

from __future__ import annotations

import math
import re

from . import dimensions as dim
from . import outlined_notes
from .title_block import join

_NUMBER = re.compile(r"[1-9][0-9]{2,4}")
_MAXIMUM = re.compile(r"\(([1-9][0-9]{2,4})")
_ANCHORS = re.compile(r"\b(?:DIMENSIONS|DIMS|[1-9]\d{2,4})\b", re.I)


def areas(text, raw, bounds, rotation, transform):
    """Discard all text. Retain just approximate centres for the two orientations."""
    import pypdfium2 as pdf

    labels, upright = [], []
    for i, match in enumerate(_ANCHORS.finditer(raw)):
        if i >= 280:
            return []
        offset = (match.start() + match.end()) // 2
        angle = math.degrees(pdf.raw.FPDFText_GetCharAngle(text, offset)) + rotation
        if not math.isfinite(angle):
            continue
        if match[0].isalpha() and abs(math.remainder(angle, 360)) <= 2:
            group = labels
        elif match[0].isdigit() and abs(math.remainder(angle + 90, 360)) <= 2:
            group = upright
        else:
            continue
        try:
            x, y, _, _ = transform(text.get_charbox(match.start()), bounds, rotation)
            _, _, r, b = transform(text.get_charbox(match.end() - 1), bounds, rotation)
            if group is upright:
                _, _, _, b = transform(text.get_charbox(match.start()), bounds, rotation)
                _, y, _, _ = transform(text.get_charbox(match.end() - 1), bounds, rotation)
        except pdf.PdfiumError:
            continue
        if not (0 <= x < r <= 1000 and 0 <= y < b <= 1000):
            continue
        if group is upright and not 1.1 < r - x < 5.5:
            continue
        point = (round((x + r) / 2), round((y + b) / 2))
        if not any(outlined_notes._near(point, p, 3) for p in group):
            group.append(point)
    if len(labels) != 1 or not 1 <= len(upright) <= 9:
        return []
    return [labels[0], *upright]


def _tips(img, centre):
    """Find the shaft under a number, ending in a widening wedge at both ends."""
    import numpy as np

    mask = np.array(img) < 186
    h, width = mask.shape
    if not 92 < h < 114 or not 2750 < width < 5990:
        return
    if not 42 <= centre < width - 42:
        return
    matches = []
    # PDF line centres need not coincide exactly with a pixel row.
    for j in range(int(0.47 * h), int(0.65 * h)):
        line = mask[j - 1 : j + 2].any(axis=0)
        left, right = np.flatnonzero(~line[:centre]), np.flatnonzero(~line[centre:])
        if not left.size or not right.size:
            continue
        a, b = int(left[-1]) + 1, centre + int(right[0])
        if not (88 < b - a < 0.79 * width and a + 25 < centre < b - 25):
            continue
        count = mask[j - 7 : j + 8, a:b].sum(axis=0)
        if (count[25:-25] > 3).mean() > 0.16:
            continue
        if all(
            (end[7:21] >= 4).sum() >= 6
            and (end[8:24] >= 5).sum() >= 3
            and (end[3:10] < 4).sum() >= 2
            and (end[22:31] < 4).sum() >= 5
            for end in (count, count[::-1])
        ):
            matches.append((a, b, j))
    if not matches or max(q[0] for q in matches) - min(q[0] for q in matches) > 6:
        return
    if max(q[1] for q in matches) - min(q[1] for q in matches) > 6:
        return
    a, b, j = matches[len(matches) // 2]
    return a * 1000 / width, b * 1000 / width, j * 18 / h


def _line(page, fig):
    from .recognition import _upright

    x = round(fig.cy)
    if not 8 <= x < 988:
        return
    rect = (0, x - 7, 1000, x + 11)
    img = _upright(page, rect, 5980, 270)
    if ends := _tips(img, round(fig.cx * img.width / 1000)):
        a, b, dy = ends
        y = rect[1] + dy
        if 0.55 < (y - fig.cy) / fig.height < 1.65:
            return a, b, y


def _caption(words, x, y):
    numbers = [
        v for v in words if abs(v.cx - x) < 3 and abs(v.cy - y) < 2.4 and _NUMBER.fullmatch(v.text)
    ]
    if len(numbers) != 1:
        return
    number = numbers[0]
    h = number.height
    if not 1.5 < h < 5.5 or (number.confidence or 0) < 76:
        return
    # Ignore only rules and borders. Words with uncertain OCR must
    # never silently convert a qualified figure into an absolute one.
    nearby = [
        v
        for v in words
        if abs(v.cx - number.cx) < 34
        and -h < v.cy - number.cy < 5 * h
        and re.search(r"[A-Za-z0-9+±<>≈≥≤~%−–—-]", v.text)
    ]
    if any(v.confidence is None for v in nearby):
        return
    above = [v for v in nearby if v.cy - number.cy <= -0.7 * h]
    main = sorted((v for v in nearby if abs(v.cy - number.cy) < h * 0.7), key=lambda v: v.cx)
    other = sorted(
        (v for v in nearby if v not in main and v.cy > number.cy),
        key=lambda v: (round((v.cy - number.cy) / h), v.cx),
    )
    # Rulings behind a callout can be returned as low-confidence noise.
    # Only permit that outside a complete, explicitly named pair.
    if main == [number] and len(other) >= 2:
        # A ruled shaft between two verified lines can be segmented as
        # a letter. Never drop a qualifier or a digit from the caption.
        other = [
            v
            for v in other
            if not (
                0.75 < (v.cy - number.cy) / h < 1.25
                and v.confidence < 20
                and v.text.isalpha()
                and len(v.text) <= 2
                and v.height < 0.75 * h
                and v.token not in {"NO", "OR", "TO", "MM", "M", "FT", "CM", "IN"}
            )
        ]
        if (
            [v.text.upper() for v in other[:2]] == ["MINIMUM", "CLEARANCE"]
            and all(v.confidence >= 80 for v in other[:2])
            and abs(join(other[:2]).cx - number.cx) < h * 1.6
            # Dashed centrelines above and below this complete pair can
            # look like low quality text. Reject nearby signs and units.
            and all(
                v.confidence < 20
                and v.text.isalpha()
                and len(v.text) <= 2
                and v.token not in {"OR", "TO", "NO", "FT", "IN", "MM", "CM", "M"}
                for v in above
            )
            and all(
                v.confidence < 35
                and v.cy > other[1].bottom + h
                and (
                    v.text.isalpha()
                    and v.token not in {"OR", "TO", "NO", "FT", "IN", "MM", "CM", "M", "MIN", "MAX"}
                    or v.right - v.left > 18 * h
                    and len(re.findall(r"[-—–]", v.text)) >= 5
                )
                for v in other[2:]
            )
        ):
            return number, join([number, *other[:2]]), "Minimum clearance", None
    if above:
        return
    if main == [number] and not other:
        return number, number, "Vertical dimension", None
    if (
        len(main) != 2
        or main[0] != number
        or main[-1].text.upper() != "SECTION"
        or any(v.confidence < 76 for v in main)
    ):
        return
    at = [
        v
        for v in words
        if number.right < v.cx < main[-1].left
        and abs(v.cy - number.cy) < h
        and v.text == "@"
        and v.confidence >= 75
    ]
    if len(at) != 1:
        return
    maximum = None
    if other:
        if not (
            len(other) == 2
            and _MAXIMUM.fullmatch(other[0].text)
            and other[1].text.upper() in {"MAX.)", "MAX)"}
            and all(v.confidence >= 78 for v in other)
            and abs(other[0].cy - other[1].cy) < h / 2
            and abs(join(other).cx - join(main).cx) < 2 * h
            and int(other[0].text[1:]) >= int(number.text)
        ):
            return
        maximum = (other[0], join(other))
    return number, join([number, at[0], main[-1]]), "Height at section", maximum


def _agreement(a, b):
    if not a or not b or a[2] != b[2] or bool(a[3]) != bool(b[3]):
        return False
    for left, right in zip((*a[:2], *(a[3] or ())), (*b[:2], *(b[3] or ())), strict=True):
        if left.text != right.text or not outlined_notes._near(
            (left.cx, left.cy), (right.cx, right.cy), 2
        ):
            return False
    return max(a[0].confidence, b[0].confidence) >= 87


def _entry(fig, caption, kind, label, note, line):
    from .recognition import _turned_box

    item = dim._candidate(
        kind, label, fig, fig.text.lstrip("("), "mm", "sheet_note", "ocr", note=note, ref=caption
    )
    if item:
        for key in ("bbox", "label_bbox"):
            item[key] = _turned_box(item[key], 270)
        x, r, y = line
        item["line_bbox"] = _turned_box([round(x), round(y - 0.7), round(r), round(y + 0.7)], 270)
        item["rotate_ccw"] = 270
        item["raw"] = caption.text
        item["context"] = (
            f"{label} as printed. Check the endpoints, qualifier and view."
            if kind != "unassigned"
            else "Vertical dimension. Confirm the feature and whether this denotes height, depth or another interval."
        )
        return item


def read(source, api, spots, note, issues):
    from .recognition import _upright, region, tess_words

    (x0, y0), *centres = spots
    box = (max(0, x0 - 37), max(0, y0 - 11), min(1000, x0 + 105), min(1000, y0 + 22))
    agreed = outlined_notes._unit(
        *(tess_words(api, region(source, box, edge), box) for edge in (6450, 8670))
    )
    if not agreed or agreed["unit"] != "mm":
        return
    if note and note["unit"] != agreed["unit"]:
        issues.append("check_dimension_units")
        return
    for x, y in centres:
        u = 1000 - y
        if not 39 <= u <= 961 or not 6 < x < 984:
            continue
        rect = (u - 39, x - 5, u + 39, x + 15)
        a, b = (
            _caption(tess_words(api, _upright(source, rect, edge, 270), rect, mode=6), u, x)
            for edge in (7450, 9130)
        )
        if not _agreement(a, b):
            continue
        fig, ref, label, maximum = min((a, b), key=lambda q: q[1].confidence)
        line = _line(source, fig)
        if not line or abs((line[0] + line[1]) / 2 - ref.cx) > 2 * fig.height:
            continue
        if not (line[0] < ref.left and ref.right < line[1]):
            continue
        kind = {"Height at section": "height", "Minimum clearance": "clearance"}.get(
            label, "unassigned"
        )
        if item := _entry(fig, ref, kind, label, agreed, line):
            yield item
        if maximum and maximum[0].cy > line[2]:
            if item := _entry(*maximum, "height", "Maximum section height", agreed, line):
                yield item
