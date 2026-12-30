"""Locate framed widths and cross-section chains using only the displayed pixels.

Sheet geometry restricts where to read. It never supplies a physical quantity.
"""

from __future__ import annotations

import math
import re

from .assurance.ruled_scans import bands, profile, rules
from .bridge_check.linework import ink, mm, page_box, strokes

# Work on one bounded greyscale page. Avoid a quadratic table search.
MAX_PAIRS = 240
MAX_TILES = 36
LABEL = re.compile(
    r"(?:PLATFORM|FOOTWAY|FOOTPATH|CYCLEWAY|VERGE|CARRIAGEWAY|LANE|DECK|OVERALL|CLEAR) WIDTH"
)
DASH = {"-", "—", "–"}


def _frames(image, lines, issues):
    """Match horizontal borders, then check both ends and any dividers."""
    w, h = image.size
    bound = min(128, int(0.035 * h))
    seen = set()
    budget = MAX_PAIRS
    for i, (t, a, b) in enumerate(lines):
        if not (6 <= a < b <= w - 6 and 135 <= b - a <= 0.85 * w):
            continue
        for z, x, r in lines[i + 1 : i + 81]:
            if z - t > bound:
                break
            if z - t < 24 or abs(x - a) > 4 or abs(r - b) > 4 or b - a < 4 * (z - t):
                continue
            budget -= 1
            if budget < 0:
                issues.append("check_frame_limit")
                return
            if (t, a, b) in seen:
                break
            patch = image.crop((a - 5, t + 6, b + 5, z - 4))
            edges = profile(patch, True)
            # A fine border may be antialiased or overlap a leader.
            ends = min(edges[:10]), min(edges[-10:])
            if max(ends) > 190 or min(ends) > 95:
                continue
            cols = [a - 5 + x for x in rules(patch, True, 0.86) if 10 < x < patch.width - 10]
            if len(cols) > 14:
                continue
            seen.add((t, a, b))
            if not cols and b - a <= min(1024, 18 * (z - t)):
                yield t, z, [a, b]
            elif 3 <= len(cols) <= 14 and b - a >= 0.16 * w:
                yield t, z, [a, *cols, b]
            break


def _arrow(image, x, y, direction):
    """A narrow tip at the witness, a widening head, then a thin shaft."""
    length = 42
    patch = ink(image.crop((x - length, y - 11, x + length + 1, y + 12)))
    values = [round(v * patch.height / 255) for v in profile(patch, True)]
    wing = [values[length + direction * i] for i in range(4, length + 1)]
    base = max(wing)
    if not 5 <= base <= 14:
        return False
    end = max(i for i, n in enumerate(wing) if n >= base - 1)
    return (
        6 <= end <= len(wing) - 6
        and max(wing[:3]) <= base - 2
        and 0 < min(wing[:end])
        and max(wing[end + 3 :]) <= base - 3
        and sum(a > b for a, b in zip(wing[:end], wing[1 : end + 1])) <= 2
    )


def _overall(image, lines, top, cols):
    """Seek a single arrowed, interrupted dimension spanning the same outer edges."""
    a, b = cols[0], cols[-1]
    half = (a + b) / 2
    left, right = [], []
    for y, x, r in lines:
        if not 65 <= top - y <= 0.34 * image.height or y < 34:
            continue
        if abs(a - x) <= 5 and 14 <= half - r <= 120:
            left.append((y, x, r))
        if abs(b - r) <= 5 and 14 <= x - half <= 120:
            right.append((y, x, r))
    if len(left) > 12 or len(right) > 12:
        return
    found = []
    for y, x, s in left:
        for e, u, r in right:
            if abs(e - y) > 1 or abs(s + u - 2 * half) > 10:
                continue
            if not _arrow(image, x, y, 1) or not _arrow(image, r, e, -1):
                continue
            # Check both witness lines down to the row. Avoid a nearby table.
            if any(
                min(profile(image.crop((p - 5, y + 10, p + 6, top - 3)), True)) > 140
                for p in (x, r)
            ):
                continue
            found.append((s - 22, y - 24, u + 22, y + 25))
    if len(found) == 1:
        return found[0]


