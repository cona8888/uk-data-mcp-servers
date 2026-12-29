"""Read the last paired cells of a drawing table, including stroke fonts.

The geometry must locate both headings and separate their values. Require
agreement on complete fields, including dividers. Never replace a letter
with a digit, append a guessed issue or derive a code from the file name.
"""

from __future__ import annotations

import re

from PIL import Image, ImageOps

from . import outline_evidence as outline
from .ruled_scans import Panel, bands, profile
from .title_block import hit, join

_SERIAL = r"\d{4,7}-[A-Z0-9]{2,4}-[A-Z]{1,3}-[A-Z0-9]{2,5}-[A-Z]{2}-[0-9]{5,7}"
_PROJECT = r"ProjectCode-Location-Discipline-Volume-Type-UniqueNumber"


def _pair(mask):
    bars = [s for s in bands(profile(mask), 103, 1) if 3 <= s[1] - s[0] <= 16]
    if len(bars) < 2:
        return
    top, bottom = bars[-2][1], bars[-1][0]
    h = bottom - top
    if not 39 <= h <= 185:
        return
    block = mask.crop((0, top, mask.width, bottom))
    walls = [s for s in bands(profile(block, True), 222, 1) if 2 <= s[1] - s[0] <= 17]
    if len(walls) < 3:
        return
    left, divider, right = walls[-3:]
    w = divider[0] - left[1]
    rev = right[0] - divider[1]
    if not (3.7 * h <= w <= 9 * h and 0.12 * w < rev < 0.25 * w and right[0] > 0.82 * mask.width):
        return
    return (left[1] + 2, top, divider[0] - 2, bottom), (divider[1] + 2, top, right[0] - 2, bottom)


def _trim(panel, rect):
    x, y, r, b = rect
    if not (0 <= x < r <= panel.image.width and 0 <= y < b <= panel.image.height):
        return
    ink = ImageOps.invert(panel.image.crop(rect))
    if not (box := ink.getbbox()):
        return
    left_edge, t, u, v = box
    if v - t < 7 or u - left_edge < 4:
        return
    return ImageOps.invert(ink.crop(box)), panel.box((x + left_edge, y + t, x + u, y + v))


def _bands(panel, rect):
    ink = panel.image.crop(rect).point(lambda v: 255 if v < 164 else 0)
    return [(y + rect[1], b + rect[1]) for y, b in bands(profile(ink), 4) if b - y >= 7]


def _read_project(panel, api, left, right, lines):
    def row(box, band):
        return _trim(panel, (box[0], band[0], box[2], band[1]))

    rhs = _bands(panel, right)
    if len(rhs) != 2 or any(abs(u - v) > 4 for a, b in zip(lines, rhs) for u, v in zip(a, b)):
        return []
    if not outline._text(row(right, rhs[0]), api, "Revision", 81):
        return []
    if not outline._text(row(left, lines[0]), api, _PROJECT, 62):
        return []
    code = outline._text(row(left, lines[1]), api, _SERIAL, 80)
    if not code:
        return []
    result = [hit("drawing_id", code, "Drawing number (project code)", "ocr")]
    if issue := outline._text(row(right, rhs[1]), api, r"[A-Z][0-9]{2}", 69):
        result.append(hit("revision", issue, "Revision (boxed)", "ocr"))
    return result


