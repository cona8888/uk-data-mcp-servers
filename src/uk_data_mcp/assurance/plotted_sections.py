"""Read visible dimensions on plotted sections with outlined CAD lettering.

Search objects are only crop locators. Re-read all evidence on the rendered
page including captions, qualifications and units. A line can establish
which feature a printed dimension belongs to, never its magnitude.
"""

from __future__ import annotations

import ctypes as ct
import math
import re
from statistics import median

from . import dimensions as dim
from . import outline_evidence as ink
from .title_block import Word, bbox, join, lines

_HINT = re.compile(
    r"\b(?:dimensions?|dims|otherwise|footpath|carriageway|spacing|surfacing|deck slab|"
    r"span[s]?|high|reinforced soil|thick|beams|clear|clearance|ramp|landing|"
    r"parapet|flood level|tow ?path|minimum|soffit|through bridge deck|section [a-z]|"
    r"detailed design stage)\b|^Min\.? \d+$|^\d{3,5}$",
    re.I,
)
_UNITS = re.compile(r"\b(?:dimensions?|dims)\b", re.I)
_TOPIC = re.compile(r"\b(?:footpath|carriageway|span[s]?|clearance|landing|beams)\b", re.I)
_SIZE = re.compile(r"((?:0|[1-9]\d{0,4})(?:\.\d{1,3})?)(mm|m)?", re.I)
_UNIT_LINE = (
    r"All dimensions (?:are )?in millimetres(?: \(mm\))?"
    r" unless (?:noted|stated) otherwise\.?"
)
_WIDTH = re.compile(r"([1-9]\d{2,4}) (Carriageway|Footpath|Clear)", re.I)
_PROVISIONAL = "CROSS SECTION DIMENSIONS TBC"


class Locations:
    """Discard every search string. Skip ambiguous or out-of-bounds unit notes."""

    def __init__(self, page, raw):
        self.bounds = page.get_bbox()
        self.rotation = page.get_rotation()
        self.raw = raw
        self.n = 0
        self.topics = 0
        self.notes = 0
        self.boxes = []
        self.upright = []

    def __call__(self, label, obj):
        from .recognition import transform

        if self.n > 100 or not _HINT.search(label):
            return
        self.n += 1
        self.notes += int(bool(_UNITS.search(label)))
        self.topics += int(bool(_TOPIC.search(label)))
        coords = [ct.c_float() for _ in range(4)]
        if not self.raw.FPDFPageObj_GetBounds(obj, *map(ct.byref, coords)):
            return
        box = transform(tuple(v.value for v in coords), self.bounds, self.rotation)
        if not all(math.isfinite(v) for v in box):
            return
        x, y, r, b = box
        if not (3 < x < r < 997 and 6 < y < b < 974 and 1.9 < b - y < 6.5 and 4 < r - x < 155):
            return
        if self.raw.FPDFTextObj_GetTextRenderMode(obj) == 3:
            self.boxes.append(Word("", *box))

    def enabled(self):
        return (
            1 <= self.notes <= 3
            and self.topics >= 2
            and self.n <= 100
            and 2 <= len(self.boxes) <= 64
        )

    def vertical(self, text):
        """Locate upright runs even if the plot stores one object per letter."""
        from .recognition import transform

        # Some plots split horizontal notes into single-letter objects.
        # The character indices are safe only on an unbroken text mapping.
        run = text.get_text_range()
        if len(run) == text.count_chars():
            for m in re.finditer(r"\bALLDIMENSIONS(?:ARE)?IN[A-Z]+(?:\([A-Z]+\))?\.?", run, re.I):
                self.notes += 1
                if self.notes > 3:
                    return
                points = []
                for i in range(*m.span()):
                    obj = self.raw.FPDFText_GetTextObject(text, i)
                    if not obj or self.raw.FPDFTextObj_GetTextRenderMode(obj) != 3:
                        break
                    point = transform(text.get_charbox(i), self.bounds, self.rotation)
                    if not all(math.isfinite(v) for v in point):
                        break
                    points.append(Word("", *point))
                else:
                    w = join(points, "")
                    if (
                        3 < w.left < w.right < 997
                        and 6 < w.top < w.bottom < 974
                        and 1.9 < w.height < 6.5
                        and 25 < w.right - w.left < 155
                    ):
                        self.boxes.append(w)
        groups = []
        last = None
        for i in range(text.count_chars()):
            direction = math.degrees(self.raw.FPDFText_GetCharAngle(text, i)) + self.rotation
            if not math.isfinite(direction) or abs(abs(math.remainder(direction, 360)) - 90) > 2:
                continue
            obj = self.raw.FPDFText_GetTextObject(text, i)
            if not obj or self.raw.FPDFTextObj_GetTextRenderMode(obj) != 3:
                continue
            if chr(self.raw.FPDFText_GetUnicode(text, i)).isspace():
                continue
            box = transform(text.get_charbox(i), self.bounds, self.rotation)
            if not all(math.isfinite(v) for v in box):
                return
            w = Word("", *box)
            if not (15 < w.left < w.right < 955 and 10 < w.top < w.bottom < 959):
                continue
            if last is None or abs(last.cx - w.cx) > 1.35 or abs(last.cy - w.cy) > 6:
                groups.append([])
                if len(groups) > 80:
                    return
            groups[-1].append(w)
            last = w
        runs = [join(group, "") for group in groups if 3 <= len(group) <= 32]
        if len(runs) <= 20:
            self.upright = [v for v in runs if 1.8 < v.right - v.left < 5 and 7 < v.height < 105]


