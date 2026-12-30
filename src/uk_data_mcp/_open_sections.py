"""Read annotated cross-sections with upright witnesses and printed metre values.

Use lengths on the image only to find text. An unmarked numeral on a
dimension line can corroborate the digits but never supplies a reported unit.
"""

from __future__ import annotations

import re
from decimal import Decimal

from PIL import Image

from ._width_cells import _figure
from .assurance.ruled_scans import bands, profile
from .bridge_check.linework import ink, page_box, strokes

PART = re.compile(r"[0-9]\.[0-9]{2}m")
MINIMUM = "Minimum cross section width"
AVAILABLE = "Available width between boundary fences"


def _rows(image, rect, threshold=3):
    """Complete runs of ink in one column, bounded on all four sides."""
    x, t, r, b = rect
    if not (0 <= x < r <= image.width and 0 <= t < b <= image.height):
        return
    patch = ink(image.crop(rect))
    for i, j in bands(profile(patch), threshold, 4):
        if not 12 <= j - i <= 84:
            continue
        line = patch.crop((0, i, patch.width, j))
        # A sloping grey line may leave single isolated pixels at either edge.
        cols = [(u, v) for u, v in bands(profile(line, True), 3) if v - u >= 2]
        if cols:
            yield x + cols[0][0], t + i, x + cols[-1][1], t + j


def _padded(rect, amount):
    x, t, r, b = rect
    return x - amount, t - amount, r + amount, b + amount


def _check(panel, box):
    reads = []
    for variant in (0, 1, 3):
        words = panel.line(box, variant)
        if not 1 <= len(words) <= 10 or any((w.confidence or 0) < 68 for w in words):
            return
        if reads and [w.text for w in reads[0]] != [w.text for w in words]:
            return
        reads.append(words)
    if sum(min(w.confidence for w in row) >= 85 for row in reads) >= 2:
        return reads[0]


def _decimal(patch):
    """The ink must include one low, short mark after the first numeral."""
    pixels = ink(patch)
    w, h = patch.size
    if not 12 <= h <= 54 or not 3.0 <= w / h <= 5.3:
        return
    small = bytes(255 if 0 < t < 72 else 0 for t in profile(pixels, True))
    spots = []
    for a, b in bands(small, 1):
        if not (0.14 * w <= a < b <= 0.33 * w and 0.065 * h <= b - a < 0.31 * h):
            continue
        rows = bands(profile(pixels.crop((a, 0, b, h))), 25)
        if len(rows) == 1 and rows[0][0] > 0.68 * h and rows[0][1] >= 0.93 * h:
            spots.append((a, b))
    if len(spots) == 1:
        return spots[0]


def _consensus(reads):
    valid = []
    for line in reads:
        if len(line) != 1 or (line[0].confidence or 0) < 75:
            continue
        word = line[0]
        if not PART.fullmatch(word.text) or (valid and word.text != valid[0].text):
            return
        valid.append(word)
    if len(valid) >= 3:
        return valid[0]


def _part(panel, box):
    x, t, r, b = box
    if not _decimal(panel.image.crop(box)):
        return
    word = _consensus(panel.line(box, variant) for variant in (0, 1, 3, 2, 4))
    if word and word.left <= x + 3 and word.right >= r - 3:
        return _figure(panel.image, word, "Section width", _padded(box, 4))


