"""Separate printed labels on a junction section with two flanking roads.

The arrow can include structures outside the carriageways. Component
figures are individual observations. They do not form a dimensional chain.
"""

from __future__ import annotations

import re

from PIL import ImageFilter, ImageOps

from ._open_sections import _check, _consensus, _decimal, _ends, _padded, _rows
from ._width_cells import _figure
from .assurance.ruled_scans import bands, profile
from .assurance.title_block import Word
from .bridge_check.linework import ink, page_box


def _head(image, pos, y, direction):
    # A broad, low-resolution arrow with a distinct head, tip and shaft.
    patch = ink(image.crop((pos - 90, y - 20, pos + 91, y + 26)))
    values = [round(t * 46 / 255) for t in profile(patch, True)]
    wing = [values[90 + direction * i] for i in range(10, 86)]
    tip, body, shaft = wing[:10], wing[24:40], wing[-16:]
    return (
        1 <= min(shaft) <= max(shaft) <= 7
        and min(tip) >= max(shaft)
        and min(body) > max(tip) + 3
        and 11 <= max(body) <= 27
        and min(wing) >= min(shaft)
        and max(wing) <= max(body) + 6
    )


def _spacing(pic, dot):
    """Separate an actual low mark touching a digit. Do not draw or replace ink."""
    left, _ = dot
    cols = profile(ink(pic), True)
    prior = max((i for i, c in enumerate(cols[:left]) if c), default=-1)
    extra = max(0, round(pic.height * 0.12) - (left - prior - 1))
    if not extra or prior < 0:
        return pic
    expanded = ImageOps.expand(pic, (0, 0, extra, 0), 255)
    expanded.paste(255, (left, 0, expanded.width, pic.height))
    expanded.paste(pic.crop((left, 0, pic.width, pic.height)), (left + extra, 0))
    return expanded


def _readings(panel, pic, settings, pad):
    from PIL import Image

    base = ImageOps.expand(pic, pad, 255)
    for factor, sigma, level in settings:
        patch = base.filter(ImageFilter.GaussianBlur(sigma))
        if factor != 1:
            size = tuple(round(d * factor) for d in patch.size)
            patch = patch.resize(size, Image.Resampling.LANCZOS)
        if level:
            patch = patch.point(lambda n, level=level: 0 if n < level else 255)
        yield panel.ocr(patch, (0, 0, *patch.size), 7)


def _small_print(panel, box, overall=False):
    x, t, r, b = box
    pic = panel.image.crop(box)
    if not (17 <= pic.height <= 48 and 40 <= pic.width <= 240):
        return
    if not overall:
        dot = _decimal(pic)
        if not dot:
            return
        pic = _spacing(pic, dot)
    # Upsampling can turn an isolated dot into part of the leading digit.
    # Keep the original crop as evidence and require agreement across scales.
    variants = (
        (1, 1.3, None),
        (1, 1.75, None),
        (1, 1.4, 190),
        (0.8, 1.45, None),
        (1.25, 1.55, None),
    )
    reads = list(_readings(panel, pic, variants, 12))
    if overall:
        if not all(
            len(line) == 1
            and (line[0].confidence or 0) >= 85
            and re.fullmatch(r"[1-9][0-9](?:\.[0-9]{1,2})?m", line[0].text)
            and line[0].text == reads[0][0].text
            for line in reads
        ):
            return
        word = reads[0][0]
    else:
        if all(not any((w.confidence or 0) >= 75 for w in line) for line in reads):
            reads.extend(
                _readings(panel, pic, ((0.65, 1.46, None), (0.75, 1.5, 180), (0.6, 1.48, 192)), 11)
            )
        if not (word := _consensus(reads)):
            return
    # Preserve the exact ink extent before spacing and resampling.
    found = Word(word.text, x, t, r, b, word.confidence)
    return _figure(
        panel.image, found, "Overall width" if overall else "Section width", _padded(box, 7)
    )


def _platforms(lines, outer):
    """Look for two horizontal edges per level on each side of the section."""
    y, x, r = outer
    w = r - x
    centre = x + r
    decks = []
    for i, (t, a, b) in enumerate(lines):
        if not (y - 950 < t < y - 120 and x + 20 < a < b <= r and b - a >= 0.12 * w):
            continue
        for z, c, d in lines[i + 1 : i + 12]:
            if z - t > 62:
                break
            if z - t < 16 or abs(a - c) > 110 or abs(b - d) > 110:
                continue
            # Some kerbs share an edge with one of the two horizontal rules.
            decks.append((t, min(a, c), max(b, d), a, b))
    if len(decks) != 3:
        return
    left, main, right = sorted(decks, key=lambda deck: deck[1])
    left, main, right = (left[0], *left[3:]), main[:3], (right[0], *right[3:])
    if not (
        abs(left[0] - right[0]) <= 15
        and 110 <= left[0] - main[0] <= 540
        and abs(left[1] + right[2] - centre) <= 120
        and abs(left[2] + right[1] - centre) <= 120
        and abs(main[1] + main[2] - centre) <= 50
        and abs(main[1] - left[2]) < 100
        and abs(main[2] - right[1]) < 100
    ):
        return
    return left, main, right


