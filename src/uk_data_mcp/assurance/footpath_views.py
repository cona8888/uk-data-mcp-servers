"""Plan and elevation dimensions on footpath and ramp option drawings.

Use the visible text, not the diagram scale, for every measurement. Identify
dimensions by two solid triangular heads on the same shaft, check their local
directions against rotated captions and retain printed qualifications.
"""

from __future__ import annotations

import math
import re
from contextlib import closing
from dataclasses import dataclass

from . import bridge_sections as sections
from . import dimensions as dim
from .title_block import Word, join


@dataclass(frozen=True)
class Axis:
    start: tuple
    end: tuple
    aspect: float

    @property
    def size(self):
        return math.dist(self.start, self.end)

    @property
    def theta(self):
        return math.atan2(self.end[1] - self.start[1], self.end[0] - self.start[0])

    def offset(self, point):
        x = point[0] - (self.start[0] + self.end[0]) / 2
        y = point[1] - (self.start[1] + self.end[1]) / 2
        c, s = math.cos(self.theta), math.sin(self.theta)
        return c * x + s * y, c * y - s * x

    def box(self):
        a, b = sorted([self.start[1] / self.aspect, self.end[1] / self.aspect])
        return [
            round(self.start[0]),
            max(0, math.floor(a - 0.4)),
            round(self.end[0]),
            min(1000, math.ceil(b + 0.4)),
        ]


def _head(base, other, points):
    """Two base vertices straddle the shaft, and the tip extends it."""
    a, b, tip = points
    if math.dist(base, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) > 0.12:
        return
    length = math.dist(base, tip)
    if not 1 < length < 8 or not 0.18 < math.dist(a, b) / length < 0.5:
        return
    if abs(math.dist(a, tip) - math.dist(b, tip)) > 0.14:
        return
    axis = Axis(base, other, 1)
    dx, dy = axis.offset(tip)
    if dx < -0.5 * axis.size and abs(dy) < 0.13:
        return tip


def _rules(page, transform, aspect):
    import pypdfium2 as pdf

    from .dimension_lines import _shape

    bounds, rotation = page.get_bbox(), page.get_rotation()
    # A whole sheet can be placed as one form in page space. Other
    # placements and nested transforms are deliberately unsupported.
    depth = 1
    if pdf.raw.FPDFPage_CountObjects(page) == 1:
        obj = next(page.get_objects(max_depth=1))
        if obj.type != pdf.raw.FPDF_PAGEOBJ_FORM or any(
            abs(v - t) > 0.001 for v, t in zip(obj.get_matrix().get(), (1, 0, 0, 1, 0, 0))
        ):
            return
        depth = 2
    seq = []
    checks = 0
    for i, obj in enumerate(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_PATH], max_depth=depth)):
        if i >= 36000 or checks >= 96:
            return
        seq = seq[-3:] + [(obj, pdf.raw.FPDFPath_CountSegments(obj))]
        if [q[1] for q in seq] != [2, 3, 4, 3]:
            continue
        checks += 1
        paths = []
        for n in (0, 1, 3):
            p = _shape(*seq[n], bounds, rotation, transform)
            if not p:
                break
            paths.append([(x, y * aspect) for x, y in p])
        if len(paths) != 3:
            continue
        a, b = paths[0]
        if not 3 < math.dist(a, b) < 300:
            continue
        p = _head(a, b, paths[1])
        q = _head(b, a, paths[2])
        if p and q and abs(math.dist(a, p) - math.dist(b, q)) < 0.15:
            yield Axis(*sorted([p, q]), aspect)


@dataclass(frozen=True)
class Mark:
    axis: Axis
    figure: Word
    ref: Word
    caption: str
    dx: float

    @property
    def ratio(self):
        return self.axis.size / int(self.figure.text)


def _inclined(page, transform, aspect):
    """Read separate runs only within a verified line of printed lettering."""
    import pypdfium2 as pdf

    with closing(page.get_textpage()) as text:
        n = text.count_chars()
        if not 20 < n <= 12000:
            return
        raw = "".join(chr(pdf.raw.FPDFText_GetUnicode(text, i)) for i in range(n))
        if re.search(
            r"\b(?:TBC|minimum|maximum|min|max(?!\.? fall of 1 in \d+\b)|variable|varies|nominal|except)\b|[±≤≥≈]",
            raw,
            re.I,
        ):
            return
        if any(
            pdf.raw.FPDFTextObj_GetTextRenderMode(obj) in (3, 7)
            for i in range(n)
            if (obj := pdf.raw.FPDFText_GetTextObject(text, i))
        ):
            return
        allowed = r"\d{1,5}(?: approx\.)?|approx\.|ramp \(1 in \d{1,2} slope\)?|clearance|platform"
        runs = []
        for m in re.finditer(r"[^\r\n]+", raw):
            if len(runs) > 80:
                return
            if not re.fullmatch(allowed, m[0], re.I):
                continue
            result = sections._oriented_run(
                text, raw, *m.span(), page.get_bbox(), page.get_rotation(), transform
            )
            if not result:
                continue
            chars, t = result
            if 0.1 < abs(math.remainder(t, math.tau)) < 1.42 and sections._linear(chars, t, aspect):
                runs.append((chars, t, m[0].lower()))
    return runs