def _read_strokes(panel, api, left, right, lines):
    """In stroke lettering slashes extend well past the cap height."""
    x, t, r, b = left
    u, y, z, v = right
    h = b - t
    a, d = lines
    lim = x + round(0.21 * (r - x))
    cut = u + round(0.403 * (z - u))
    if not (0.08 * h <= a[0] - t < 0.21 * h and d[1] - d[0] > 0.4 * h):
        return []
    if not outline._text(_trim(panel, (x, a[0], lim, a[1])), api, r"DRAWINGNo\.?", 83):
        return []
    if not outline._text(_trim(panel, (u, y, cut, a[1] + 1)), api, r"REV\.?", 80):
        return []
    mask = panel.image.crop((x, a[1] + 1, r, b)).point(lambda v: 255 if v < 164 else 0)
    groups = bands(profile(mask, True), 3)
    if len(groups) != 13 or not 0.105 * (r - x) < groups[0][0] < 0.23 * (r - x):
        return []
    # Each slash separates two complete numeric groups. Do not split
    # ordinary chains of letters and digits at arbitrary gaps.
    heights = []
    for start, end in groups:
        if not (box := mask.crop((start, 0, end, mask.height)).getbbox()):
            return []
        heights.append(box[3] - box[1])
    high = max(heights)
    if any(
        not (0.9 <= size / high <= 1 if i in (7, 10) else 0.50 <= size / high <= 0.83)
        for i, size in enumerate(heights)
    ):
        return []

    def chunk(i, j):
        return _trim(panel, (x + groups[i][0], a[1] + 1, x + groups[j][1], b))

    prefix = outline._text(chunk(0, 2), api, r"[A-Z]{3}", 80)
    serial = outline._text(chunk(3, 12), api, r"\d{4}/\d{2}/\d{2}", 80)
    if not prefix or not serial:
        return []
    result = [
        hit("drawing_id", join((prefix, serial), ""), "Drawing No. (stroke lettering)", "ocr")
    ]
    if issue := outline._text(_trim(panel, (cut, y, z, v)), api, r"[A-Z]", 85):
        result.append(hit("revision", issue, "Rev. (stroke lettering)", "ocr"))
    return result


def _components(patch, patterns, api):
    if not patch:
        return
    agreed = []
    for words in outline._reads(patch, api):
        if len(words) != len(patterns) or any(
            w.confidence < 83 or not re.fullmatch(pattern, w.text)
            for w, pattern in zip(words, patterns)
        ):
            continue
        if any(b.left - a.right < 0.72 * a.height for a, b in zip(words, words[1:])):
            continue
        code = join(words, "-")
        if agreed and agreed[0].text != code.text:
            return
        agreed.append(code)
        if len(agreed) == 2:
            return min(agreed, key=lambda v: v.confidence)


def _read_split(panel, api, left, right, lines):
    x, t, r, b = left
    u, y, z, v = right
    if not 3.7 < (r - x) / (b - t) < 5.8 or len(lines) != 5:
        return []

    def row(i):
        return _trim(panel, (x, lines[i][0] - 2, r, lines[i][1] + 2))

    if not outline._text(row(0), api, "DrawingNumber", 83):
        return []
    if not outline._text(_trim(panel, (u, t, z, lines[0][1] + 2)), api, "Revision", 83):
        return []
    # Only this caption order establishes the order of all seven fields.
    if not outline._text(row(1), api, r"HEPIN\|Originator\|Volume", 52):
        return []
    top = _components(row(2), (r"HE\d{6}", r"[A-Z]{2,5}", r"[A-Z0-9]{2,5}"), api)
    bottom = _components(row(3), (r"[A-Z0-9]{2,6}", r"[A-Z]{2}", r"[A-Z]{2}", r"[0-9]{4,6}"), api)
    if not top or not bottom:
        return []
    code = join((top, bottom), "-")
    result = [hit("drawing_id", code, "Drawing number (two rows of components)", "ocr")]
    issue = _trim(panel, (u, lines[1][0], z, t + round(0.46 * (b - t))))
    if value := outline._text(issue, api, r"[0-9]{1,2}", 82):
        result.append(hit("revision", value, "Revision (above stage code)", "ocr"))
    return result


def read(source, api, *, strokes=False):
    from .recognition import region

    area = (746, 910, 998, 999)
    if strokes:
        image = region(source, area, 5200)
    elif (
        isinstance(source, Image.Image)
        and 3200 <= source.width <= 7800
        and 0.63 <= source.height / source.width <= 0.82
    ):
        image = region(source, area, min(5400, source.width))
    else:
        return []
    ink = image.point(lambda v: 255 if v < 164 else 0)
    if not (paired := _pair(ink)):
        return []
    panel = Panel(image, area, None)
    left, right = paired
    lines = _bands(panel, left)
    if len(lines) == 2:
        if strokes:
            return _read_strokes(panel, api, left, right, lines)
        return _read_project(panel, api, left, right, lines)
    if not strokes and len(lines) == 5:
        return _read_split(panel, api, left, right, lines)
    return []
