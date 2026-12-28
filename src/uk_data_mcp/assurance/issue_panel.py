"""Re-read a stacked issue box if the page's character map is unusable."""

from __future__ import annotations

import re

from PIL import Image

from . import ruled_scans
from .drawing import drawing_identifier
from .title_block import hit, join, revision

_PANEL = (848, 900, 992, 995)
_CODE = re.compile(
    r"[A-Z0-9]{3,12}-[A-Z0-9]{2,6}-[A-Z0-9]{1,6}-[A-Z0-9]{1,6}-"
    r"[A-Z]{2}-[A-Z]{1,3}-\d{2,6}"
)


def damaged(glyphs, words, aspect):
    """Most selectable glyphs in these PDFs map to isolated punctuation."""
    return (
        0.52 < aspect < 0.86
        and 56 <= len(glyphs) <= 12000
        and len(words) >= 30
        and sum(c.text in "$%/!#@^*" for c in glyphs) > 0.21 * len(glyphs)
        and sum(len(w.token) <= 1 for w in words) > 0.85 * len(words)
        and not any(
            w.token in {"PLAN", "TITLE", "NOTES", "DRAWING", "REVISION", "SECTION"} for w in words
        )
    )


def _stack(source):
    from .recognition import region

    w, h = source.size if isinstance(source, Image.Image) else source.get_size()
    if not 1.24 < w / h < 1.76:
        return
    patch = region(source, _PANEL, 2650)
    rows = ruled_scans.rules(patch, False, 0.71)
    columns = ruled_scans.rules(patch, True, 0.60)
    if len(rows) != 5 or len(columns) < 2:
        return
    if (
        not all(0.14 < (b - a) / patch.height < 0.23 for a, b in zip(rows, rows[1:]))
        or columns[-1] - columns[0] < 0.77 * patch.width
    ):
        return
    grid = ruled_scans.Panel(patch, _PANEL, None)
    x, _, right, _ = grid.box((columns[0], 0, columns[-1], 1))
    return [grid.box((0, y, 1, y))[1] for y in rows], x, right


def _row(words, rows):
    # From bottom to top, look for drawing number, status, issue and job cells.
    positions, left, right = rows
    rows = positions
    bottom, top = rows[-1], rows[-2]
    baseline = (top + bottom) / 2
    labels = [w for w in words if top < w.cy < baseline - 1]
    numbers = [w for w in words if baseline - 1 <= w.cy < bottom and left + 3 < w.cx < right - 3]
    drawing = [w for w in labels if w.token == "DRAWING" and w.confidence >= 85]
    if len(drawing) != 1 or not any(
        w.token in {"N", "NO", "NR", "NUMBER"} and 0 < w.cx - drawing[0].right < 9 for w in labels
    ):
        return
    if not 1 <= len(numbers) <= 4:
        return
    code = join(sorted(numbers, key=lambda w: w.left), "")
    headings = [w for w in words if rows[1] < w.cy < rows[2] and w.confidence >= 65]
    keys = ("JOB", "REVISION", "SUITABILITY")
    headings_by_name = {w.token: w for w in headings}
    if any(sum(w.token == key for w in headings) != 1 for key in keys):
        return
    job, rev, suit = (headings_by_name[v] for v in ("JOB", "REVISION", "SUITABILITY"))
    if not (job.cx < rev.cx < suit.cx and abs(suit.cy - rev.cy) < 3 and abs(job.cy - rev.cy) < 3):
        return
    same = [
        w
        for w in headings
        if w.text == code.text.split("-")[0]
        and w.confidence >= 80
        and abs(w.cx - job.cx) < 10
        and 3 < w.cy - job.cy < 14
    ]
    issue = [
        w
        for w in headings
        if abs(w.cx - rev.cx) < 7
        and 3 < w.cy - rev.cy < 14
        and revision(w.text)
        and re.fullmatch(r"[A-Z]\d{2,3}", w.text)
    ]
    if len(issue) != 1:
        return
    # Retain the separate revision even when a broken final separator or
    # unreadable job number invalidates the much longer drawing reference.
    valid = bool(len(same) == 1 and _CODE.fullmatch(code.text) and drawing_identifier(code.text))
    return code, issue[0], valid


def _combine(rows):
    if len(rows) < 2 or len({v.text for _, v, _ in rows}) != 1:
        return []
    rev = max((v for _, v, _ in rows), key=lambda w: w.confidence)
    if rev.confidence < 74:
        return []
    values = [("revision", "Revision (separate suitability cell)", rev)]
    codes = [c for c, _, ok in rows if ok and c.confidence >= 54]
    # Require consistency across all legible, complete alternatives,
    # even an otherwise plausible one with a different job prefix.
    all_codes = {c.text for c, _, _ in rows if c.confidence >= 45 and _CODE.fullmatch(c.text)}
    if len(codes) >= 2 and len(all_codes) == 1:
        best = max(codes, key=lambda w: w.confidence)
        if best.confidence >= 64:
            values.insert(0, ("drawing_id", "Drawing number (job prefix checked)", best))
    result = []
    for key, label, word in values:
        item = hit(key, word, label, "ocr")
        item["review_required"] = True
        result.append(item)
    return result


def read(source, api):
    from .recognition import region, tess_words

    rows = _stack(source)
    if not rows:
        return []
    found = []
    for edge in (5350, 6100, 6800):
        words = tess_words(api, region(source, _PANEL, edge), _PANEL)
        if pair := _row(words, rows):
            found.append(pair)
    return _combine(found)
