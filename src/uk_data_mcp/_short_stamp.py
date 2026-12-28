"""Short rectangular stamps in the separate archive review.

A framed phrase is a lead for a reviewer. It may be struck out, qualified
or superseded elsewhere. It cannot establish a drawing's issue or status.
"""

from __future__ import annotations

import math
import re

from PIL import Image, ImageOps

from .assurance import recognition as ocr
from .assurance.ruled_scans import bands, profile


def _sides(ink):
    """Find near-vertical bands, bridging small breaks on a poor photocopy."""
    strip = ink.resize((ink.width, ink.height // 3), Image.Resampling.BOX)
    mask = strip.transpose(Image.Transpose.TRANSPOSE).point(lambda p: 255 if p >= 75 else 0)
    data = mask.tobytes()
    bars = []
    for i, run in enumerate(re.finditer(rb"\xff{14,}", data)):
        if i >= 12_000:
            raise ocr._DenseArea("Too many vertical strokes")
        x, y = divmod(run.start(), mask.width)
        z = y + run.end() - run.start()
        if not (0 < y < z <= mask.width and z - y <= 72 and data[run.start() - 1] == 0):
            continue
        top, bottom = 3 * y, 3 * z
        if bars:
            a, t, r, b = bars[-1]
            if x <= r + 2 and abs(top - t) <= 8 and abs(bottom - b) <= 8:
                bars.pop()
                bars.append((a, min(t, top), x + 1, max(b, bottom)))
                continue
        bars.append((x, top, x + 1, bottom))
        if len(bars) > 2000:
            raise ocr._DenseArea("Crowded stamp search")
    return bars


def _pairs(ink):
    """Consider two vertical rules of similar height, allowing a damaged edge."""
    bars = _sides(ink)
    proposals = 0
    for i, (x, t, r, b) in enumerate(bars):
        h = b - t
        if r - x > 0.16 * h:
            continue
        for j in range(i + 1, len(bars)):
            u, y, v, z = bars[j]
            if u - r > 5.8 * h:
                break
            if u - r < 1.98 * h or abs(t - y) + abs(z - b) > 0.28 * h or v - u > 0.16 * (z - y):
                continue
            w = round((u + v) / 2) - round((r + x) / 2)
            if 2.29 <= w / (max(z, b) - min(y, t)) <= 4.82:
                proposals += 1
                if proposals > 800:
                    raise ocr._DenseArea("Too many frame candidates")
                yield x, min(t, y), v, max(b, z)


def _inside(ink, x, top, right, bottom):
    """Locate both closing rules and verify all four sides before trimming."""
    h, w = bottom - top, right - x
    pad = round(0.21 * h)
    if top < pad or bottom + pad > ink.height:
        return
    patch = ink.crop((x, top - pad, right, bottom + pad))
    bars = [(i, j) for i, j in bands(profile(patch), 128, 1) if j - i <= 0.155 * h]
    upper = [(i, j) for i, j in bars if i <= pad * 1.6 and j >= pad * 0.23]
    lower = [(i, j) for i, j in bars if j >= h + pad * 0.55 and i <= h + pad * 1.92]
    if len(upper) != 1 or len(lower) != 1:
        return
    first, end = upper[0]
    start, last = lower[0]
    height = last - first
    if height <= 0 or not (2.72 <= w / height <= 4.26 and 0.64 <= (start - end) / height <= 0.99):
        return
    core = patch.crop((0, end + 1, w, start - 1))
    sides = bands(profile(core, True), 148)
    if len(sides) < 2:
        return
    a, r = sides[0]
    z, q = sides[-1]
    if a > 5 or w - q > 5 or z - r <= 0.78 * w or max(r - a, q - z) > 8 * min(r - a, q - z):
        return
    return x + r + 1, top - pad + end + 1, x + z - 1, top - pad + start - 1


def _line(mask):
    """Require a single centred line with one prominent space and clear margins."""
    w, h = mask.size
    if not 2.8 < w / h < 4.8:
        return
    rows = bands(profile(mask), 31, 2)
    if len(rows) != 1:
        return
    top, bottom = rows[0]
    if not (0.36 * h <= bottom - top <= 0.89 * h and abs(h - bottom - top) < 0.2 * h):
        return
    glyphs = bands(profile(mask, True), 14, 1)
    if not 5 <= len(glyphs) <= 10:
        return
    left, right = glyphs[0][0], glyphs[-1][1]
    if min(left, w - right) < 1 or max(left, w - right) > 0.19 * w:
        return
    spaces = [
        i
        for i, ((_, b), (c, _)) in enumerate(zip(glyphs, glyphs[1:], strict=False))
        if c - b > 0.068 * (right - left)
    ]
    if len(spaces) != 1 or spaces[0] not in (1, 2, 3):
        return
    if 0.16 < (glyphs[spaces[0]][1] - left) / (right - left) < 0.31:
        return left - 1, max(0, top - 3), right + 1, min(h, bottom + 3)


def _phrasing(row, api):
    """Two scales, different page segmentation. Both must read both words."""
    for height, stretch, mode in ((63, 1, 7), (85, 1.04, 6)):
        size = round(row.width * height * stretch / row.height), height
        with row.resize(size, Image.Resampling.LANCZOS) as img:
            padded = ImageOps.expand(img, round(0.22 * height), fill=255)
            words = ocr.tess_words(api, padded, ocr.PAGE, mode)
        if [w.text for w in words] != ["AS", "BUILT"]:
            return False
        a, b = words
        if not (
            min(a.confidence, b.confidence) >= 80
            and a.left < 120
            and 0 < b.left - a.right < 220
            and b.right > 880
            and abs(a.cy - b.cy) < 120
            and 0.75 < a.height / max(b.height, 1) < 1.3
        ):
            return False
    return True


def _boxes(mask):
    """Small, taller forms with room for lines below a heading."""
    bars = _sides(mask)
    proposals = 0
    for j, (x, t, r, b) in enumerate(bars):
        h = b - t
        if not 42 <= h <= 100 or r - x > 5 or t < 8 or b + 8 > mask.height:
            continue
        for u, y, v, z in bars[j + 1 :]:
            if u - x > 2.5 * h:
                break
            if v - u > 5 or not 1.52 * h < v - x < 2.36 * h or max(abs(t - y), abs(b - z)) > 6:
                continue
            proposals += 1
            if proposals > 240:
                raise ocr._DenseArea("Crowded inset")
            with mask.crop((r, t - 8, u, b + 8)) as patch:
                rules = [(i, q) for i, q in bands(profile(patch), 167) if q - i < 5]
            top = [i for i, _ in rules if 3 < i < 14]
            end = [q for _, q in rules if h + 3 < q < h + 14]
            if top and end and 1.67 < (v - x) / (end[0] - top[0]) < 2.24:
                yield x, t - 8 + top[0], v, t - 8 + end[0]


def _heading(image, rect):
    x, t, r, b = rect
    h = b - t
    mask = image.crop((x + 3, t + 3, r - 3, b - 2)).point(lambda c: 255 if c < 148 else 0)
    rows = bands(profile(mask), 42, 1)
    if not 3 <= len(rows) <= 6:
        return
    y, z = rows[0]
    if not 0.14 * h < z - y < 0.31 * h or y > 0.15 * h or rows[1][0] - z < 2:
        return
    if any(end - start >= z - y for start, end in rows[1:]):
        return
    # Reserve margins around both words. Require the main gap after
    # the short first word. Do not read a substring of a long status.
    cols = bands(profile(mask.crop((0, y, mask.width, z)), True), 30)
    if not cols or cols[0][0] < 3 or cols[-1][1] < 0.83 * mask.width:
        return
    if not any(
        0.20 * mask.width < end < 0.33 * mask.width and start - end >= 0.06 * mask.width
        for (_, end), (start, _) in zip(cols, cols[1:], strict=False)
    ):
        return
    return x + 5, t + 1 + y, r - 5, t + 5 + z


def embedded(image, api):
    """Return at most one frame, without reading any of the details below."""
    if not 700 <= image.width <= 1500 or not 1.22 <= image.width / image.height <= 1.8:
        return
    found = None
    for level in (163, 184):
        ink = image.point(lambda v, limit=level: 255 if v < limit else 0)
        for frame in _boxes(ink):
            if found and max(abs(a - b) for a, b in zip(found[0], frame, strict=True)) < 5:
                continue
            if box := _heading(image, frame):
                if found:
                    return
                found = frame, box
    if found:
        with image.crop(found[1]) as row:
            if _phrasing(row, api):
                return found[0]


def find(image, api):
    """Inspect complete frames on the right and return at most one located phrase."""
    w, h = image.size
    if w < 3100 or not 1.05 <= w / h <= 1.85:
        return
    x, y = round(0.30 * w), round(0.21 * h)
    view = image.crop((x, y, w, h))
    ink = view.point(lambda v: 255 if v <= 190 else 0)
    rows = []
    for candidate in _pairs(ink):
        if not (area := _inside(ink, *candidate)):
            continue
        if any(max(abs(a - b) for a, b in zip(area, prev, strict=True)) < 4 for prev in rows):
            continue
        if not (line := _line(ink.crop(area))):
            continue
        rows.append(area)
        # More than one plausible stamp leaves its interpretation open.
        if len(rows) > 1:
            return
        a, t, r, z = area
        box = a + line[0], t + line[1], a + line[2], t + line[3]
    if not rows:
        return
    with view.crop(box) as row:
        if _phrasing(row, api):
            return {
                "source_text": "AS BUILT",
                "bbox": [
                    math.floor((x + a) * 1000 / w),
                    math.floor((y + t) * 1000 / h),
                    math.ceil((x + r) * 1000 / w),
                    math.ceil((y + z) * 1000 / h),
                ],
            }