def _figure(image, word, label, rect):
    printed = word.text
    number = mm(printed, None)
    if not number:
        return
    value = (
        math.floor(word.left),
        math.floor(word.top),
        math.ceil(word.right),
        math.ceil(word.bottom),
    )
    if not (
        rect[0] - 1 <= word.left < word.right <= rect[2] + 1
        and rect[1] - 1 <= word.top < word.bottom <= rect[3] + 1
    ):
        return
    return {
        "kind": "width",
        "label": label,
        "value_mm": number,
        "printed": printed,
        "unit_basis": "value",
        "method": "ocr",
        "bbox": page_box(image.size, value),
        "context_bbox": page_box(image.size, rect),
    }


def _reading(panel, rect, mode):
    """Require three matching treatments, including case, decimal and units."""
    values = []
    for variant in (0, 1, 3):
        words = panel.line(rect, variant)
        if mode == "overall":
            if len(words) != 3 or words[0].text not in DASH or words[2].text not in DASH:
                return
            words = words[1:2]
        if not words or any((w.confidence or 0) < 75 for w in words):
            return
        if mode == "label":
            if len(words) != 3 or not LABEL.fullmatch(words[0].text + " " + words[1].text):
                return
        elif len(words) != 1 or abs(words[0].cx - (rect[0] + rect[2]) / 2) > max(
            8, 0.08 * (rect[2] - rect[0])
        ):
            return
        if max(w.cy for w in words) - min(w.cy for w in words) > 0.35 * words[0].height:
            return
        if values and [w.text for w in words] != [w.text for w in values[-1]]:
            return
        values.append(words)
    return values[0]


def _cell(image, rect):
    """Require a single, separate line of ink, including any qualifier."""
    patch = ink(image.crop(rect))
    rows = bands(profile(patch), 2, 1)
    if len(rows) != 1:
        return False
    a, b = rows[0]
    return a > 0 and b < patch.height and b - a >= 10


def _chain(panel, lines, t, z, cols, issues):
    image = panel.image
    if min(b - a for a, b in zip(cols, cols[1:])) < 45:
        return
    overall = _overall(image, lines, t, cols)
    if not overall:
        return
    words = _reading(panel, overall, "overall")
    if not words or not (total := _figure(image, words[0], "Overall width", overall)):
        return
    items = []
    variable = False
    for a, b in zip(cols, cols[1:]):
        rect = (a + 4, t + 5, b - 4, z - 3)
        if not _cell(image, rect) or not (row := _reading(panel, rect, "component")):
            return
        if row[0].text.upper() == "VARIES":
            variable = True
            continue
        part = _figure(image, row[0], "Section width", rect)
        if not part:
            return
        items.append(part)
    if len(items) < 3:
        return
    parts = sum(int(i["value_mm"]) for i in items)
    full = int(total["value_mm"])
    if (variable and parts >= full) or (not variable and parts != full):
        issues.append("check_dimension_sum")
        return
    if variable:
        issues.append("check_variable_width")
    box = page_box(image.size, (cols[0], t, cols[-1], z))
    return [{**item, "chain_bbox": box, "variable": variable} for item in [total, *items]]


def inspect(panel, issues):
    image = panel.image
    lines = list(strokes(image))
    frames = list(_frames(image, lines, issues))
    budget = MAX_TILES
    # Check ruled sections first. Never report half a chain after a timeout.
    for t, z, cols in sorted(frames, key=lambda f: -len(f[2])):
        if len(cols) > 2:
            if len(cols) > budget:
                issues.append("check_frame_limit")
                return
            budget -= len(cols)
            yield from _chain(panel, lines, t, z, cols, issues) or []
            continue
        a, b = cols
        rect = (a + 3, t + 6, b - 3, z - 3)
        if not _cell(image, rect):
            continue
        if budget <= 0:
            issues.append("check_frame_limit")
            return
        budget -= 1
        words = _reading(panel, rect, "label")
        if words:
            label = f"{words[0].text} {words[1].text}".capitalize()
            if value := _figure(image, words[-1], label, rect):
                yield value