def _slots(image, edges, level):
    y, a, b = level
    raw = [(x, t, z) for x, t, z in edges if a - 5 <= x <= b + 5 and t <= y - 74 and z >= y - 21]
    if not 4 <= len(raw) <= 18:
        return
    # Drop narrow wall details at the outer ends only.
    while len(raw) > 3 and raw[-1][0] - raw[-2][0] < 50:
        raw.pop()
    while len(raw) > 3 and raw[1][0] - raw[0][0] < 50:
        raw.pop(0)
    if raw[0][0] - a > 100 or b - raw[-1][0] > 100:
        return
    top = sorted(t for _, t, _ in raw)[len(raw) // 2]
    if not 84 <= y - top <= 230 or any(abs(t - top) > 13 for _, t, _ in raw[1:-1]):
        return
    slots = []
    for (x, _, _), (r, _, _) in zip(raw, raw[1:]):
        if not 50 <= r - x <= 750:
            return
        rule = ink(image.crop((x, top + 4, x + 18, y - 28)))
        borders = bands(profile(rule, True), 225)
        if not borders or borders[0][0] or borders[0][1] > 15:
            return
        start = x + borders[0][1]
        rows = [
            box
            for box in _rows(image, (start, top + 4, r, y - 17))
            if not (box[2] == r and box[2] - box[0] < 12 and box[1] == top + 4)
        ]
        if not rows and r - x <= 155:
            # A narrow bay can have its text over the projecting witnesses.
            rows = list(_rows(image, (x - 40, top - 68, r + 40, top)))
        if len(rows) != 1:
            return
        box = rows[0]
        if abs(box[0] + box[2] - x - r) > max(31, 0.24 * (r - x)) or not _decimal(image.crop(box)):
            return
        slots.append((x, r, box))
    return slots


def _labelling(panel, y, slots, label):
    seen = 0
    for x, r, _ in slots:
        rows = list(_rows(panel.image, (x + 7, y + 61, r - 7, y + 161)))
        if len(rows) != 1:
            continue
        a, t, b, z = rows[0]
        if label == "Lane":
            # The lane number can be ambiguous. Use the word as context only.
            letters = ink(panel.image.crop((a, t, b, z)))
            groups = bands(profile(letters, True), 3, 9)
            if len(groups) != 2 or groups[1][1] - groups[1][0] > z - t:
                continue
            b = a + groups[0][1]
        words = _check(panel, _padded((a, t, b, z), 7))
        if words and " ".join(w.text for w in words) == label:
            seen += 1
    return seen


def _mirror(parts):
    return [p["printed"] for p in parts] == [p["printed"] for p in reversed(parts)]


def divided(panel, lines, edges, outer, issues):
    y, a, b = outer
    image = panel.image
    if not (_ends(edges, y, a, b) and _head(image, a, y, 1) and _head(image, b, y, -1)):
        return
    levels = _platforms(lines, outer)
    if not levels:
        return
    groups = [_slots(image, edges, level) for level in levels]
    if not all(groups):
        return
    left, main, right = groups
    if len(left) != len(right) or len(main) < 5 or len(main) % 2 != 1 or sum(map(len, groups)) > 30:
        return
    centre = (a + b) // 2
    rows = list(_rows(image, (centre - 160, y - 137, centre + 160, y - 12)))
    if len(rows) != 1 or abs(rows[0][0] + rows[0][2] - a - b) > 30:
        return
    if not (total := _small_print(panel, rows[0], overall=True)):
        return
    if not (
        _labelling(panel, levels[0][0], left, "Hard Strip")
        and _labelling(panel, levels[2][0], right, "Hard Strip")
        and _labelling(panel, levels[1][0], main, "Lane") >= 2
    ):
        return
    items = []
    for slots in groups:
        for _, _, box in slots:
            if not (part := _small_print(panel, box)):
                return
            items.append(part)
    if not _mirror(items):
        return
    # A wall, kerb or other detail can occupy part of the full extent.
    # Do not infer a missing width or present this as an additive breakdown.
    if sum(int(p["value_mm"]) for p in items) >= int(total["value_mm"]):
        issues.append("check_dimension_sum")
        return
    extent = page_box(image.size, (a, min(cell[2][1] for group in groups for cell in group), b, y))
    return [{**item, "extent_bbox": extent} for item in (total, *items)]
