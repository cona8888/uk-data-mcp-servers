"""Locate very small printed callouts on rotated, reduced drawings.

The source often has only six or seven samples across a capital. Repeated
OCR can lose the same leading digit. Return only where to look, even when
a number appears to have been read consistently.
"""

from __future__ import annotations

import re

from PIL import Image

from ..assurance.ruled_scans import bands, profile
from .linework import page_box


def _rules(image):
    """Locate broken or slightly wavy dimension rules on a coarser grid."""
    w, h = image.size
    ink = image.point(lambda n: 255 if n < 181 else 0)
    grid = ink.resize((w // 3, h // 3), Image.Resampling.BOX)
    raw = grid.point(lambda n: 255 if n > 60 else 0).tobytes()
    for index, m in enumerate(re.finditer(rb"\xff{36,}", raw)):
        if index >= 1000:
            return
        y, a = divmod(m.start(), grid.width)
        b = a + m.end() - m.start()
        if b >= grid.width or y < 16 or y > 0.88 * grid.height or (b - a) > 0.65 * grid.width:
            continue
        if raw[m.start() - grid.width : m.end() - grid.width].count(255) > 0.69 * (b - a):
            continue
        yield a * 3, b * 3, y * 3 + 1


def _groups(image, left, right, y):
    # A witness, a line below the word and a compact row of ink. Separate
    # tests on the row and the whole line cope with book and photocopy curl.
    x = max(0, left - 65)
    strip = image.crop((x, y - 35, min(right + 65, image.width), y + 16))
    mask = strip.point(lambda v: 255 if v < 175 else 0)
    crosses = bands(profile(mask.crop((0, 16, mask.width, 50)), True), 108, 2)
    if not any(1 <= b - a <= 9 for a, b in crosses):
        return
    area = mask.crop((0, 8, mask.width, 32))
    values = profile(area, True)
    joined = bands(values, 51, 7)
    if len(joined) > 24:
        return
    # Check also for the small space between a number and a description.
    # De-duplicate near-identical locations at the page level.
    columns = sorted(set(joined) | set(bands(values, 53, 4)))
    for a, b in columns:
        if (
            not 29 <= b - a <= 49
            or a < 3
            or b > mask.width - 3
            or not left < x + (a + b) // 2 < right
        ):
            continue
        u, v = max(0, a - 32), min(mask.width, b + 32)
        rows = bands(profile(mask.crop((u, 31, v, 41))), 134, 1)
        if not rows:
            continue
        base = rows[0][0] + 31
        shape = mask.crop((a, 10, b, base))
        parts = bands(profile(shape), 25, 2)
        if not parts:
            continue
        start, stop = parts[-1]
        height = stop - start
        if not (
            9 <= height <= 19 and base - stop - 10 <= 5 and 1.8 * height < b - a < 4.4 * height
        ):
            continue
        # Prefer an isolated caption around the centre of the rule, or the
        # leading group in a longer caption. Never use pixel length as a value.
        centre = x + (a + b) / 2
        rank = abs(centre - (left + right) / 2) / (right - left)
        if any(0 < c - b < 1.4 * height and d - c > 3.5 * height for c, d in columns):
            rank -= 0.12
        if any(c < a - 2 and a - d < 0.9 * height for c, d in joined if d <= a):
            rank += 0.25
        yield rank, (x + a, y - 25 + start, x + b, y - 25 + stop)


def areas(image, turn):
    if not turn or not 2000 <= image.width <= 4400 or image.height < 650:
        return
    candidates = []
    for index, rule in enumerate(_rules(image)):
        if index >= 125:
            break
        candidates.extend(_groups(image, *rule))
    seen = []
    for _, box in sorted(candidates):
        a, t, b, z = box
        if any(abs(x - a) < 10 and abs(y - t) < 10 for x, y in seen):
            continue
        seen.append((a, t))
        yield {
            "reason": "read_original",
            "rotate_ccw": turn,
            "bbox": page_box(image.size, box, turn),
        }
        if len(seen) == 6:
            return