def _crop(page, api, w, *, fitted=False, seen=None, allow_rule=False):
    """Keep the full run. Check for clipped annotations, including signs."""
    from .recognition import region

    h = w.height
    if fitted:
        box = (w.left - 0.12 * h, w.top - 0.59 * h, w.right + 0.1 * h, w.bottom + 0.04 * h)
    else:
        box = (w.left - 0.23 * h, w.top - 0.59 * h, w.right + 0.23 * h, w.bottom + 0.23 * h)
    if min(box[:2]) < 0 or max(box[2:]) > 1000:
        return
    reads = []
    for edge in (12200, 16240) if fitted else (13050, 14750):
        patch = region(page, box, edge)
        # A bare suffix of a number or part of a longer run must not
        # pass as a complete annotation. Check both vertical crop edges.
        if patch.crop((0, 1, 1, patch.height - 2)).getextrema()[0] < 165:
            return
        clipped = (
            patch.crop((patch.width - 1, 1, patch.width, patch.height - 2)).getextrema()[0] < 165
        )
        row = next(ink._reads((patch, box), api), None)
        if not row:
            return
        # An adjacent border can touch the word after this warning.
        # Keep the complete caution even if the next token is uncertain.
        if len(row) >= 4 and join(row[:4]).text.upper() == _PROVISIONAL:
            if join(row[:4]).confidence < 86:
                return
            reads.append(row[:4])
            continue
        full = join(row)
        if seen is not None and full.confidence >= 82:
            seen.add(full.text)
            if len(seen) > 1:
                return
        # A leader can touch the last word of a location. Only accept a
        # complete, self-contained "approx. ... span" preceding the name.
        if (
            clipped
            and fitted
            and allow_rule
            and re.fullmatch(r"[1-9]\d{2,4}", full.text)
            and (
                patch.crop(
                    (
                        patch.width - round(patch.height * 0.14),
                        round(patch.height * 0.27),
                        patch.width,
                        patch.height,
                    )
                ).getextrema()[0]
                >= 200
            )
        ):
            # A rule above the last digit must leave a clear gap on
            # the right. Only allow this in a fully checked closed chain.
            clipped = False
        if clipped and not re.fullmatch(
            r"Approx\.? \d+(?:\.\d+)?m (?:Clear )?Span over [A-Za-z]+(?: [A-Za-z]+){0,2}-",
            full.text,
            re.I,
        ):
            return
        if not (
            full.confidence >= 82
            and abs(full.cy - w.cy) < 0.41 * h
            and abs(full.left - w.left) < 0.53 * h
            and abs(full.right - w.right) < 0.8 * h
            and 0.67 * h < full.height < 2 * h
        ):
            return
        reads.append(row)
    a, b = reads
    if (
        len(a) == len(b)
        and max(join(a).confidence, join(b).confidence) >= 86
        and all(
            j.text == k.text
            and abs(j.cx - k.cx) < (0.35 if j.text.isalpha() else 0.21) * h
            and abs(j.cy - k.cy) < 0.23 * h
            for j, k in zip(a, b)
        )
    ):
        return min(reads, key=lambda row: join(row).confidence)