def _match(axis, runs):
    """The whole numeric run must be just above the shaft. Check the caption below."""
    top = []
    bottom = []
    for chars, t, s in runs:
        if abs(math.remainder(axis.theta - t, math.tau)) > 0.018:
            continue
        dx, dy = axis.offset((join(chars).cx, join(chars).cy * axis.aspect))
        if abs(dx) > axis.size / 2:
            continue
        if -4.8 < dy < -1.6:
            top.append((chars, s, dx))
        if 1.4 < dy < 4 and abs(dx) < 1.4:
            bottom.append((chars, s))
    if len(bottom) > 1:
        return
    if len(top) == 2:
        # Some exporters interleave an unrelated closing bracket in
        # the stream. Check the printed positions of *all* the digits.
        top.sort(key=lambda a: a[2])
        if not all(s.isdigit() for _, s, _ in top) or len(top[0][0]) != 1:
            return
        chars = top[0][0] + top[1][0]
        offsets = [axis.offset((w.cx, w.cy * axis.aspect)) for w in chars]
        gaps = [v[0] - u[0] for u, v in zip(offsets, offsets[1:])]
        if not (
            3 <= len(gaps) <= 4
            and min(gaps) > 1
            and max(gaps) < 1.12 * min(gaps)
            and max(y for x, y in offsets) - min(y for x, y in offsets) < 0.27
        ):
            return
        s = join(chars, "").text
    elif len(top) == 1:
        chars, s, _ = top[0]
    else:
        return
    if not re.fullmatch(r"[1-9]\d{3,4}(?: approx\.)?", s):
        return
    fig = join(chars[: len(s.split()[0])], "")
    dx, _ = axis.offset((join(chars).cx, join(chars).cy * axis.aspect))
    if "approx." not in s and abs(dx) > 1:
        return
    caption = bottom[0][1] if bottom else ""
    ref = join(chars + (bottom[0][0] if bottom else []), "")
    if "approx." in s:
        if caption not in ("", "clearance"):
            return
        caption = "approx. " + caption
    return Mark(axis, fig, ref, caption.strip(), dx)


def _emit(q, kind, label, note, approx=False):
    if approx:
        label = "Approximate " + label.lower()
    item = dim._candidate(
        kind, label, q.figure, q.figure.text, "mm", "sheet_note", "layout", ref=q.ref, note=note
    )
    if item:
        yield {
            **item,
            "raw": q.figure.text + (" approx." if approx else ""),
            "line_bbox": q.axis.box(),
            "context": "Option drawing. Check the view, arrow ends and design status."
            + (" Approximate only." if approx else ""),
        }


def _shared_scale(items):
    ratios = [v.ratio for v in items]
    return max(ratios) < 1.045 * min(ratios)


def _plan(marks, note):
    for q in marks:
        if q.caption.startswith("ramp "):
            platforms = [
                v
                for v in marks
                if v.caption == "platform"
                and abs(v.axis.theta - q.axis.theta) < 0.012
                and min(math.dist(q.axis.end, v.axis.start), math.dist(v.axis.end, q.axis.start))
                < 0.48
            ]
            if len(platforms) != 1:
                continue
            other = platforms[0]
            total = int(q.figure.text) + int(other.figure.text)
            outer = [
                v
                for v in marks
                if not v.caption
                and int(v.figure.text) == total
                and abs(v.axis.theta - q.axis.theta) < 0.014
                and all(abs(v.axis.offset(p)[1]) < 24 for p in (q.axis.start, other.axis.start))
                and abs(
                    min(v.axis.offset(p)[0] for p in (q.axis.start, other.axis.start))
                    + v.axis.size / 2
                )
                < 1
                and abs(
                    max(v.axis.offset(p)[0] for p in (q.axis.end, other.axis.end)) - v.axis.size / 2
                )
                < 1
            ]
            if len(outer) == 1 and _shared_scale([q, other, outer[0]]):
                yield from _emit(q, "length", "Ramp length", note)
                yield from _emit(other, "length", "Platform length", note)
                yield from _emit(outer[0], "length", "Ramp and platform length", note)
        elif q.caption == "approx. clearance" and abs(q.dx) < 1:
            yield from _emit(q, "clearance", "Plan clearance", note, True)
        elif q.caption == "approx.":
            # On alternative layouts the same approximate extent may
            # be drawn twice. Do not infer a role from orientation alone.
            similar = [
                v
                for v in marks
                if v.caption == q.caption
                and v.figure.text == q.figure.text
                and abs(q.axis.theta - v.axis.theta) < 0.01
                and abs(q.dx - v.dx) < 1
            ]
            if (
                len(similar) != 2
                or not _shared_scale(similar)
                or abs(similar[0].figure.cx - similar[1].figure.cx) < 100
            ):
                continue
            nearby = []
            for b in marks:
                if (
                    b.caption != "approx."
                    or abs(abs(b.axis.theta - q.axis.theta) - math.pi / 2) > 0.025
                ):
                    continue
                long, short = sorted((q, b), key=lambda v: v.axis.size, reverse=True)
                if long.axis.size < 3 * short.axis.size or not _shared_scale([q, b]):
                    continue
                if (
                    min(
                        math.dist(p, t)
                        for p in (q.axis.start, q.axis.end)
                        for t in (b.axis.start, b.axis.end)
                    )
                    > 25
                ):
                    continue
                nearby.append(
                    ("Footpath length", "length") if q is long else ("Footpath width", "width")
                )
            if len(nearby) == 1:
                label, kind = nearby[0]
                yield from _emit(q, kind, label, note, True)