def _captions(panel, line, interrupted):
    """Require the section heading, then the complete width statement below it."""
    y, a, b = line
    rect = (a + 9, y + 30, b - 9, min(y + 480, panel.image.height))
    rows = list(_rows(panel.image, rect, 2))
    if not 2 <= len(rows) <= 9:
        return
    heading, caption = rows[:2]
    w = b - a
    if abs(heading[0] + heading[2] - a - b) > 0.15 * w or not (
        caption[2] - caption[0] > 0.3 * w
        and caption[3] - caption[1] > heading[3] - heading[1]
        and caption[1] - heading[3] > 16
    ):
        return
    words = _check(panel, _padded(heading, 7))
    if not words or not re.fullmatch(
        r"(?:Typical (?:[1-9] Lane )?(?:Dual |Single )?)?Cross Section(?: [A-Z]-[A-Z])?",
        " ".join(w.text for w in words),
        re.I,
    ):
        return
    box = _padded(caption, 7)
    words = _check(panel, box)
    if not words:
        return
    label = " ".join(w.text for w in words[:-1]).lower()
    if interrupted and label in ("min cross section width =", "minimum cross section width ="):
        name = MINIMUM
    elif not interrupted and label == "available width between boundary fences =":
        name = AVAILABLE
    else:
        return
    if re.fullmatch(r"[1-9][0-9]{0,2}\.[0-9]{1,3}m", words[-1].text):
        return _figure(panel.image, words[-1], name, box)


def _digits(panel, line, gap):
    y, a, b = line
    if gap:
        x, r = gap
        rect = (x - 3, y - 24, r + 3, y + 24)
    else:
        mid = (a + b) // 2
        rows = list(_rows(panel.image, (mid - 180, y - 68, mid + 180, y - 5)))
        if len(rows) != 1 or abs(rows[0][0] + rows[0][2] - a - b) > 22:
            return
        rect = _padded(rows[0], 6)
    words = _check(panel, rect)
    if words and len(words) == 1 and re.fullmatch(r"[1-9][0-9]{0,2}\.[0-9]{1,3}", words[0].text):
        return Decimal(words[0].text)


def _ends(edges, y, a, b, margin=6):
    pair = []
    for pos in (a, b):
        near = [
            edge
            for edge in edges
            if abs(edge[0] - pos) <= margin and edge[1] <= y - 60 and edge[2] >= y - 4
        ]
        if len(near) != 1:
            return
        pair.append(near[0])
    return pair


def _upper(edges, line, ends):
    """Aligned dividers over an interrupted overall dimension."""
    y, a, b = line
    t = ends[0][1]
    if not 80 <= y - t <= 400 or abs(ends[1][1] - t) > 12:
        return
    dividers = [
        (x, j, k)
        for x, j, k in edges
        if a + 20 < x < b - 20 and t - 66 <= k <= t + 5 and 80 <= k - j <= 360
    ]
    if not 3 <= len(dividers) <= 15:
        return
    top = max(j for _, j, _ in dividers)
    base = min(k for _, _, k in dividers)
    if base - top < 70 or top - min(j for _, j, _ in dividers) > 45:
        return
    return [a, *(x for x, _, _ in dividers), b], [(top + 4, base - 3)] * (len(dividers) + 1)


def _lower(edges, line, ends, inner):
    """Staggered terrain dividers and distinct witness pairs for both extents."""
    y, a, b = line
    sub, c, d = inner
    inside = _ends(edges, sub, c, d, 10)
    if not inside:
        return
    exclude = [*ends, *inside]
    cols = [
        (x, t, z)
        for x, t, z in edges
        if a - 6 <= x <= b + 6
        and y - 685 <= t
        and z <= y - 60
        and 80 <= z - t <= 220
        and (x, t, z) not in exclude
    ]
    if not 5 <= len(cols) <= 16 or abs(cols[0][0] - a) > 6 or abs(cols[-1][0] - b) > 6:
        return
    xs = [x for x, _, _ in cols]
    bounds = []
    for (_, t, z), (_, j, k) in zip(cols, cols[1:]):
        if abs(t - j) > 210 or abs(z - k) > 210:
            return
        mid = (t + j + z + k) // 4
        bounds.append((mid - 99, mid + 25))
    return xs, bounds