def _below(rows, w, expr, *, left=True):
    def at(v):
        return v.left if left else v.cx

    matches = [
        row
        for row in rows
        if re.fullmatch(expr, join(row).text, re.I)
        and 0.98 * w.height < join(row).cy - w.cy < 2.97 * w.height
        and abs(at(join(row)) - at(w)) < 0.94 * w.height
    ]
    if len(matches) == 1:
        return matches[0]


def _note(rows, expected, *, provisional=False):
    starts = [join(row) for row in rows if _UNITS.search(join(row).text)]
    if len(starts) != expected:
        return
    starts = [
        w
        for w in starts
        if not re.fullmatch(
            r"Do not scale from this drawing, only stated dimensions to be used\.", w.text, re.I
        )
    ]
    if provisional:
        starts = [w for w in starts if w.text.upper() != _PROVISIONAL]
    if len(starts) != 1:
        return
    w = starts[0]
    if re.search(r"unless (?:noted|stated)$", w.text, re.I):
        if not (tail := _below(rows, w, r"otherwise\.?")):
            return
        w = join([w, *tail])
    if (
        re.fullmatch(_UNIT_LINE, w.text, re.I)
        or (
            provisional
            and re.fullmatch(r"All dimensions (?:are )?in millimetres \(mm\)\.", w.text, re.I)
        )
    ) and w.confidence >= 87:
        return {
            "unit": "mm",
            "raw": w.text,
            "bbox": bbox(w),
            "method": "ocr",
            "confidence": w.confidence,
        }


def _figure(fig, ref, kind, label, note, context="", rule=None):
    parsed = _SIZE.fullmatch(fig.text)
    if not parsed or (not parsed[2] and (not note or not re.fullmatch(r"[1-9]\d{2,4}", fig.text))):
        return
    item = dim._candidate(
        kind,
        label,
        fig,
        parsed[1],
        (parsed[2] or note["unit"]).lower(),
        "value" if parsed[2] else "sheet_note",
        "ocr",
        ref=ref,
        note=None if parsed[2] else note,
    )
    if item:
        if rule:
            item["line_bbox"] = list(map(round, rule))
        here = (
            ref.left <= fig.left
            and ref.right >= fig.right
            and ref.top <= fig.top
            and ref.bottom >= fig.bottom
        )
        yield {
            **item,
            "raw": ref.text if here else fig.text,
            "pass": "detail",
            "context": context or "Check the printed callout, view and drawing issue.",
        }


