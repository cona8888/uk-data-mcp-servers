"""Check divided job numbers and small serials against the ink in a title row."""

from __future__ import annotations

import re

from . import ruled_scans as rules
from .title_block import hit, join

_CORNER = (740, 748, 999, 995)
_DRAWING = re.compile(r"[A-Z]{2,4}-[A-Z]{1,4}[0-9]{3,7}-[0-9]{2,4}-[0-9]{2,5}")


def _separator(ink):
    """Accept a clear blank or a single, short horizontal stroke in the gap."""
    w, h = ink.size
    if not 0.5 * h < w < 2.25 * h:
        return
    centre = ink.crop((2, 0, w - 2, h))
    if not centre.getbbox():
        return " "
    rows = rules.bands(rules.profile(ink), 34)
    cols = rules.bands(rules.profile(ink, True), 18)
    if len(rows) != 1 or len(cols) != 1:
        return
    a, b = rows[0]
    x, z = cols[0]
    if (
        0.25 * h < a < b < 0.78 * h
        and 0.07 * h <= b - a <= 0.25 * h
        and 0.32 * h < z - x < 1.15 * h
        and z - x > 2.3 * (b - a)
    ):
        return "-"


def _tender(panel, start, line):
    """A tender title with a large job number and two smaller drawing groups.

    Confirm the digits both as a row and in three independent crops. Check
    the separators separately because OCR often drops a dash or adds one.
    """
    image = panel.image
    x = round(image.width * (start.left - _CORNER[0]) / (_CORNER[2] - _CORNER[0]))
    y = round(image.height * (start.cy - _CORNER[1]) / (_CORNER[3] - _CORNER[1]))
    if x < 90 or x + 423 > image.width:
        return
    below = rules.rules(image.crop((x - 90, 0, x + 393, image.height)), fraction=0.7, gap=5)
    borders = [b for b in below if 19 < b - y < 52]
    if len(borders) != 1:
        return
    z = borders[0]
    left, top = x - 15, z - 66
    ink = image.crop((left, top, x + 423, z - 9)).point(lambda v: 255 if v < 164 else 0)
    # A dash has a much lower column density than a digit.
    cols = rules.bands(rules.profile(ink, True), 58, 15)
    rows = rules.bands(rules.profile(ink), 16)
    if len(cols) != 3 or len(rows) != 1:
        return
    u, v = rows[0]
    if not 25 <= v - u <= 46 or cols[0][0] < 6 or cols[-1][1] > ink.width - 8:
        return
    gaps = []
    for (_, a), (b, _) in zip(cols, cols[1:]):
        if b - a < 26:
            return
        gaps.append(_separator(ink.crop((a + 6, u, b - 6, v))))
    if gaps[0] != "-" or gaps[1] is None:
        return
    groups = []
    for (a, b), pattern in zip(cols, (r"[0-9]{4,6}", r"[0-9]{2}", r"[0-9]{3,5}"), strict=True):
        rect = (left + a - 5, top + u - 4, left + b + 6, top + v + 5)
        readings = [join(ws, "") for i in range(5) if (ws := panel.line(rect, i))]
        good = [w for w in readings if re.fullmatch(pattern, w.text) and w.confidence >= 68]
        if len(good) < 2 or len({w.text for w in good}) != 1:
            return
        groups.append(max(good, key=lambda w: w.confidence))
    if join(groups, "").text != line or min(w.confidence for w in groups) < 83:
        return
    code = join([join(groups[:2], "-"), groups[2]], gaps[1])
    return hit("drawing_id", code, "Drawing number (tender title)", "ocr")


def _row(words):
    for tender in words:
        if tender.token != "TENDER" or not (750 < tender.left < 875 and 850 < tender.cy < 985):
            continue
        row = sorted(
            (w for w in words if abs(w.cy - tender.cy) < 8 and w.left > tender.left),
            key=lambda w: w.left,
        )
        if not (
            4 <= len(row) <= 6
            and row[0].token in {"DRAWING", "ORAWING"}
            and row[0].confidence >= 80
            and re.fullmatch(r"[0-9]{4,6}", row[1].text)
            and row[1].confidence >= 88
            and row[1].left - row[0].right > 12
        ):
            continue
        if re.fullmatch(r"[0-9\-~–—]+", join(row[1:], "").text):
            yield row[1], "".join(w.token for w in row[1:])


def _issue_cell(ws, value, rev):
    """Require the number and revision in adjacent columns under their headings."""
    heading = [w for w in ws if 6 < value.cy - w.cy < 21]
    if not any(
        w.token in {"REV", "REVISION"} and abs(w.left - rev["bbox"][0]) < 18 for w in heading
    ):
        return False
    if not any(
        w.token == "NO" and 0 <= value.left - w.left < 28 and w.confidence >= 55 for w in heading
    ):
        return False
    if not any(
        w.token in {"ING", "WING", "DRAWING", "DRAWINGS"} and 4 < value.left - w.left < 34
        for w in heading
    ):
        return False
    x = rev["bbox"][0]
    return (
        6 < x - value.right < 40
        and any(
            w.text == rev["value"] and abs(w.left - x) <= 3 and abs(w.cy - value.cy) <= 3
            for w in ws
        )
        and not any(
            abs(w.cy - value.cy) < 4 and value.left - 25 < w.left < x - 3 and w.token and w != value
            for w in ws
        )
    )


def read(source, api, words, hits):
    from .recognition import region, tess_words

    revisions = [h for h in hits if h["key"] == "revision"]
    if not revisions:
        rows = list(_row(words))
        if len(rows) == 1:
            frame = rules.Panel(
                region(source, _CORNER, 4720), _CORNER, lambda *args: tess_words(api, *args)
            )
            return _tender(frame, *rows[0])
    if len(revisions) != 1:
        return
    values = [w for w in words if w.left > 774 and w.cy > 860 and _DRAWING.fullmatch(w.text)]
    if len(values) != 1 or values[0].confidence < 65:
        return
    value = values[0]
    if not _issue_cell(words, value, revisions[0]):
        return
    x, y = round(value.left), round(value.cy)
    rect = (x - 42, y - 30, min(997, revisions[0]["bbox"][2] + 15), min(1000, y + 27))
    checks = []
    for edge in (5200, 6550):
        row = tess_words(api, region(source, rect, edge), rect)
        found = [w for w in row if _DRAWING.fullmatch(w.text)]
        if len(found) != 1 or found[0].text != value.text or abs(found[0].cy - value.cy) > 3:
            return
        checks.append(found[0])
    if min(w.confidence for w in checks) >= 72 and max(w.confidence for w in checks) >= 81:
        return hit("drawing_id", value, "Drawing number (issue row)", "ocr")
