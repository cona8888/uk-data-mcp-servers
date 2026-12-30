"""Verify a two-line, seven-component title number against the rendered ink.

An embedded OCR layer can lose the underscore in a location, or read a
zero as O. Use the label geometry to frame the cells, then read the printed
characters. Neither the project reference nor a revision history supplies
a missing component.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .ruled_scans import Panel, _trim, _values, bands, profile, rules
from .title_block import drawing_number, hit, join, reliable, revision


def _letter_digits(crop, ocr, bounds, count):
    """Read the letter and numeric run independently, without substituting glyphs."""
    if min(bounds) < 0 or max(bounds) > 1000 or not 2 <= count <= 5:
        return
    image = crop(bounds, 5300)
    panel = Panel(image, bounds, ocr)
    rect = _trim(image, (0, 0, *image.size))
    if not rect:
        return
    x, y, end, b = rect
    ink = image.crop(rect).point(lambda p: 255 if p < 140 else 0)
    columns = bands(profile(ink, True), 16)
    if len(columns) != count + 1 or any(not 0.17 < (j - i) / (b - y) < 0.95 for i, j in columns):
        return
    first = (x + columns[0][0], y, x + columns[0][1], b)
    chars = []
    for variant in (0, 1, 2, 4):
        words = panel.line(first, variant, mode=10)
        if len(words) == 1 and re.fullmatch("[A-Z]", words[0].text) and reliable(words[0], 70):
            chars.append(words[0])
    if len(chars) < 2 or len({w.text for w in chars}) != 1:
        return
    digits = _values(
        panel, (x + columns[1][0], y, end, b), rf"\d{{{count}}}", 85, variants=(0, 1, 2, 3)
    )
    if digits:
        return join([min(chars, key=lambda w: w.confidence), digits], "")


def _direction_grid(words):
    """Recognise the title variant with empty section fields and a PW stage below the issue."""
    if not 18 <= len(words) <= 225:
        return
    area = [w for w in words if w.left > 767 and w.cy > 872 and w.token]
    revisions = [w for w in area if w.token == "REVISION" and w.left > 903 and reliable(w, 78)]
    if len(revisions) != 1:
        return
    rev = revisions[0]

    def line(offset):
        return sorted((w for w in area if abs(w.cy - rev.cy - offset) < 2.2), key=lambda w: w.left)

    if [w.token for w in line(0)] != ["DRAWING", "NUMBER", "REVISION"]:
        return
    top = line(6)
    if [w.token for w in top] != ["PROJECT", "ORIGINATOR", "VOLUME"] or not all(
        reliable(w, 75) for w in top
    ):
        return
    end = line(21)
    if [w.token for w in end] != ["PW", "STAGE", "CODE"] or abs(end[0].left - rev.left) > 3:
        return
    bottom = line(34)
    if (
        len(bottom) != 7
        or bottom[0].token != "SECTION"
        or bottom[3].token != "DIRECTION"
        or bottom[5].token != "ROLE"
        or bottom[-1].token != "NUMBER"
    ):
        return
    issue = line(9.5)
    first, last = line(13.5), line(26.6)
    if len(issue) != 1 or len(first) != 3 or len(last) != 4:
        return
    item = issue[0]
    if not (
        end[0].left < item.cx < end[-1].right
        and item.height > 1.3 * rev.height
        and item.bottom < end[0].top
        and re.fullmatch(r"[A-Z][A-Z0-9]{2,3}", item.text)
    ):
        return
    cells = first + last
    if any(
        not re.fullmatch(pattern, w.text) or not reliable(w, 73)
        for pattern, w in zip(
            (
                r"[A-Z]{2}\d{5,8}",
                r"[A-Z]{2,5}",
                r"[A-Z]{2,5}",
                r"[A-Z0-9]{2,5}",
                r"DR",
                r"[A-Z]{1,2}",
                r"\d{4,7}",
            ),
            cells,
            strict=True,
        )
    ):
        return
    if not (
        abs(first[0].left - top[0].left) < 3
        and first[0].height > 1.25 * top[0].height
        and all(abs(a.cx - b.cx) < 3 for a, b in zip(top[1:] + bottom[3:], cells[1:], strict=True))
        and all(v.right < rev.left for v in cells)
        and all(a.right < b.left for values in (first, last) for a, b in zip(values, values[1:]))
    ):
        return
    return cells, item


def direction_pair(words, crop, ocr):
    """Re-read every part at a second scale, then isolate the issue above the stage code."""
    if not (main := _direction_grid(words)):
        return []
    window = (789, 910, 988, 982)
    other = _direction_grid(ocr(crop(window, 5900), window, 11))
    if not other:
        return []
    cells, value = main
    if any(
        a.text != b.text or abs(a.cx - b.cx) > 2 or abs(a.cy - b.cy) > 2
        for a, b in zip(cells, other[0], strict=True)
    ):
        return []
    if abs(value.cx - other[1].cx) > 2 or abs(value.cy - other[1].cy) > 2:
        return []
    code = join(cells, "-")
    if not drawing_number(code.text) or not reliable(code, 83):
        return []
    result = [hit("drawing_id", code, "Drawing number (printed cells)", "ocr")]
    centre = round(value.cx)
    y = round(value.cy)
    bounds = (centre - 9, y - 6, centre + 9, y + 6)
    issue = _letter_digits(crop, ocr, bounds, 2)
    if not issue or not revision(issue.text):
        return result
    if any(
        a.text[0] != issue.text[0]
        or any(k.isdigit() and k != q for k, q in zip(a.text, issue.text))
        or (len(a.text) != 3 and reliable(a, 40))
        for a in (value, other[1])
    ):
        return result
    if issue.text not in {value.text, other[1].text}:
        # A complete printed code must also be observed in one wider line.
        third = ocr(crop(window, 5200), window, 6)
        matches = [w for w in third if abs(w.cy - value.cy) < 3 and abs(w.cx - value.cx) < 4]
        if len(matches) != 1 or not reliable(matches[0], 56) or matches[0].text != issue.text:
            return result
    result.append(hit("revision", issue, "Revision (above stage code)", "ocr"))
    return result


def _drawing_rows(words):
    """Read the seven components in a table with the revision underneath."""
    if not 15 <= len(words) <= 230:
        return
    panel = [w for w in words if w.left > 805 and w.cy > 820]
    locations = [w for w in panel if w.token == "LOCATION" and reliable(w, 85)]
    if len(locations) != 1:
        return
    loc = locations[0]

    def row(offset, limit=3):
        return sorted(
            (w for w in panel if abs(w.cy - loc.cy - offset) < limit and w.text != "|"),
            key=lambda w: w.cx,
        )

    for offset, names in (
        (-46, "DRAWING NUMBER"),
        (-38, "PROJECT ORIGINATOR VOLUME"),
        (0, "LOCATION TYPE ROLE NUMBER"),
        (18, "SUITABILITY SUITABILITY DESCRIPTION REVISION"),
    ):
        cells = row(offset)
        if offset == -46:
            # Check the short heading at the left of the box. A separate
            # annotation can be level with it on a neighbouring panel.
            cells = [w for w in cells if loc.cx - 48 < w.cx < loc.cx + 2]
        if [w.token for w in cells] != names.split() or any(
            not reliable(w, 60 if w.token == "ORIGINATOR" else 75) for w in cells
        ):
            return
    top, base = row(-27), row(-11)
    if len(top) != 6 or len(base) != 3 or any(v.text != "-" for v in top[1::2]):
        return
    project, origin, volume = top[::2]
    where, types, number = base
    if (
        not re.fullmatch(r"[A-Z]{2}\d{5,8}", project.text)
        or any(not re.fullmatch("[A-Z]{2,5}", v.text) for v in (origin, volume))
        or not re.fullmatch(r"[A-Z$]\d{2,5}", where.text)
        or not re.fullmatch(r"-DR-[A-Z]{1,2}-", types.text)
        or not re.fullmatch(r"\d{4,7}", number.text)
        or any(not reliable(w, 80) for w in (project, origin, volume, types, number))
        or any(abs(a.cx - b.cx) > 4 for a, b in zip(top[::2], row(-38), strict=True))
        or abs(where.cx - loc.cx) > 4
        or abs(number.cx - row(0)[-1].cx) > 4
        or not where.right < types.left < types.right < number.left
    ):
        return
    issue = row(18)[-1]
    values = row(29)
    if (
        len(values) != 6
        or [w.token for w in values[:-1]] != ["A", "APPROVED", "FOR", "STAGE", "COMPLETE"]
        or abs(values[-1].cx - issue.cx) > 3
        or not re.fullmatch("[A-Z][0-9OI][0-9]?", values[-1].text.upper())
    ):
        return
    return [project, origin, volume, where, types, number], loc, issue, values[-1]


def printed_pair(words, crop, ocr):
    """Check the full table twice and re-read both short cells as separate runs."""
    if not (first := _drawing_rows(words)):
        return []
    area = (806, 850, 994, 989)
    if not (second := _drawing_rows(ocr(crop(area, 7700), area, 11))):
        return []
    parts, loc, rev, _ = first
    if any(
        abs(a.cx - b.cx) > 2 or abs(a.cy - b.cy) > 2 or (i != 3 and a.text != b.text)
        for i, (a, b) in enumerate(zip(parts, second[0], strict=True))
    ):
        return []
    where = _letter_digits(
        crop, ocr, (loc.cx - 16, loc.cy - 16.5, loc.cx + 16, loc.cy - 3), len(parts[3].text) - 1
    )
    issue = _letter_digits(crop, ocr, (rev.cx - 9, rev.cy + 5, rev.cx + 9, rev.cy + 16), 2)
    if not where or not issue:
        return []
    for cells, _, _, version in (first, second):
        # A dollar sign only permits a second look. It cannot supply an S.
        if where.text != cells[3].text and not (
            cells[3].text == "$" + where.text[1:] and where.text.startswith("S")
        ):
            return []
        raw = version.text.upper()
        if len(raw) < 3:
            if reliable(version, 35) or raw[0] != issue.text[0]:
                return []
            if raw[1] != issue.text[1] and (raw[1], issue.text[1]) != ("O", "0"):
                return []
            continue
        if raw != issue.text and not compatible([raw], [issue.text]):
            return []
    if issue.text not in {first[-1].text, second[-1].text} and (
        max(len(first[-1].text), len(second[-1].text)) < 3
        or not _confirm_issue(crop, ocr, rev, issue.text)
    ):
        return []
    project, origin, volume, _, types, number = parts
    code = "-".join(w.text for w in (project, origin, volume, where)) + types.text + number.text
    if not drawing_number(code) or not revision(issue.text):
        return []
    evidence = join([project, origin, volume, where, types, number])
    return [
        hit("drawing_id", evidence, "Drawing number (printed cells)", "ocr", value=code),
        hit("revision", issue, "Revision", "ocr"),
    ]


def _confirm_issue(crop, ocr, rev, code):
    bounds = (rev.cx - 9, rev.cy + 5, rev.cx + 9, rev.cy + 16)
    image = crop(bounds, 5300)
    rect = _trim(image, (0, 0, *image.size))
    if not rect:
        return False
    word = _values(Panel(image, bounds, ocr), rect, r"[A-Z]\d{2}", 55, variants=(0, 1, 2, 3, 4))
    return bool(word and word.text == code)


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


def _frame(words):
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
    return a, low, ref, step, tail, inner


def _printed_rows(words):
    """Read the two baselines between the seven headings, excluding the project reference."""
    if not (frame := _frame(words)):
        return
    a, low, ref, step, _, inner = frame
    for line, expected in (
        (a.cy + 6 * step, ["PIN", "ORIGINATOR", "VOLUME"]),
        (low.cy, ["LOCATION", "TYPE", "ROLE", "NUMBER"]),
    ):
        headings = sorted(
            (w for w in inner if w.token and abs(w.cy - line) < 2 * step),
            key=lambda w: w.left,
        )
        if [w.token for w in headings][-len(expected) :] != expected or not all(
            reliable(w, 70) for w in headings
        ):
            return
    values = sorted(
        (w for w in inner if w.token and a.cy + 9 * step < w.cy < low.cy - 4 * step),
        key=lambda w: w.left,
    )
    top = [w for w in values if abs(w.cy - a.cy - 15 * step) < 3 * step]
    base = [w for w in values if abs(w.cy - low.cy + 9 * step) < 3 * step]
    if (
        len(top) != 3
        or len(base) != 4
        or len(values) != 7
        or not all(reliable(w, 82) for w in [*top, base[0], base[-1]])
        or not all(reliable(w, 25) for w in base[1:3])
        or not all(3 * step < w.height < 11 * step for w in values)
    ):
        return
    parts = [w.text.strip("-") for w in top + base]
    full = "-".join(parts)
    if not re.fullmatch(
        r"[A-Z]{1,5}\d{3,9}-[A-Z0-9]{2,8}-[A-Z0-9]{1,8}-[A-Z0-9]{2,8}-"
        r"[A-Z]{2}-[A-Z]{1,2}-\d{3,7}",
        full,
    ):
        return
    return Grid(a.left, ref.left, a.cy, low.cy, full), top + base


def printed_number(words, check):
    """Confirm a scanned PIN grid in two views plus a separate type/role reading."""
    first = _printed_rows(words)
    if not first:
        return
    g, values = first
    outer = g.bounds(-34, -10, 174, 48)
    if min(outer) < 0 or max(outer) > 1000:
        return
    second = _printed_rows(check(outer, 6200, 11))
    if not second or second[0].prefix != g.prefix or not drawing_number(g.prefix):
        return
    if any(abs(w.cy - v.cy) > 2 or abs(w.left - v.left) > 3 for w, v in zip(values, second[1])):
        return
    # Type and role are very close on the scan. They can be low-confidence
    # individual words. Verify both or the complete run including its dashes.
    bottom = g.bounds(-1, 21, 122, 36)
    row = [v for v in check(bottom, 7500, 7) if v.token]
    if len(row) not in {3, 4} or row[0].text != values[3].text or row[-1].text != values[-1].text:
        return
    if len(row) == 4 and [v.text.strip("-") for v in row[1:3]] != g.prefix.split("-")[4:6]:
        return
    middle = join(row[1:-1])
    if (
        len(row) == 3
        and middle.text != "-" + "-".join(g.prefix.split("-")[4:6]) + "-"
        or not reliable(middle, 83)
        or abs(middle.cy - values[4].cy) > 2
        or abs(middle.cx - join(values[4:6]).cx) > 6
    ):
        return
    confirmed = [*values[:4], middle, values[-1]]
    return hit("drawing_id", join(confirmed), "Drawing number (components)", "ocr", value=g.prefix)


def _pin_parts(words, pin, step):
    """Read the values of an unhyphenated grid, excluding the project reference."""
    x, y = pin.left, pin.cy
    rows = []
    for line, size in [(9, 3), (24, 4)]:
        row = sorted(
            (
                w
                for w in words
                if x - 4 * step < w.cx < x + 119 * step and abs(w.cy - y - line * step) <= 3 * step
            ),
            key=lambda w: w.left,
        )
        if len(row) != size or not all(
            3.9 * step < v.height < 10 * step and reliable(v, 77) for v in row
        ):
            return
        rows.extend(row)
    if not all(
        abs(v.left - x - start * step) < 5 * step
        for v, start in zip(rows, (-5, 30, 61, -1, 52, 66, 88))
    ):
        return
    code = "-".join(w.text for w in rows)
    if drawing_number(code) and re.fullmatch(
        r"HE\d{5,8}-[A-Z0-9]{2,6}-[A-Z0-9]{2,6}-[A-Z0-9]{2,7}_[A-Z0-9]{2,7}-"
        r"[A-Z]{2}-[A-Z]{1,2}-\d{4,7}",
        code,
    ):
        return rows


def pin_cells(words, crop, ocr):
    """A PIN, project reference and revision on separate baselines.

    The project reference must repeat the first component. Read the
    location including its printed underscore twice. Neither a guessed
    separator nor a project reference alone can complete a drawing number.
    """
    if not 16 <= len(words) <= 250:
        return []
    pins = [w for w in words if w.token == "PIN" and w.left > 740 and w.cy > 845]
    if len(pins) != 1:
        return []
    pin = pins[0]
    lower = [
        w
        for w in words
        if w.token == "LOCATION" and abs(w.left - pin.left) < 3 and 23 < w.cy - pin.cy < 47
    ]
    if len(lower) != 1:
        return []
    step = (lower[0].cy - pin.cy) / 34
    x, y = pin.left, pin.cy

    def box(a, b, r, z):
        return round(x + a * step), round(y + b * step), round(x + r * step), round(y + z * step)

    def at(group, key, a, b, threshold=65):
        return [
            w
            for w in group
            if w.token == key
            and abs(w.left - x - a * step) < 5 * step
            and abs(w.cy - y - b * step) < 2.5 * step
            and reliable(w, threshold)
        ]

    if not all(
        at(words, name, a, b)
        for name, a, b in (
            ("HE", -5, 0),
            ("ORIGINATOR", 35, 0),
            ("VOLUME", 63, 0),
            ("PROJECT", 125, -6),
            ("REVISION", 125, 18),
            ("NUMBER", 9, -6),
        )
    ):
        return []
    first = _pin_parts(words, pin, step)
    repeat = [
        w
        for w in words
        if abs(w.left - x - 130 * step) < 5 * step and abs(w.cy - y - 5 * step) < 3 * step
    ]
    if len(repeat) != 1 or not reliable(repeat[0], 80):
        return []
    outer = box(-13, -15, 165, 42)
    if min(outer) < 0 or max(outer) > 1000:
        return []
    if not first:
        # A low confidence location may have lost a short baseline stroke.
        # Never insert one. Require both a complete grid and an independent
        # line reading of the location. Preserve every other component.
        locations = [
            v for v in words if abs(v.left - x) < 4 * step and abs(v.cy - y - 25 * step) < 3 * step
        ]
        if len(locations) != 1 or reliable(locations[0], 77):
            return []
        old = locations[0]
        if not re.fullmatch("[A-Z0-9]{4,14}", old.text):
            return []
        tight = box(-10, 19, 47, 32)
        found = [w for w in ocr(crop(tight, 8200), tight, 7) if w.token]
        if (
            len(found) != 1
            or not reliable(found[0], 78)
            or found[0].token != old.token
            or abs(found[0].cx - old.cx) > 2
            or abs(found[0].cy - old.cy) > 2
        ):
            return []
        first = _pin_parts([v if v != old else found[0] for v in words], pin, step)
        if not first:
            return []
        outer = box(-13, -15, 166, 42)
        if max(outer) > 1000:
            return []
        checked = ocr(crop(outer, 8020), outer, 11)
    else:
        checked = ocr(crop(outer, 6600), outer, 11)
    if repeat[0].text != first[0].text:
        return []
    if not at(checked, "DRAWING", -7, -6, 75) or not at(checked, "NUMBER", 9, -6, 75):
        return []
    if not all(
        at(words, token, a, 34, 0) or at(checked, token, a, 34, 55)
        for token, a in (("LOCATION", 0), ("TYPE", 52), ("ROLE", 67), ("NUMBER", 88))
    ):
        return []
    other = _pin_parts(checked, pin, step)
    if not other or any(
        a.text != b.text or abs(a.cx - b.cx) > 2 or abs(a.cy - b.cy) > 2
        for a, b in zip(first, other)
    ):
        return []
    number = min((join(first, "-"), join(other, "-")), key=lambda w: w.confidence)
    results = [hit("drawing_id", number, "Drawing number (PIN grid)", "ocr")]
    if not at(checked, "REVISION", 125, 18, 75):
        return results
    values = []
    for edge in (5100, 6900):
        rect = box(132, 22, 151, 33)
        panel = Panel(crop(rect, edge), rect, ocr)
        value = _values(
            panel, (0, 0, *panel.image.size), r"[A-Z]\d{2}", 65, variants=(0, 1, 2, 3, 4)
        )
        if not value or not revision(value.text):
            return results
        values.append(value)
    a, b = values
    if a.text != b.text or abs(a.cy - b.cy) > 2 or abs(a.cx - b.cx) > 2:
        return results
    if any(
        abs(w.cx - a.cx) < 9 * step
        and abs(w.cy - a.cy) < 4 * step
        and reliable(w, 70)
        and revision(w.text)
        and w.text != a.text
        for w in [*words, *checked]
    ):
        return results
    results.append(
        hit("revision", min(values, key=lambda w: w.confidence), "Revision (verified cell)", "ocr")
    )
    return results


def grid(words):
    if not (frame := _frame(words)):
        return
    a, low, ref, step, tail, inner = frame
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


def raised_cell(words, hits):
    """A separate issue, beside paper size, above an identified drawing."""
    ids = [v for v in hits if v["key"] == "drawing_id" and v["method"] == "ocr"]
    if len(ids) != 1 or not drawing_number(ids[0]["value"]):
        return
    _, top, right, _ = ids[0]["bbox"]
    heads = [
        w
        for w in words
        if w.token == "REVISION"
        and reliable(w, 85)
        and abs(w.left - right) < 26
        and 40 < top - w.cy < 130
    ]
    if len(heads) != 1:
        return
    head = heads[0]
    h = head.height
    nearby = sorted(
        (
            w
            for w in words
            if w.token and abs(w.cy - head.cy) < 0.4 * h and 0 < head.left - w.left < 7.5 * h
        ),
        key=lambda v: v.left,
    )
    if not 2.5 < h < 6 or [w.token for w in nearby] != ["ORIGINAL", "SIZE"]:
        return
    adjacent = [
        w
        for w in words
        if nearby[0].left < w.cx < nearby[1].right
        and h < w.cy - head.cy < 3 * h
        and re.fullmatch(r"A[0-5lI]", w.text)
    ]
    below = [
        w for w in words if head.left - 1 < w.cx < head.right + 1 and h < w.cy - head.cy < 2.75 * h
    ]
    if len(adjacent) != 1 or len(below) != 1:
        return
    value = below[0]
    if (
        abs(adjacent[0].cy - value.cy) < 0.6 * h
        and 0.8 * h < value.height < 1.8 * h
        and re.fullmatch(r"[A-Z][oO0-9][a-zA-Z0-9]", value.text)
    ):
        return head, value


def _ruled_issue(panel, top, prefix):
    """Find the box edges and check the prefix, suffix and full cell independently."""
    xs, ys = rules(panel.image, True, fraction=0.58), rules(panel.image, fraction=0.56)
    if len(xs) != 2 or len(ys) != 2:
        return
    x, b = xs[0] + 4, xs[1] - 4
    bottom = ys[1] - 4
    if not (ys[0] + 8 < top < bottom - 12 and b - x > 32):
        return
    ink = panel.image.crop((x, top, b, bottom)).point(lambda v: 255 if v < 145 else 0)
    columns = bands(profile(ink, True), 14)
    if (
        len(columns) != 3
        or columns[0][0] < 2
        or columns[-1][1] > ink.width - 2
        or any(not 0.15 * ink.height < end - start < 0.75 * ink.height for start, end in columns)
    ):
        return
    a, z = columns[0]
    letters = [
        w
        for j in (0, 1, 2, 3)
        for w in panel.line((x + a - 1, top, x + z + 1, bottom), j, mode=10)
        if reliable(w, 75) and re.fullmatch("[A-Z]", w.text)
    ]
    if not letters or {w.text for w in letters} != {prefix}:
        return
    digits = _values(
        panel, (x + columns[1][0], top, b, bottom), r"\d{2}", 80, variants=(0, 1, 3, 4)
    )
    if not digits:
        return
    for i, (a, z) in enumerate(columns[1:]):
        checks = [
            w
            for j in (0, 3, 4)
            for w in panel.line((x + a - 1, top, x + z + 1, bottom), j, mode=10)
            if reliable(w, 85) and re.fullmatch(r"\d", w.text)
        ]
        if len(checks) < 2 or {w.text for w in checks} != {digits.text[i]}:
            return
    complete = [join(ws, "") for j in (0, 1, 3, 4) if (ws := panel.line((x, top, b, bottom), j))]
    code = prefix + digits.text
    if code not in {v.text for v in complete} or any(
        re.fullmatch(r"[A-Z]\d{2}", v.text) and v.text != code for v in complete
    ):
        return
    return join([min(letters, key=lambda w: w.confidence), digits], "")


def complete_issue(cell, crop, ocr):
    """Never restore a letter by convention or turn a presumed O into a zero."""
    head, value = cell
    h = head.height
    rect = (
        round(head.left - 0.9 * h),
        round(head.top - h),
        round(head.right + 1.4 * h),
        round(head.bottom + 4 * h),
    )
    if min(rect) < 0 or max(rect) > 1000:
        return
    readings = []
    for edge in (6300, 7700):
        panel = Panel(crop(rect, edge), rect, ocr)
        top = round((value.top - 0.8 - rect[1]) / (rect[3] - rect[1]) * panel.image.height)
        result = _ruled_issue(panel, top, value.text[0])
        if not result or abs(result.cx - value.cx) > 1.5 or abs(result.cy - value.cy) > 1.5:
            return
        if any(c.isdigit() and c != d for c, d in zip(value.text, result.text)):
            return
        readings.append(result)
    if readings[0].text == readings[1].text and revision(readings[0].text):
        return hit(
            "revision",
            min(readings, key=lambda v: v.confidence),
            "Revision (full ruled cell)",
            "ocr",
        )


def printed_issue(words, hits, crop, ocr):
    """Check a small raised cell in scans with Original Size and Revision side by side."""
    if any(v["key"] == "revision" for v in hits):
        return
    ids = [v for v in hits if v["key"] == "drawing_id" and v["method"] == "ocr"]
    if len(ids) != 1 or not re.fullmatch(r"HE\d{5,8}-(?:[A-Z0-9_]+-){5}\d{4,7}", ids[0]["value"]):
        return
    _, top, right, _ = ids[0]["bbox"]
    heads = [
        w
        for w in words
        if w.token == "REVISION"
        and reliable(w, 85)
        and abs(w.left - right) < 25
        and 40 < top - w.cy < 130
    ]
    if len(heads) != 1:
        return
    head = heads[0]
    h = head.height
    adj = sorted(
        [
            v
            for v in words
            if v.token and abs(v.cy - head.cy) < 0.4 * h and 0 < head.left - v.left < 7.5 * h
        ],
        key=lambda v: v.left,
    )
    if not 2.5 < h < 6 or [w.token for w in adj] != ["ORIGINAL", "SIZE"]:
        return
    values = [
        w for w in words if head.left - 1 < w.cx < head.right + 1 and h < w.cy - head.cy < 2.75 * h
    ]
    if len(values) != 1 or not re.fullmatch("[A-Z][oO0][0-9]", values[0].text):
        return
    rect = round(head.left - 1), round(head.cy + h), round(head.right), round(head.cy + 3 * h)
    if min(rect) < 0 or max(rect) > 1000:
        return
    found = []
    for edge in (6800, 8200):
        panel = Panel(crop(rect, edge), rect, ocr)
        width, height = panel.image.size
        if height < 15:
            return
        digits = _values(panel, (0, 0, width, height), r"[A-Z]\d{2}", 65, variants=(0, 1, 2, 3, 4))
        if not digits or digits.text[1] != "0" or digits.text[::2] != values[0].text[::2]:
            return
        # O and zero can look alike. Read both individual digits too.
        ink = panel.image.point(lambda i: 255 if i < 185 else 0)
        cols = bands(profile(ink, True), 16)
        if len(cols) != 3 or cols[0][0] < 2 or cols[-1][1] > width - 2:
            return
        for i, (a, b) in enumerate(cols[1:], 1):
            readings = [
                v
                for j in (0, 2, 4)
                for v in panel.line((a - 1, 0, b + 1, height), j, mode=10)
                if reliable(v, 83)
            ]
            if len(readings) < 2 or any(v.text != digits.text[i] for v in readings):
                return
        found.append(digits)
    if found[0].text == found[1].text and abs(found[0].cx - found[1].cx) < 2:
        return hit(
            "revision",
            min(found, key=lambda v: v.confidence),
            "Revision (beside original size)",
            "ocr",
        )


def issue_by_size(words, hits):
    """Find a raised revision cell beside 'Original Size', above the title."""
    if any(h["key"] == "revision" for h in hits):
        return
    ids = [h for h in hits if h["key"] == "drawing_id" and h["method"] == "layout"]
    if len(ids) != 1:
        return
    x, y, right, _ = ids[0]["bbox"]
    if x < 625 or y < 840:
        return
    labels = [
        w
        for w in words
        if w.token == "REVISION" and right - 28 < w.left < right + 26 and y - 145 < w.cy < y - 35
    ]
    if len(labels) != 1:
        return
    label = labels[0]
    h = label.height
    adjacent = [
        w
        for w in words
        if label.left - 6 * h < w.left < label.left and abs(w.cy - label.cy) < 0.45 * h
    ]
    if "".join(w.token for w in sorted(adjacent, key=lambda w: w.left)) != "ORIGINALSIZE":
        return
    size_left = min(t.left for t in adjacent)
    below = [
        w
        for w in words
        if label.left - 3 < w.left < label.right + 2 and label.cy < w.cy < label.cy + 1.95 * h
    ]
    if len(below) != 1:
        return
    value = below[0]
    if not (
        re.fullmatch(r"[A-Z]\d{2}", value.text)
        and label.cy + h * 0.65 < value.cy
        and label.left - 2 <= value.left <= label.left + h
        and value.right < label.right + 2
        and 0.85 * h <= value.height <= 1.7 * h
        and any(
            re.fullmatch(r"A[0-5]", w.text)
            and size_left <= w.cx < label.left
            and abs(w.cy - value.cy) < h * 0.55
            for w in words
        )
        and any(
            w.token == "SCALE" and size_left <= w.cx < label.left and h < w.cy - value.cy < 2.7 * h
            for w in words
        )
    ):
        return
    return hit("revision", value, "Revision (beside original size)", "layout")


def title_serial(words):
    """Title, Number and Rev cells at the foot of a specimen design."""
    tail = [w for w in words if w.left > 700 and w.cy > 870 and w.token]
    if len(tail) > 150:
        return []
    headings = [
        [w for w in tail if w.text.upper() == name] for name in ("TITLE:", "NUMBER:", "REV:")
    ]
    if any(len(group) != 1 for group in headings):
        return []
    title, number, rev = (g[0] for g in headings)
    if not (
        abs(title.left - number.left) < 3
        and 16 < number.cy - title.cy < 55
        and number.cy > 940
        and abs(number.cy - rev.cy) < 2
        and 55 < rev.left - number.left < 180
        and any(
            w.height > title.height
            and title.cy < w.cy < number.cy - 5
            and title.right < w.left < rev.left
            for w in tail
        )
    ):
        return []
    row = sorted(
        (w for w in tail if w.left > number.left - 3 and w.cy > number.cy + 2), key=lambda w: w.left
    )
    if len(row) != 2:
        return []
    code, issue = row
    if (
        number.right < code.left < code.right < rev.left
        and rev.right < issue.left < rev.right + 32
        and abs(code.cy - issue.cy) < 2
        and 4 < code.cy - number.cy < 20
        and code.height > number.height
        and 0.7 < issue.height / code.height < 1.35
        and re.fullmatch(r"[A-Z]{2,5}[0-9]{2,6}/[0-9]{3,6}", code.text)
        and revision(issue.text)
    ):
        return [
            hit("drawing_id", code, "Drawing number (title row)", "layout"),
            hit("revision", issue, "Revision", "layout"),
        ]
    return []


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


def read(g, crop, ocr, *, project_only=False):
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
    if (
        first
        and (first.text.split("-")[0] if project_only else first.text) == g.prefix
        and (bottom := _location(panel(1, 22, 126, 37)))
    ):
        result.append(
            hit("drawing_id", join([first, bottom], "-"), "Drawing number (verified rows)", "ocr")
        )
    return result