def _captions(rows, note):
    for row in rows:
        ref = join(row)
        s = ref.text
        if re.fullmatch(
            r"Approx\.? \d+(?:\.\d+)?m? (?:Clear )?Span(?: over [A-Za-z]+(?: [A-Za-z]+){0,2}-?)?",
            s,
            re.I,
        ):
            label = "Approximate clear span" if "clear" in s.lower() else "Approximate span"
            yield from _figure(
                row[1],
                join(row[:4] if "clear" in s.lower() else row[:3]),
                "span",
                label,
                note,
                "Approximate span only. Check the opening on the drawing.",
            )
        elif re.fullmatch(r"Approx\.? length of both approach spans is \d+(?:\.\d+)?m", s, re.I):
            yield from _figure(
                row[-1],
                ref,
                "length",
                "Approximate combined approach length",
                note,
                "Check the combined length. This refers to both approach spans.",
            )
        elif re.fullmatch(r"Approx\.? \d+(?:\.\d+)?m reinforced soil", s, re.I):
            yield from _figure(
                row[1],
                ref,
                "length",
                "Approximate reinforced soil extent",
                note,
                "Check the limits and direction of the reinforced soil extent.",
            )
        elif re.fullmatch(r"(?:Combined Cycleway / )?Footpath \d{3,5}mm Width", s, re.I):
            yield from _figure(row[-2], ref, "width", "Path width", note)
        elif re.fullmatch(r"\d{2,4}mm surfacing", s, re.I):
            yield from _figure(row[0], ref, "thickness", "Surfacing thickness", note)
        elif re.fullmatch(r"\d{2,4}mm thick in-situ", s, re.I):
            if slab := _below(rows, ref, r"(?:RC )?deck slab"):
                yield from _figure(
                    row[0], join(row + slab), "thickness", "In-situ deck slab thickness", note
                )
        elif re.fullmatch(r"\d{3,4}mm high (?:painted steel|H\d[a-z]? precast)", s, re.I):
            if parapet := _below(rows, ref, r"(?:N\d )?bridge containment parapet"):
                yield from _figure(row[0], join(row + parapet), "height", "Parapet height", note)
            else:
                yield from _figure(
                    row[0],
                    ref,
                    "height",
                    "Specified height",
                    note,
                    "Check the material, feature and leader endpoint on the original.",
                )
        elif re.fullmatch("lowered to allow for minimum", s, re.I):
            target = _below(rows, ref, r"\d{3,5}mm clearance to bridge")
            if target and (end := _below(rows, join(target), r"soffit\.?")):
                yield from _figure(
                    target[0],
                    join(row + target + end),
                    "clearance",
                    "Proposed minimum soffit clearance",
                    note,
                    "Requires lowering the ground profile. Verify proposed and existing levels.",
                )
        elif re.fullmatch(r"Min(?:imum)?\.? \d{3,5}(?:mm)?(?: Clearance)?", s, re.I):
            if len(row) == 2:
                if not (label := _below(rows, ref, "Clearance", left=False)):
                    continue
                ref = join(row + label)
            yield from _figure(
                row[1],
                ref,
                "clearance",
                "Minimum clearance",
                note,
                "Check the relevant opening, datum and minimum clearance.",
            )
        elif re.fullmatch(r"Minimum clearance \d+(?:\.\d+)?m", s, re.I):
            flood = _below(rows, ref, r"above 1 in [1-9]\d{1,3} year flood level")
            if flood and (path := _below(rows, join(flood), r"or \d+(?:\.\d+)?m above tow ?path")):
                both = join(row + flood + path)
                for fig, datum in ((row[2], "flood level"), (path[1], "towpath")):
                    yield from _figure(
                        fig,
                        both,
                        "clearance",
                        "Minimum clearance above " + datum,
                        note,
                        "Alternative reference levels in one note. Check both conditions together.",
                    )