def _elevation(axes, words, headings):
    matches = []
    for axis in axes:
        if abs(axis.theta) > 0.002:
            continue
        x = (axis.start[0] + axis.end[0]) / 2
        y = axis.start[1] / axis.aspect
        figures = [
            w
            for w in words
            if re.fullmatch(r"[1-9]\d{2,4}", w.text)
            and abs(w.cx - x) < 0.26 * w.height
            and 0.33 * w.height < y - w.cy < 0.86 * w.height
        ]
        titles = [v for v in headings if abs(x - v.cx) < 100 and 60 < v.cy - y < 220]
        if len(figures) == len(titles) == 1:
            matches.append(Mark(axis, figures[0], titles[0], "", 0))
    return matches


def read(page, words, note, transform):
    if not note or note["unit"] != "mm" or note["method"] != "layout" or not 60 < len(words) < 1000:
        return
    if not {"FOOTPATH", "RAMP", "PROPOSED", "EXISTING"} <= {w.token for w in words}:
        return
    rows = list(dim._segments(words))
    if (
        sum(
            bool(
                re.fullmatch(
                    r"(?:\d+\. )?All measurements are in millimetres unless stated otherwise\.?",
                    join(row).text,
                    re.I,
                )
            )
            for row in rows
        )
        != 1
    ):
        return
    plans = [join(row) for row in rows if join(row, "").text == "PLAN" and len(row) == 4]
    elevations = [
        join(row) for row in rows if re.fullmatch(r"ELEVATION([B-Z])-\1", join(row, "").text)
    ]
    if not 1 <= len(plans) <= 5:
        return
    aspect = page.get_height() / page.get_width()
    runs = _inclined(page, transform, aspect)
    if not runs:
        return
    axes = list(_rules(page, transform, aspect))
    marks = [
        q
        for axis in axes
        if abs(axis.theta) > 0.1
        and (q := _match(axis, runs))
        and sum(0 < v.cy - q.figure.cy < 370 and abs(v.cx - q.figure.cx) < 135 for v in plans) == 1
    ]
    if not 2 <= len(marks) <= 30:
        return
    yield from _plan(marks, note)
    widths = _elevation(axes, words, elevations)
    if len(widths) < 2:
        return
    for q in widths:
        near = [
            v
            for v in widths
            if abs(q.figure.cy - v.figure.cy) < 22
            and abs(v.figure.cx - q.figure.cx) < 115
            and abs(q.ratio / v.ratio - 1) < 0.025
        ]
        if len(near) < 2 or not any(
            abs(q.ratio / v.ratio - 2) < 0.08 or abs(q.ratio / v.ratio - 1) < 0.04 for v in marks
        ):
            continue
        yield from _emit(q, "width", "Cross-section width", note)
    if len(marks) == 2 and not any(v.caption for v in marks):
        long, short = sorted(marks, key=lambda v: v.axis.size, reverse=True)
        if (
            long.axis.size > 3 * short.axis.size
            and abs(abs(long.axis.theta - short.axis.theta) - math.pi / 2) < 0.02
            and _shared_scale(marks)
            and any(v.figure.text == short.figure.text for v in widths)
            and min(
                math.dist(p, t)
                for p in (long.axis.start, long.axis.end)
                for t in (short.axis.start, short.axis.end)
            )
            < 45
        ):
            yield from _emit(long, "length", "Footpath length", note)
            yield from _emit(short, "width", "Footpath width", note)
