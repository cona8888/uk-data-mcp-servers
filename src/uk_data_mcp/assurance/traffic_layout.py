"""Transverse measurements in scanned traffic-management general arrangements.

Use only an independently labelled, paginated drawing. The line indicates
direction and supports the caption. Never convert a line length to a distance.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict

from PIL import Image, ImageStat

from . import ruled_scans as rules
from . import scan_callouts as ink
from . import title_ink
from .dimensions import _candidate
from .title_block import Word, hit, join

_SIZE = re.compile(r"\d\.\d{2}m")


def paginated(words):
    """Limit this path to a scan with just a native page footer."""
    if len(words) != 4 or not all(935 < w.cy < 997 and 2 < w.height < 32 for w in words):
        return False
    first, current, of, total = sorted(words, key=lambda w: w.left)
    return (
        first.token == "PAGE"
        and of.token == "OF"
        and all(abs(w.cy - first.cy) < 0.4 * first.height for w in words)
        and all(re.fullmatch("[1-9][0-9]{0,4}", v.text) for v in (current, total))
        and int(current.text) <= int(total.text)
    )


def _arrangement(words):
    """The context for interpreting transverse measurements comes from the title."""
    for a, b in (("TRAFFIC", "MANAGEMENT"), ("GENERAL", "ARRANGEMENT")):
        pair = sorted((w for w in words if w.token in (a, b)), key=lambda w: w.left)
        if len(pair) != 2 or [w.token for w in pair] != [a, b]:
            return False
        left, r = pair
        if not (
            min(w.confidence for w in pair) >= 85
            and 0 < r.left - left.right < 12
            and abs(left.cy - r.cy) < 0.35 * left.height
            and 820 < left.cx < r.cx < 965
        ):
            return False
        if any(
            w not in pair and abs(w.cy - left.cy) < 0.5 * left.height and w.token for w in words
        ):
            return False
    return True


def _identifiers(records):
    """Require the drawing cell and the issue to repeat under their own headings."""
    readings = []
    for words in records:
        codes = [w for w in words if title_ink._DRAWING.fullmatch(w.text)]
        issues = [
            w for w in words if w.left > 935 and w.cy > 932 and re.fullmatch(r"\d{1,2}", w.text)
        ]
        if (
            len(codes) != 1
            or len(issues) != 1
            or issues[0].confidence < 85
            or codes[0].confidence < 65
        ):
            return []
        rev = hit("revision", issues[0], "Revision", "ocr")
        if not title_ink._issue_cell(words, codes[0], rev):
            return []
        readings.append((codes[0], rev))
    if len(readings) != 2 or len({(a.text, b["value"]) for a, b in readings}) != 1:
        return []
    code, version = max(readings, key=lambda t: t[0].confidence)
    if code.confidence < 75:
        return []
    return [hit("drawing_id", code, "Drawing number (issue row)", "ocr"), version]


def _positions(image):
    """Find short decimal strings on a gently inclined baseline."""
    with image.crop((0, 0, image.width, round(0.81 * image.height))) as field:
        parts = ink._fragments(field)
    by_col = defaultdict(list)
    for p in parts:
        by_col[p[0] // 12].append(p)
    for row in ink._groups(parts):
        if len(row) not in (3, 4):
            continue
        a, t, r, b = row[0]
        h = b - t
        if not (
            13 <= h <= 25 and 0.41 * h < r - a < 0.9 * h and 0.18 * h < row[1][0] - r < 0.82 * h
        ):
            continue
        if len(row) == 3:
            # At a steeper slope the lowercase m can fall outside the
            # numeric baseline. Check the original ink before any OCR.
            end = row[-1][2]
            ext = [
                p
                for col in (end // 12, end // 12 + 1)
                for p in by_col.get(col, ())[:120]
                if 0 <= p[0] - end < 0.4 * h
                and abs(p[3] - row[-1][3]) <= 0.28 * h
                and 0.74 * h < p[2] - p[0] < 1.34 * h
            ]
            if len(ext) != 1:
                continue
            row = row + ext
        a, t, b, z = ink._rect(row)
        slope = math.degrees(math.atan2(row[2][3] - row[0][3], row[2][0] - row[0][0]))
        if 3.1 * h < b - a < 4.6 * h and z - t < 1.7 * h and abs(slope) < 11:
            yield row, (a, t, b, z)


def _straightened(patch, row):
    """Align the printed measurement with its witness line. Require two
    separated, filled line ends on the same side of the offset figure.
    """
    a, t, r, b = row[0]
    slope = math.degrees(math.atan2((row[2][1] + row[2][3] - t - b) / 2, row[2][0] - a))
    base = math.degrees(math.atan2(row[-1][3] - b, row[-1][2] - r))

    def rotate(angle):
        return patch.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)

    def align(angle):
        counts = rules.profile(rotate(angle).point(lambda p: 255 if p < 150 else 0))
        peak = max(counts[47:61])
        return peak, counts.index(peak, 47), angle

    trials = [
        align(i / 2) for i in range(-23, 24) if abs(i / 2 - slope) <= 2.5 or abs(i / 2 - base) < 1.6
    ]
    if not trials:
        return
    peak, y, angle = max(trials)
    if peak < 43 or y < 50:
        return
    upright = rotate(angle)
    line = upright.crop((0, y - 4, 476, y + 5)).point(lambda p: 255 if p < 140 else 0)
    cols = rules.profile(line, True)
    starts = [(x - 238, r - 238) for x, r in rules.bands(cols, 107, 1) if 8 <= r - x <= 31]
    for a, b in starts:
        for left, r in starts:
            if not (16 <= left - b <= 115 and (a > 28 or r < -28)):
                continue
            # Some short offsets have a line only under the trailing
            # unit. Check continuity from the nearer edge of the text.
            low, high = (17, r) if a > 0 else (a, -17)
            if sum(c > 38 for c in cols[238 + low : 238 + high]) < 0.7 * (high - low):
                continue
            return upright, y, angle, low, high


def _decimal(patch, y):
    # Three full digits and the lowercase unit. A gap for the point is
    # insufficient. A printed dot is required near the baseline.
    parts = sorted(
        (p.left, p.top, p.right, p.bottom)
        for p in ink._parts(patch)
        if 170 < p.left < 306 and p.bottom < y - 2 and p.pixels >= 5
    )
    if len(parts) != 5:
        return False
    first, (x, t, r, b), second, third, unit = parts
    return (
        first[2] < x < r < second[0]
        and 1 <= r - x <= 5
        and 1 <= b - t <= 5
        and abs(b - first[3]) <= 3
        and t > first[1] + 0.62 * (first[3] - first[1])
        and all(
            12 < v[3] - v[1] <= 25 and abs(v[3] - first[3]) <= 3 for v in (first, second, third)
        )
        and first[3] - first[1] > unit[3] - unit[1] > 8
    )


def _road_band(patch, left, right):
    """Verify the leader reaches a shaded strip. Bare sign text has no strip."""

    def tone(offset):
        x = 238 + offset
        return ImageStat.Stat(patch.crop((x - 26, 13, x + 26, 56))).median[0]

    towards = 1 if right > 0 else -1
    return tone(-120 * towards) > 240 and all(178 < tone(dx * towards) < 230 for dx in (137, 180))


def _read(image, row, rect, ocr, title):
    from .recognition import PAGE, _turned_box

    a, t, b, z = rect
    x, y = (a + b) // 2, (t + z) // 2
    if not (238 < x < image.width - 238 and 38 < y < image.height - 45):
        return
    result = _straightened(image.crop((x - 238, y - 38, x + 238, y + 45)), row)
    if not result:
        return
    patch, axis, angle, left, right = result
    if not _decimal(patch, axis) or not _road_band(patch, left, right):
        return
    half = (b - a) // 2
    clip = (238 - half - 4, 22, 238 + half + 4, axis - 3)
    panel = rules.Panel(patch.crop(clip), PAGE, ocr)
    readings = [join(ws, "") for k in range(5) if (ws := panel.line((0, 0, *panel.image.size), k))]
    value = ink._vote(readings, _SIZE, threshold=88)
    if (
        not value
        or sum(v.text == value.text and v.confidence >= 81 for v in readings) < 2
        or any(
            v.text != value.text and re.fullmatch(r"\d{1,3}[.,]\d{1,3}m+", v.text, re.I)
            for v in readings
        )
    ):
        return
    panel = rules.Panel(image, PAGE, None)
    word = Word(value.text, *panel.box(rect), value.confidence)
    item = _candidate(
        "width", "Transverse width or offset", word, value.text[:-1], "m", "value", "ocr", ref=title
    )
    if item:
        delta = math.ceil(max(abs(left), abs(right)) * abs(math.sin(math.radians(angle)))) + 6
        rule = ink._evidence(
            panel, (x + left, y + axis - 38 - delta, x + right, y + axis - 38 + delta)
        )
        item.update(
            rotate_ccw=270,
            bbox=_turned_box(item["bbox"], 270),
            line_bbox=_turned_box(rule, 270),
            context="Traffic management general arrangement. Check the leader and offset on the shaded road. Use only for traffic layout review.",
        )
        return item


def inspect(page, api):
    """Check the image and title before attempting rotated figures."""
    import pypdfium2 as pdf

    from .recognition import _scan_image, _struck_serial, region, tess_words

    w, h = page.get_size()
    if not (1.34 < w / h < 1.49 and pdf.raw.FPDFPage_CountObjects(page) == 2):
        return [], []
    bitmap = next(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]), None)
    if bitmap is None or min(bitmap.get_px_size()) < 2450:
        return [], []

    def ocr(*args):
        return tess_words(api, *args)

    with _scan_image(page) as image:
        area = (810, 745, 980, 970)
        heading = ocr(region(image, area, 4620), area, 6)
        if not _arrangement(heading):
            return [], []
        records = [
            ocr(region(image, box, size), box, 11)
            for box, size in [((812, 890, 981, 972), 5280), ((810, 900, 978, 968), 5500)]
        ]
        hits = _identifiers(records)
        if not hits or any(_struck_serial(image, h, 0) for h in hits):
            return [], []
        codes = [w.text for w in heading if title_ink._DRAWING.fullmatch(w.text)]
        if codes != [hits[0]["value"]]:
            return [], []
        with image.transpose(Image.Transpose.ROTATE_270) as vertical:
            positions = list(_positions(vertical))
            if not 2 <= len(positions) <= 16:
                return hits, []
            title = join(
                [
                    w
                    for w in heading
                    if w.token in {"GENERAL", "ARRANGEMENT", "TRAFFIC", "MANAGEMENT"}
                ]
            )
            values = [v for g, rect in positions if (v := _read(vertical, g, rect, ocr, title))]
            return hits, values if len(values) >= 2 else []