def _line(page, w, *, vertical=False, closed=False):
    """Check the nearest upright end marks and inward pair of filled arrows."""
    from .recognition import _upright

    x, y, h = w.cx, w.bottom, w.height
    b = (max(0, x - 135), y - h / 4, min(1000, x + 135), y + 1.8 * h)
    if b[1] < 0 or b[3] > 1000:
        return
    image = _upright(page, b, 4550 if vertical else 4400, 270 if vertical else 0)
    if image.height < 14:
        return
    scale = image.width / (b[2] - b[0])
    mid = round((x - b[0]) * scale)
    data = image.point([int(i < 206) for i in range(256)]).tobytes()
    n = image.width
    row = max(range(6, image.height - 6), key=lambda i: data[i * n : (i + 1) * n].count(1))
    if not 10 < mid < n - 10:
        return

    def height(j):
        return data[(row - 6) * n + j : (row + 7) * n + j : n].count(1)

    def dashed(j, direction):
        # A centreline may break around an arrow. Require marks on both
        # sides, a clear end to the shaft and independent confirmation at
        # the outer dimension (checked by _separate_sections).
        if not closed or row < 7 or image.height - row < 18 or not 4 < j < n - 5:
            return False
        return (
            data[row * n + j]
            and data[(row - 7) * n + j : (row - 2) * n + j : n].count(1) >= 3
            and data[(row + 3) * n + j : (row + 18) * n + j : n].count(1) >= 6
            and not any(
                data[(row + dy) * n + j + dx * direction] for dy in (-1, 0, 1) for dx in range(1, 5)
            )
        )

    ends = []
    for direction in (-1, 1):
        for j in range(mid, 0 if direction < 0 else n - 1, direction):
            if height(j) >= 10 or dashed(j, direction):
                break
        else:
            return
        if abs(j - mid) < max(18, 0.44 * (w.right - w.left) * scale):
            return
        # Some exporters leave one clear pixel between the arrow tip and
        # the upright. The remainder of the shaft must be uninterrupted.
        if not all(
            data[(row - 1) * n + k] or data[row * n + k] or data[(row + 1) * n + k]
            for k in range(mid, j - direction, direction)
        ):
            return
        tip = [height(j - direction * i) for i in range(2, 18)]
        baseline = median(tip[-3:])
        if not (
            baseline <= 3
            and max(tip[5:12]) >= max(3, baseline + 1)
            and sum(tip[5:12]) > sum(tip[:4]) * 1.5
        ):
            return
        ends.append(b[0] + j / scale)
    a, c = ends
    if abs((a + c) / 2 - x) > max(1, 0.35 * h):
        return
    level = b[1] + row * (b[3] - b[1]) / image.height
    return [a, math.floor(level - 0.45), c, math.ceil(level + 0.45)]


def _centre(rule):
    return (rule[2] + rule[0]) / 2


def _width(rule):
    return rule[2] - rule[0]


def _proportional(row):
    """Dimensions with different printed values must share the same local scale."""
    ratios = [_width(rule) / int(words[0].text) for words, rule in row]
    return max(ratios) < 1.06 * min(ratios)


def _aligned(ref, items, low, high):
    return [
        (r, line)
        for r, line in items
        if abs(_centre(line) - ref.cx) < 1.4
        and low * ref.height < r[0].cy - ref.cy < high * ref.height
    ]


