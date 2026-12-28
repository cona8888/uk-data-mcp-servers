"""Verify a two-line, seven-component title number against the rendered ink.

An embedded OCR layer can lose the underscore in a location, or read a
zero as O. Use the label geometry to frame the cells, then read the printed
characters. Neither the project reference nor a revision history supplies
a missing component.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .ruled_scans import Panel, _values, bands, profile
from .title_block import hit, join, revision


def compatible(doubtful, checked):
    """Withhold the revision if a prefix or any legible digit disagrees.

    The character test can veto an ink reading. It never supplies a value.
    """
    return all(
        len(actual) == 3
        and actual[0] == old[0]
        and actual[2] == old[2]
        and (old[1], actual[1]) in {("O", "0"), ("I", "1")}
        for old in doubtful
        for actual in checked
    )


def overprint(words, glyphs):
    """Detect two text layers painted in the same numeric identifier cell.

    Sorting by x interleaves two issue numbers. Even when the repetitions
    look identical, leave the identity for comparison with the visible ink.
    """
    if not {"ORIGINATOR", "TYPE", "ROLE", "NUMBER"} <= {v.token for v in words}:
        return False
    for word in words:
        if not (word.left > 600 and word.cy > 720 and re.fullmatch(r"\d{6,30}", word.text)):
            continue
        if not any(
            v.token == "NUMBER"
            and abs(v.cx - word.cx) < 2 * word.height
            and 0.3 * word.height < abs(v.cy - word.cy) < 2 * word.height
            for v in words
        ):
            continue
        places = sorted(
            v.cx
            for v in glyphs
            if v.text.isdigit()
            and abs(v.cy - word.cy) < 0.22 * word.height
            and word.left <= v.cx <= word.right
        )
        if (
            len(places) == len(word.text)
            and sum(b - a < 0.11 * word.height for a, b in zip(places, places[1:])) >= 3
        ):
            return True
    return False


def undouble(words):
    """Collapse exact overprinted headings only. Never deduplicate a number."""
    fixed = {}
    for i, w in enumerate(words):
        if (
            w.left > 600
            and w.cy > 800
            and w.text[::2] == w.text[1::2]
            and w.text[::2].upper() in {"DRAWING", "NUMBER", "REVISION"}
        ):
            fixed[i] = replace(w, text=w.text[::2])
    axes = [w.cy for w in fixed.values() if w.token == "REVISION"]
    if len(axes) != 1:
        return words
    fixed = {i: w for i, w in fixed.items() if abs(w.cy - axes[0]) < 3}
    if sorted(w.token for w in fixed.values()) != ["DRAWING", "NUMBER", "REVISION"]:
        return words
    return [fixed.get(i, w) for i, w in enumerate(words)]


@dataclass(frozen=True)
class Grid:
    left: float
    right: float
    top: float
    bottom: float
    prefix: str

    def bounds(self, x, y, r, b):
        dx = (self.right - self.left) / 130
        dy = (self.bottom - self.top) / 39
        return (
            round(self.left + x * dx),
            round(self.top + y * dy),
            round(self.left + r * dx),
            round(self.top + b * dy),
        )


def grid(words):
    """Find matching heading columns and the parallel project reference."""
    tail = [v for v in words if v.left > 625 and v.cy > 780]
    if len(tail) > 460:
        return
    labels = [
        v
        for v in tail
        if v.token == "DRAWING"
        and any(
            w.token == "NUMBER" and abs(w.cy - v.cy) < 2 and 0 <= w.left - v.right < 4 for w in tail
        )
    ]
    if len(labels) != 1:
        return
    a = labels[0]
    refs = [
        v
        for v in tail
        if v.token == "PROJECT" and abs(v.cy - a.cy) < 2 and 90 < v.left - a.left < 200
    ]
    base = [
        v
        for v in tail
        if v.token == "LOCATION" and abs(v.left - a.left) < 5 and 26 < v.cy - a.cy < 60
    ]
    if len(base) != 1 or len(refs) != 1:
        return
    ref = refs[0]
    low = base[0]
    step = (low.cy - a.cy) / 39
    if not 2.5 < (ref.left - a.left) / (low.cy - a.cy) < 4.2:
        return
    inner = [v for v in tail if a.left <= v.left < ref.left - 4]
    headings = [w.token for w in inner if abs(w.cy - a.cy - 6 * step) < 2 * step]
    if "PIN" not in headings or not all(
        any(v.endswith(t) for v in headings) for t in ("ORIGINATOR", "VOLUME")
    ):
        return
    lower = [w.token for w in inner if abs(w.cy - low.cy) < 2 * step]
    if not all(any(v.endswith(t) for v in lower) for t in ("TYPE", "ROLE", "NUMBER")):
        return
    items = [
        w
        for w in tail
        if abs(w.left - ref.left) < 4
        and 4 * step < w.cy - a.cy < 13 * step
        and re.fullmatch(r"[A-Z]{1,5}\d{3,9}", w.text)
    ]
    if len(items) != 1:
        return
    prefix = [
        w for w in inner if abs(w.left - a.left) < 5 and abs(w.cy - a.cy - 15 * step) < 3 * step
    ]
    if len(prefix) != 1 or prefix[0].text != items[0].text:
        return
    top = [w for w in inner if abs(w.cy - prefix[0].cy) < 2 * step and w.token]
    if len(top) != 3:
        return
    issue = [
        v
        for v in tail
        if abs(v.left - ref.left) < 5
        and v.token.lstrip("I").startswith("REVI")
        and 19 * step < v.cy - a.cy < 32 * step
    ]
    if len(issue) != 1:
        return
    g = Grid(
        a.left,
        ref.left - 1,
        a.cy,
        low.cy,
        join(sorted(top, key=lambda w: w.left), "-").text.replace("--", "-"),
    )
    if max(g.bounds(132, 27, 160, 42)) > 999:
        return
    return g


def original_issue(words, hits):
    """Accept literal 'Orig.' only in an explicit Rev / Date title grid."""
    if any(v["key"] == "revision" for v in hits):
        return
    numbers = [v for v in hits if v["key"] == "drawing_id" and v["method"] == "layout"]
    if len(numbers) != 1:
        return
    x, y, r, b = numbers[0]["bbox"]
    if not (x > 590 and y > 800):
        return
    row = [w for w in words if w.left > r and abs(w.cy - (y + b) / 2) < b - y and w.token]
    row.sort(key=lambda w: w.left)
    if len(row) != 2 or row[0].token != "REV" or row[1].text.lower() != "orig.":
        return
    if (
        row[1].left - row[0].right > 18
        or row[0].left - r > 65
        or not any(
            v.token == "DATE" and abs(v.left - row[0].left) < 2 and b < v.cy < b + 20 for v in words
        )
    ):
        return
    return hit("revision", row[1], "Revision (original issue)", "layout")


def suffix(words, hits):
    """Look for a separated terminal index before the revision column."""
    issues = [v for v in hits if v["key"] == "revision" and v["method"] == "layout"]
    if len(issues) != 1:
        return
    x, t, _, b = issues[0]["bbox"]
    if not (x > 720 and t > 740 and 4 < b - t < 23):
        return
    row = sorted(
        [
            w
            for w in words
            if w.right < x
            and w.left > x - 210
            and abs(w.cy - (b + t) / 2) < 0.22 * (b - t)
            and w.token
        ],
        key=lambda v: v.left,
    )
    if len(row) < 2:
        return
    code, last = row[-2:]
    if not (
        re.fullmatch(r"\d{5,10}(?:-[A-Z]{2,5}){3,6}", code.text)
        and re.fullmatch(r"\d{3,6}", last.text)
        and 0 < last.left - code.right < 0.6 * code.height
        and 0 < x - last.right < 2.25 * code.height
        and 0.8 * code.height < last.height < 1.25 * code.height
        and any(
            w.token == "DRAWING"
            and abs(w.left - code.left) < code.height
            and 0 < code.top - w.cy < 2 * code.height
            for w in words
        )
    ):
        return
    return code, last


def confirm_suffix(parts, crop, ocr):
    # The gap could be a space, a hyphen or an unrelated column. Demand
    # the complete printed text twice, including the separator.
    first, last = parts
    rect = (
        round(first.left) - 3,
        round(first.top) - 3,
        round(last.right) + 4,
        min(1000, round(last.bottom) + 3),
    )
    if max(rect) > 1000:
        return []
    part = Panel(crop(rect), rect, ocr)
    match = _values(part, (0, 0, *part.image.size), re.escape(first.text + "-" + last.text), 83)
    return [hit("drawing_id", match, "Drawing number (verified suffix)", "ocr")] if match else []


def _location(panel):
    """Read the digit pair inside a letter-bounded sublocation independently."""
    image = panel.image
    ink = image.point(lambda v: 255 if v < 150 else 0)
    cols = bands(profile(ink, True), 23)
    # 5 letters/digits, underscore at baseline (below the projection
    # threshold), 4 more characters, type, role and a five-digit serial.
    if len(cols) != 18 or not (
        0.18 * image.width < cols[5][0] < 0.27 * image.width
        and cols[9][0] - cols[8][1] > 0.033 * image.width
    ):
        return
    left, right = cols[6][0] - 1, cols[7][1] + 1
    if not (cols[5][1] <= left < right <= cols[8][0]):
        return
    narrow = _values(panel, (left, 0, right, image.height), r"\d{2}", 78, variants=(0, 1, 2, 3))
    if not narrow:
        return
    found = []
    for variant in (0, 2, 1, 4):
        words = panel.line((0, 0, *image.size), variant)
        if not words:
            continue
        line = join(words, "")
        m = re.fullmatch(r"([A-Z]{4}\d_[A-Z])([O0-9]{2})([A-Z]-[A-Z]{2}-[A-Z]{2}-\d{5})", line.text)
        if not m or line.confidence < 30:
            continue
        # Only the tightly cropped digits may supply those characters.
        # A contradictory digit or a different code invalidates the read.
        if any(a != b and (a, b) != ("O", "0") for a, b in zip(m[2], narrow.text, strict=True)):
            return
        found.append(
            replace(
                line,
                text=m[1] + narrow.text + m[3],
                confidence=min(narrow.confidence, line.confidence),
            )
        )
    if (
        len(found) >= 2
        and len({v.text for v in found}) == 1
        and max(v.confidence for v in found) >= 65
        and (sum(v.confidence >= 60 for v in found) >= 2 or len(found) >= 3)
    ):
        return max(found, key=lambda v: v.confidence)


def read(g, crop, ocr):
    def panel(*area):
        box = g.bounds(*area)
        return Panel(crop(box), box, ocr)

    result = []
    rev = panel(132, 27, 160, 42)
    value = _values(rev, (0, 0, *rev.image.size), r"[A-Z]\d{2}", 65, variants=(0, 1, 2, 3))
    if value and revision(value.text):
        result.append(hit("revision", value, "Revision (verified cell)", "ocr"))
    top = panel(1, 10, 125, 21)
    first = _values(
        top, (0, 0, *top.image.size), r"[A-Z]{1,5}\d{3,9}-[A-Z0-9]{2,6}-[A-Z0-9]{2,6}", 75
    )
    if first and first.text == g.prefix and (bottom := _location(panel(1, 22, 126, 37))):
        result.append(
            hit("drawing_id", join([first, bottom], "-"), "Drawing number (verified rows)", "ocr")
        )
    return result