def _dimension_lines(lines, w, h):
    for i, (y, a, r) in enumerate(lines):
        if not (690 < y < h - 220 and a > 30 and r < w - 30 and r - a > 0.12 * w):
            continue
        for t, x, b in lines[i + 1 : i + 5]:
            if t != y:
                break
            if 32 <= x - r <= 190 and abs((r - a) - (b - x)) < 18 and b < w - 30:
                yield (y, a, b), (r, x), None
        if r - a < 0.28 * w:
            continue
        inner = [
            (t, x, b)
            for t, x, b in lines[max(0, i - 35) : i]
            if 80 < y - t < 245 and a + 80 < x < b < r - 80 and b - x > 0.4 * (r - a)
        ]
        if len(inner) == 1:
            yield (y, a, r), None, inner[0]


def _section(panel, edges, line, gap, inner, issues):
    y, a, b = line
    ends = _ends(edges, y, a, b)
    if not ends:
        return
    geometry = _upper(edges, line, ends) if gap else _lower(edges, line, ends, inner)
    if not geometry:
        return
    xs, bounds = geometry
    if min(r - x for x, r in zip(xs, xs[1:])) < 68:
        return
    rows = []
    for x, r, (t, z) in zip(xs, xs[1:], bounds):
        found = list(_rows(panel.image, (x + 4, t, r - 3, z)))
        if len(found) != 1:
            return
        box = found[0]
        if abs(box[0] + box[2] - x - r) > 0.27 * (r - x) or not _decimal(panel.image.crop(box)):
            return
        rows.append(box)
    if gap and max(p[1] for p in rows) - min(p[1] for p in rows) > 8:
        return
    total = _captions(panel, line, bool(gap))
    span = _digits(panel, line, gap)
    if not total or not span:
        return
    i, j = 0, len(rows)
    if inner:
        _, left, right = inner
        i = next((n for n, x in enumerate(xs) if abs(left - x) <= 10), -1)
        j = next((n for n, x in enumerate(xs) if abs(right - x) <= 10), -1)
        if not (0 < i and j - i >= 3 and j < len(rows)) or _digits(panel, inner, None) != Decimal(
            total["printed"][:-1]
        ):
            return
    parts = []
    for row in rows:
        part = _part(panel, row)
        if not part:
            return
        parts.append(part)
    if sum(Decimal(p["printed"][:-1]) for p in parts) != span or (
        sum(int(p["value_mm"]) for p in parts[i:j]) != int(total["value_mm"])
    ):
        issues.append("check_dimension_sum")
        return
    box = page_box(panel.image.size, (xs[i], min(row[1] for row in rows[i:j]), xs[j], y))
    group = [{**p, "chain_bbox": box, "variable": False} for p in (total, *parts[i:j])]
    return [
        *group,
        *[{**p, "label": "Width outside boundary fences"} for p in (*parts[:i], *parts[j:])],
    ]


def sections(panel, issues):
    from ._divided_sections import divided
    from ._width_cells import MAX_TILES

    width, height = panel.image.size
    lines = list(strokes(panel.image))
    candidates = list(_dimension_lines(lines, width, height))
    wide = [
        (y, a, b)
        for y, a, b in lines
        if 950 < y < height - 50 and b - a > 0.58 * width and a >= 90 and b < width - 90
    ]
    if not candidates and not wide:
        return
    if len(candidates) + len(wide) > 20:
        issues.append("check_frame_limit")
        return
    cols = list(strokes(panel.image.transpose(Image.Transpose.TRANSPOSE)))
    seen = set()

    def groups():
        for line, gap, inner in candidates:
            yield _section(panel, cols, line, gap, inner, issues)
        for outer in wide:
            yield divided(panel, lines, cols, outer, issues)

    for group in groups():
        if not group:
            continue
        locations = {tuple(item["bbox"]) for item in group}
        if len(locations) != len(group) or seen & locations or len(seen) + len(group) > MAX_TILES:
            issues.append("check_frame_limit")
            return
        seen.update(locations)
        if "extent_bbox" in group[0] and "check_partial_extent" not in issues:
            issues.append("check_partial_extent")
        yield from group