def _chains(rows, items, note):
    bare = [(r, line) for r, line in items if len(r) == 1]
    carriageways = []
    for row, rule in items:
        w = join(row)
        if not (m := _WIDTH.fullmatch(w.text)):
            continue
        noun = m[2].lower()
        if noun == "clear":
            # A pair of central arrows and the section heading distinguish
            # an inside width from a vertical clearance or a bridge opening.
            titles = [
                join(r)
                for r in rows
                if re.fullmatch(r"SECTION \d+ - THROUGH (?:RAMP|BRIDGE DECK)", join(r).text, re.I)
                and abs(join(r).cx - w.cx) < 3
                and 6 * w.height < join(r).cy - w.cy < 64 * w.height
            ]
            above = _aligned(w, bare, -8, -2)
            if len(titles) != 1 or len(above) != 1 or not _proportional(above + [(row, rule)]):
                continue
            (outer,), line = above[0]
            if not 1.015 < _width(line) / _width(rule) < 1.6:
                continue
            yield from _figure(
                row[0],
                w,
                "width",
                "Clear section width",
                note,
                "Check the inside faces and associated drawing notes.",
                rule,
            )
            yield from _figure(
                outer,
                titles[0],
                "width",
                "Section width",
                note,
                "Check the outside edges against the clear width.",
                line,
            )
            continue
        yield from _figure(row[0], w, "width", noun.capitalize() + " width", note, rule=rule)
        if noun == "carriageway":
            carriageways.append((row, rule))
            above = _aligned(w, bare, -6, -1.7)
            if (
                len(above) == 1
                and 1.03 < _width(above[0][1]) / _width(rule) < 3.2
                and _proportional(above + [(row, rule)])
            ):
                (outer,), line = above[0]
                yield from _figure(
                    outer,
                    w,
                    "width",
                    "Overall section width",
                    note,
                    "Check the outer endpoints above the carriageway.",
                    line,
                )

    for ramp in rows:
        caption = join(ramp)
        if not re.fullmatch(r"1:\d{1,2} RAMP", caption.text, re.I):
            continue
        a = _aligned(caption, bare, 1.3, 3.3)
        for landing in rows:
            if not re.fullmatch("LANDING", join(landing).text, re.I):
                continue
            b = _aligned(join(landing), bare, 1.3, 3.3)
            if (
                len(a) == len(b) == 1
                and _proportional(a + b)
                and abs(a[0][1][1] - b[0][1][1]) <= 1
                and (abs(a[0][1][0] - b[0][1][2]) <= 1 or abs(a[0][1][2] - b[0][1][0]) <= 1)
            ):
                for data, label, ref in (
                    (a, "Ramp length", caption),
                    (b, "Landing length", join(landing)),
                ):
                    (fig,), line = data[0]
                    yield from _figure(
                        fig,
                        ref,
                        "length",
                        label,
                        note,
                        "Printed dimension on the ramp elevation. Check its direction.",
                        line,
                    )
    by_word = {r[0]: line for r, line in bare}
    for seq in lines([v for v in by_word]):
        if not 3 <= len(seq) <= 20 or len({w.text for w in seq}) != 1:
            continue
        rules = [by_word[w] for w in seq]
        if not all(
            abs(a[2] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1 for a, b in zip(rules, rules[1:])
        ):
            continue
        widths = list(map(_width, rules))
        if max(widths) - min(widths) > 1:
            continue
        centre = join(seq)
        anchors = [
            (r, rule)
            for r, rule in carriageways
            if abs(_centre(rule) - centre.cx) < 1.5
            and 10 * centre.height < centre.cy - join(r).cy < 75 * centre.height
            and _proportional([(r, rule), ([seq[0]], (0, 0, median(widths), 1))])
        ]
        if len(anchors) != 1:
            continue
        below = _aligned(centre, bare, 3, 11)
        captions = [
            join(r)
            for r in rows
            if re.fullmatch(r"\d+x [A-Z]{1,3}\d+ Precast Concrete Beams", join(r).text, re.I)
            and abs(join(r).cx - centre.cx) < 1.4
            and 4 * centre.height < join(r).cy - centre.cy < 14 * centre.height
        ]
        if (
            1 <= len(captions) <= 3
            and sum(int(v.text.split("x")[0]) for v in captions) == len(seq) + 1
        ):
            ref = join(captions)
            name = "Beam centre spacing"
        elif (
            len(below) == 1
            and _proportional(below + anchors)
            and (1.04 < _width(below[0][1]) / sum(widths) < 1.7)
        ):
            (fig,), line = below[0]
            ref = join(anchors[0][0])
            yield from _figure(
                fig,
                ref,
                "width",
                "Section width below spacing chain",
                note,
                "Check the endpoints under the section.",
                line,
            )
            name = "Section spacing"
        else:
            continue
        for fig, rule in zip(seq, rules):
            yield from _figure(
                fig,
                ref,
                "spacing",
                name,
                note,
                "Repeated intervals. Check both arrow tips for this occurrence.",
                rule,
            )


def _vertical_row(page, api, w):
    from .recognition import region

    h = w.right - w.left
    block = (w.left - 0.7 * h, w.top - 0.3 * h, w.right + 0.38 * h, w.bottom + 0.23 * h)
    readings = []
    for scale in (13050, 14750):
        image = region(page, block, scale)
        if any(
            image.crop((2, y, image.width - 2, y + 1)).getextrema()[0] < 150
            for y in (0, image.height - 1)
        ):
            return
        row = next(ink._reads((image, block), api, turn=True), [])
        if not row or join(row).confidence < 86:
            return
        readings.append(row)
    a, b = readings
    if len(a) == len(b) and all(
        v.text == z.text and abs(v.cx - z.cx) < 0.4 * h and abs(v.cy - z.cy) < 0.3 * h
        for v, z in zip(a, b)
    ):
        return min(readings, key=lambda row: join(row).confidence)


def _vertical(page, api, runs, results, note):
    from .recognition import _turned_box

    def original(w):
        box = _turned_box((w.left, w.top, w.right, w.bottom), 270)
        return Word(w.text, *box, w.confidence)

    rows = [row for w in runs if (row := _vertical_row(page, api, w))]
    qualifiers = [
        r for r in results if r["kind"] == "clearance" and "minimum" in r["label"].lower()
    ]
    clear = [r for r in results if r["label"] == "Clear section width"]
    for row in rows:
        w = join(row)
        if re.fullmatch(r"\d{3,4} high (?:H\d[a-z]? precast|painted steel)", w.text, re.I):
            if tail := _below(rows, w, r"(?:N\d )?bridge containment parapet", left=False):
                yield from _figure(
                    original(row[0]), original(join(row + tail)), "height", "Parapet height", note
                )
            continue
        if not re.fullmatch(r"(?:Min\.? )?[1-9]\d{2,4}", w.text, re.I):
            continue
        rule = _line(page, w, vertical=True)
        if not rule:
            continue
        line = _turned_box(rule, 270)
        fig = original(row[-1])
        hits = [
            r
            for r in qualifiers
            if r["value_mm"] == fig.text
            and abs(fig.cx - median(r["bbox"][::2])) < 22
            and abs(fig.cy - median(r["bbox"][1::2])) < 75
        ]
        if len(hits) == 1:
            context = hits[0]["context"]
            if len(row) == 1 and abs(fig.cy - median(hits[0]["bbox"][1::2])) > 8:
                continue
            ref = Word(hits[0]["raw"], *hits[0]["label_bbox"], hits[0]["confidence"])
            yield from _figure(fig, ref, "clearance", hits[0]["label"], note, context, line)
        elif len(row) == 1 and not hits:
            # Match an upright chain alongside a positively identified
            # ramp/deck section at the same local drawing scale.
            scale = (line[3] - line[1]) * page.get_height() / page.get_width() / int(fig.text)
            near = [
                r
                for r in clear
                if 12 < fig.cy - median(r["bbox"][1::2]) < 130
                and min(abs(fig.cx - x) for x in r["line_bbox"][::2]) < 33
                and 0.94 < scale * int(r["value_mm"]) / _width(r["line_bbox"]) < 1.06
            ]
            if len(near) == 1:
                section = Word(near[0]["raw"], *near[0]["label_bbox"], near[0]["confidence"])
                yield from _figure(
                    fig,
                    section,
                    "height",
                    "Vertical section height",
                    note,
                    "Check the endpoints against the deck, rails and edge details.",
                    line,
                )


def _separate_sections(rows, items, note):
    """Allow only a separate, complete chain away from the qualified view."""
    warnings = [join(r) for r in rows if join(r).text.upper() == _PROVISIONAL]
    if len(warnings) != 1 or not _below(rows, warnings[0], r"DETAILED DESIGN STAGE"):
        return
    warning = warnings[0]
    titles = [join(r) for r in rows if re.fullmatch("SECTION [A-Z]", join(r).text, re.I)]
    if len({v.text.upper() for v in titles}) != 2 or len(titles) != 2:
        return
    local = [
        v for v in titles if abs(v.cy - warning.cy) < 10 * v.height and abs(v.cx - warning.cx) < 200
    ]
    if len(local) != 1:
        return
    title = next(v for v in titles if v != local[0])
    if abs(title.cy - local[0].cy) < 200:
        return
    rules = {r[0]: line for r, line in items if len(r) == 1}
    totals = [
        w
        for w, rule in rules.items()
        if abs(_centre(rule) - title.cx) < 2
        and 2 * title.height < title.cy - w.cy < 10 * title.height
        and abs(w.cy - warning.cy) > 150
        # With an odd number of intervals the central figure may be
        # aligned with the heading too. Only the outermost pair can
        # enclose a row of at least three distinct intervals above it.
        and sum(
            rule[0] < v.cx < rule[2] and 1.5 * w.height < w.cy - v.cy < 7 * w.height for v in rules
        )
        >= 3
    ]
    if len(totals) != 1:
        return
    total = totals[0]
    outer = rules[total]
    components = sorted(
        [
            w
            for w, line in rules.items()
            if 1.5 * total.height < total.cy - w.cy < 7 * total.height
            and outer[0] < w.cx < outer[2]
        ],
        key=lambda w: w.cx,
    )
    if not 3 <= len(components) <= 20 or sum(int(w.text) for w in components) != int(total.text):
        return
    if not _proportional([([w], rules[w]) for w in components + [total]]):
        return
    tips = [rules[w] for w in components]
    if (
        abs(tips[0][0] - outer[0]) > 1
        or abs(tips[-1][2] - outer[2]) > 1
        or any(abs(a[2] - b[0]) > 1 or abs(a[1] - b[1]) > 1 for a, b in zip(tips, tips[1:]))
    ):
        return
    for fig in [total, *components]:
        label = "Overall section length" if fig == total else "Section interval"
        yield from _figure(
            fig,
            title,
            "length",
            label,
            note,
            f"{title.text}. Confirm endpoints and design status. Another section is provisional.",
            rules[fig],
        )


def read(page, api, locate, issues=None):
    rows = []
    incomplete = []
    for w in locate.boxes:
        if getattr(api, "stopped", False):
            return
        seen = set()
        if row := _crop(page, api, w, seen=seen) or _crop(page, api, w, fitted=True, seen=seen):
            rows.append(row)
        elif 2 < w.right - w.left < 5 * w.height and len(seen) <= 1:
            incomplete.append((w, seen))
    provisional = any(join(r).text.upper() == _PROVISIONAL for r in rows)
    if provisional and issues is not None:
        issues.append("check_dimension_provisional")
    note = _note(rows, locate.notes, provisional=provisional)
    results = [] if provisional else list(_captions(rows, note))
    if note:
        if provisional and len(incomplete) <= 8:
            for w, seen in incomplete:
                if row := _crop(page, api, w, fitted=True, seen=seen, allow_rule=True):
                    if len(row) == 1 and re.fullmatch(r"[1-9]\d{2,4}", row[0].text):
                        rows.append(row)
        items = []
        for row in rows:
            w = join(row)
            if re.fullmatch(r"[1-9]\d{2,4}", w.text) or _WIDTH.fullmatch(w.text):
                if rule := _line(page, w, closed=provisional):
                    items.append((row, rule))
        if provisional:
            yield from _separate_sections(rows, items, note)
            return
        results.extend(_chains(rows, items, note))
    yield from results
    if note and results:
        yield from _vertical(page, api, locate.upright, results, note)
