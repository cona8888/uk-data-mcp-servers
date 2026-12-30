"""Read a two-line highway identifier next to an individually ruled Rev cell.

The four groups of the location are separated by printed underscores.
Only accept visible separators and corroborated cell readings. The
drawing issue is read independently of the history and the identifier.
"""

from __future__ import annotations

import re

from . import ruled_scans as scan
from .title_block import drawing_number, hit, join, revision

AREA = (838, 899, 998, 996)
EDGE = 5750


def _frames(image):
    levels = scan.rules(image, fraction=0.58)
    if len(levels) > 10:
        return
    for top, base in zip(levels, levels[1:]):
        height = base - top
        if not 132 < height < 226:
            continue
        cols = scan.rules(image.crop((0, top, image.width, base)), True, 0.9)
        if not 3 <= len(cols) <= 7:
            continue
        for left, divider, end in zip(cols, cols[1:], cols[2:]):
            if (
                3.0 < (divider - left) / height < 3.55
                and 0.44 < (end - divider) / height < 0.60
                and 0 < left
                and end < image.width
            ):
                yield left, top, divider, base, end


def _labels(panel, frame):
    left, top, divider, base, _ = frame
    x, y, r, b = panel.box((left, top, divider, base))
    words = panel.ocr(panel.image, panel.bounds, 11)
    if not 12 <= len(words) <= 140:
        return False

    def has(pattern, cx, cy):
        return (
            sum(
                abs((w.cx - x) / (r - x) - cx) < 0.047
                and abs((w.cy - y) / (b - y) - cy) < 0.048
                and re.fullmatch(pattern, w.token) is not None
                for w in words
            )
            == 1
        )

    return all(
        has(*q)
        for q in (
            ("DRAWING", 0.075, 0.105),
            ("NUMBER", 0.19, 0.105),
            ("REV", 1.046, 0.094),
            ("PIN", 0.29, 0.23),
            ("ORI?GINATOR", 0.47, 0.24),
            ("VOLUME", 0.77, 0.24),
            ("LOCATION", 0.08, 0.89),
            ("TYPE", 0.64, 0.89),
            ("[I1]?ROLE", 0.75, 0.89),
            ("NUMBER", 0.895, 0.89),
        )
    )


def _underline(ink, lower):
    """Require an isolated low stroke spanning each inter-component gap."""
    for (_, _, a, b), (u, _, _, _) in zip(lower, lower[1:]):
        if not 13 < u - a < 36:
            return False
        area = ink.crop((a - 2, b + 1, u + 2, b + 10))
        rows = scan.bands(scan.profile(area), 166)
        if len(rows) != 1 or not 1 <= rows[0][1] - rows[0][0] <= 5:
            return False
    return True


def _hyphen(ink, rect):
    x, t, r, b = rect
    rows = scan.bands(scan.profile(ink.crop(rect)), 75)
    return bool(
        4 <= r - x <= 14
        and len(rows) == 1
        and rows[0][1] - rows[0][0] <= 5
        and 0.31 < (rows[0][1] + rows[0][0]) / 2 / (b - t) < 0.72
    )


def _parts(ink, frame):
    left, top, divider, base, end = frame
    margin = 7
    x, y = left + margin, top + margin
    cell = ink.crop((x, y, divider - margin, base - margin))
    rows = [(a, b) for a, b in scan.bands(scan.profile(cell), 3) if 25 < b - a < 49]
    if len(rows) != 2:
        return
    groups = []
    for a, b in rows:
        columns = scan.bands(scan.profile(cell.crop((0, a, cell.width, b)), True), 7)
        groups.append([(x + i, y + a, x + j, y + b) for i, j in columns])
    high, low = groups
    if len(high) != 17 or not all(_hyphen(ink, high[i]) for i in (8, 12, 16)):
        return
    if not all(12 < u[2] - u[0] < 36 for u in high[0:3:2] + high[9:12] + high[13:16]):
        return

    def merged(group):
        return group[0][0], group[0][1], group[-1][2], group[-1][3]

    upper = [merged(high[:8]), merged(high[9:12]), merged(high[13:16])]
    lower = []
    for a, t, b, v in low:
        if lower and a - lower[-1][2] <= 12:
            lower[-1] = (lower[-1][0], t, b, v)
        else:
            lower.append((a, t, b, v))
    if len(lower) != 5 or not _underline(ink, lower[:4]):
        return
    if not (
        lower[3][2] + 18 < lower[4][0]
        and _hyphen(ink, next(q for q in low if q[0] == lower[-1][0]))
    ):
        return
    if not (abs(lower[0][0] - upper[0][0]) < 5 and 6 < lower[0][1] - upper[0][3] < 19):
        return
    return upper + lower


def _twice(panel, rect, pattern, minimum=80, *, pad=0):
    """Two consistent, full runs. A competing well-formed reading vetoes the field."""
    x, y, r, b = rect
    seen = []
    readings = set()
    for variant in (0, 1, 3):
        words = panel.line((x - pad, y - 2, r + pad, b + 2), variant)
        if words:
            w = join(words, "")
            if re.fullmatch(pattern, w.text, re.ASCII):
                readings.add(w.text)
                if w.confidence is not None and w.confidence >= minimum:
                    seen.append(w)
    if len(seen) >= 2 and len(readings) == 1:
        return min(seen, key=lambda w: w.confidence)


def _fields(panel, frame, parts):
    left, top, divider, base, end = frame
    issue = scan._trim(panel.image, (divider + 7, top + 43, end - 7, base - 10))
    if not issue or not 24 < issue[3] - issue[1] < 48:
        return []
    version = _twice(panel, issue, r"[A-Z]\d{2}", 76)
    if not version or not revision(version.text):
        return []
    patterns = (
        r"[A-Z]{2}\d{6}",
        r"[A-Z]{3}",
        r"[A-Z]{3}",
        r"[A-Z]\d{1,4}",
        r"[A-Z]{2}",
        r"[A-Z]{2}",
        r"[A-Z]",
        r"-DR-[A-Z]{1,2}-\d{4,6}",
    )
    fields = []
    for i, (rect, pattern) in enumerate(zip(parts, patterns, strict=True)):
        w = _twice(panel, rect, pattern, 78 if 3 <= i <= 6 else 80, pad=int(i in (0, 3)))
        if not w:
            return []
        fields.append(w)
    number = (
        "-".join(w.text for w in fields[:3])
        + "-"
        + "_".join(w.text for w in fields[3:7])
        + fields[-1].text
    )
    if not drawing_number(number):
        return []
    return [
        hit("drawing_id", join(fields), "Drawing number (printed cells)", "ocr", value=number),
        hit("revision", version, "Revision", "ocr"),
    ]


def read(image, ocr):
    frames = list(_frames(image))
    if len(frames) != 1:
        return []
    frame = frames[0]
    parts = _parts(image.point(lambda p: 255 if p < 148 else 0), frame)
    if not parts:
        return []
    panel = scan.Panel(image, AREA, ocr)
    if not _labels(panel, frame):
        return []
    return _fields(panel, frame, parts)
