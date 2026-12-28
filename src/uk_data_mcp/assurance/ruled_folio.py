"""Read a ruled drawing number with a raised 'o' and a slash-separated suffix.

Restrict the search to title cells, away from the large handwritten filing
numbers that are common on historic drawings. Never infer a missing series,
sheet number, issue letter or date from other sheets.
"""

from __future__ import annotations

import re
from collections import Counter

from PIL import Image, ImageFilter, ImageOps

from . import ruled_scans as rules
from .drawing import drawing_identifier

_CORNER = (760, 730, 986, 986)


def _cells(image):
    """A short rule divides the right-hand pair of cells in a wide title row."""
    width, height = image.size
    tiny = image.resize((width // 4, height // 3), Image.Resampling.BOX)
    mask = tiny.point(lambda v: 255 if v < 155 else 0).filter(ImageFilter.MaxFilter(3))
    runs = []
    for y in range(mask.height):
        row = mask.crop((0, y, mask.width, y + 1)).tobytes()
        for found in re.finditer(rb"\xff{50,}", row):
            lft, rgt = found.span()
            if 85 < rgt - lft < 210 and lft > 12:
                runs.append((lft * 4, rgt * 4, y * 3))
                if len(runs) > 140:
                    return
    seen = []
    for x1, x2, y in reversed(runs):
        if not 68 <= y <= height - 65 or any(abs(v - y) < 20 for v in seen):
            continue
        box = (x1 - 23, max(y - 175, 0), min(x2 + 23, width), min(height, y + 175))
        horiz = [a + box[1] for a in rules.rules(image.crop(box), False, 0.59, gap=6)]
        mid = [v for v in horiz if abs(v - y) < 23]
        if len(mid) != 1:
            continue
        m = mid[0]
        above = [v for v in horiz if 58 <= m - v <= 155]
        below = [v for v in horiz if 55 <= v - m <= 153]
        if not (above and below):
            continue
        t, b = above[-1], below[0]
        if not 0.69 < (m - t) / (b - m) < 1.53:
            continue
        strip = image.crop((box[0], t, box[2], b))
        dividers = [a + box[0] for a in rules.rules(strip, True, 0.65)]
        left = [p for p in dividers if abs(p - x1) < 28]
        right = [p for p in dividers if abs(p - x2) < 28]
        if len(left) != 1 or len(right) != 1:
            continue
        seen.append(y)
        if 2.8 < (right[0] - left[0]) / (m - t) < 6.8:
            yield left[0], t, right[0], m


def _cuts(cell):
    """Verify the raised second glyph independently of OCR's No/Ne confusion."""
    ink = cell.point(lambda v: 255 if v < 120 else 0)
    runs = rules.bands(rules.profile(ink, True), 29, 6)
    if not 5 <= len(runs) <= 16:
        return
    edge = (runs[1][1] + runs[2][0]) // 2
    if not 0.16 < edge / cell.width < 0.43:
        return
    heights = []
    for x, r in runs[:2]:
        segments = rules.bands(rules.profile(ink.crop((x, 0, r, cell.height))), 45, 2)
        if not segments:
            return
        heights.append(max(segments, key=lambda p: p[1] - p[0]))
    (a, b), (c, d) = heights
    if not (abs(a - c) < 10 and 0.34 < (d - c) / (b - a) < 0.72 and b - a > cell.height * 0.35):
        return
    dark = cell.point(lambda v: 255 if v < 149 else 0)
    marks = rules.bands(rules.profile(dark, True), 29, 6)
    gaps = [
        ((r + x) // 2, x - r)
        for (_, r), (x, _) in zip(marks, marks[1:])
        if 0.43 * cell.width <= r <= 0.65 * cell.width
    ]
    if gaps:
        split, space = max(gaps, key=lambda p: p[1])
        if split > edge + 30 and space > 6 and marks[-1][1] <= cell.width - 17:
            yield edge, split


def _variants(image):
    q = ImageOps.expand(image, 18, 255)
    yield q
    for w, h in ((0.67, 0.58), (0.57, 0.62), (0.78, 0.7)):
        yield q.resize((int(q.width * w), int(q.height * h)), Image.Resampling.LANCZOS)
    yield q.point(lambda v: 255 if v > 123 else 0)


def _read(api, image, *, heading=False):
    from .recognition import PAGE, tess_words

    for img in _variants(image):
        words = tess_words(api, img, PAGE, 7)
        if words:
            raw = "".join(w.text for w in words).upper()
            if not heading:
                raw = raw.strip("°*'\"")
            yield raw, min(w.confidence for w in words)


def _agree(readings, expression, minimum):
    matches = [(s, q) for s, q in readings if re.fullmatch(expression, s)]
    votes = Counter(s for s, q in matches if q >= minimum)
    if not votes:
        return
    winner, count = votes.most_common(1)[0]
    if count >= 2 and not any(s != winner and q >= 50 for s, q in matches):
        return winner


def _serial(cell, api, lead, split):
    heading = cell.crop((0, 0, lead, cell.height))
    # The raised 'o' often resembles 'e' at the scan's native resolution.
    if sum(q >= 45 and s in {"NO", "N°", "NE"} for s, q in _read(api, heading, heading=True)) < 2:
        return
    body = cell.crop((lead, 0, cell.width, cell.height))
    reads = [(s.replace(".", ""), q) for s, q in _read(api, body)]
    full = _agree(reads, r"[A-Z]{2,4}\d{1,4}/\d{1,3}", 25)
    tail = cell.crop((split, 0, cell.width - 18, cell.height))
    digits = list(_read(api, tail))
    suffix = _agree(digits, r"\d{1,4}/\d{1,3}", 30)
    if not suffix or max(q for s, q in digits if s == suffix) < 60:
        return
    letters = cell.crop((lead, 0, split, cell.height))
    initials = [(s.replace(".", ""), q) for s, q in _read(api, letters)]
    prefix = _agree(initials, r"[A-Z]{2,4}", 50)
    if prefix and max(q for s, q in initials if s == prefix) < 70:
        prefix = None
    if full and not full.endswith(suffix):
        return
    if not prefix and full:
        same = sum(q >= 60 and s + suffix == full for s, q in initials)
        if same < 2 and (
            max(q for s, q in reads if s == full) < 60
            or any(
                q >= 72 and re.fullmatch(r"[A-Z]{2,4}", s) and s + suffix != full
                for s, q in initials
            )
        ):
            return
        prefix = full.removesuffix(suffix)
    if not prefix or not prefix.isalpha():
        return
    value = prefix + suffix
    # A disagreement is never resolved using the nearest neighbouring sheet.
    if not full and sum(s == value for s, _ in reads) < 2:
        return
    if (full and full != value) or any(
        s != value and q >= 50 and re.fullmatch(r"[A-Z]{2,4}\d{1,4}/\d{1,3}", s) for s, q in reads
    ):
        return
    if drawing_identifier(value):
        return value


def read(source, api, issues):
    from .recognition import region

    # A small set of page objects indicates a tiled scan. Skip dense CAD paths.
    if isinstance(source, Image.Image):
        w, h = source.size
    else:
        import pypdfium2 as pdf

        w, h = source.get_size()
        if not 1 <= pdf.raw.FPDFPage_CountObjects(source) <= 96:
            return
    if not 1.24 < w / h < 1.82:
        return
    image = region(source, _CORNER, 6000)
    found = []
    for x, y, r, b in _cells(image):
        cell = image.crop((x + 9, y + 9, r - 9, b - 7))
        for lead, split in _cuts(cell):
            found.append((cell, lead, split, (x + 9 + lead, y + 9, r - 9, b - 7)))
    if len(found) != 1:
        return
    cell, lead, split, rect = found[0]
    value = _serial(cell, api, lead, split)
    if not value:
        issues.append("check_archive_number")
        return
    issues.extend(("check_missing_issue", "check_frame_ocr"))
    return {
        "key": "drawing_id",
        "value": value,
        "method": "ocr",
        "confidence": None,
        "label": "Drawing number (ruled cell, spacing and dots normalised)",
        "bbox": list(map(round, rules.Panel(image, _CORNER, None).box(rect))),
        "review_required": True,
    }
