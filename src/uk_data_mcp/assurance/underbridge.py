"""Underbridge dimensions plotted as strokes between selectable view headings.

Search only an otherwise text-free section and elevation. Require repeated
rendered reads. A rule locates a value but never supplies a scale or distance.
"""

from __future__ import annotations

import re
from statistics import median

from . import dimensions as dim
from .title_block import join


def _detail(kind, label, words, number, caption, note, context):
    fig = join(words)
    if item := dim._candidate(
        kind, label, fig, number, "mm", "sheet_note", "ocr", note=note, ref=caption
    ):
        return {**item, "context": context, "pass": "detail"}


def _squares(words, note):
    """A parenthesised figure and its SQ. qualifier below a named component."""
    for fig in words:
        if not (
            re.fullmatch(r"\([1-9]\d{2,4}", fig.text)
            and fig.confidence >= 83
            and 3 < fig.height < 10
        ):
            continue
        h = fig.height
        units = [
            v
            for v in words
            if -0.1 * h < v.left - fig.right < h
            and abs(v.cy - fig.cy) < 0.24 * h
            and v.confidence >= 72
            and re.fullmatch(r"SQ\.\)", v.text, re.I)
        ]
        if len(units) != 1:
            continue
        ref = join([fig, units[0]])
        if not (2.3 * h < ref.right - ref.left < 6 * h):
            continue
        headings = sorted(
            [
                v
                for v in words
                if abs(v.cx - ref.cx) < 2.4 * h
                and 0.76 * h < ref.cy - v.cy < 1.65 * h
                and v.token
                and v.confidence >= 70
            ],
            key=lambda w: w.left,
        )
        if not 1 <= len(headings) <= 2:
            continue
        name = join(headings)
        if name.text.lower() not in {"carriageway", "verge", "central reserve", "hard shoulder"}:
            continue
        if abs(name.cx - ref.cx) > 0.75 * h or any(
            v not in [*headings, fig, units[0]]
            and abs(v.cx - ref.cx) < 3.4 * h
            and name.top - h < v.cy < ref.bottom + 0.5 * h
            and re.search(r"(?:MIN|MAX|VAR|SKEW|NOM|EST|APPROX|TYP|TBC|[±<>~%])", v.text, re.I)
            for v in words
        ):
            continue
        item = _detail(
            "width",
            name.text.capitalize() + " width (square)",
            [fig, units[0]],
            fig.text[1:],
            name,
            note,
            "Square width on the section. Check its leader and direction. No skew width inferred.",
        )
        if item:
            yield item


def _matches(groups):
    """Veto conflicting values at a position even if two reads happen to agree."""
    result = []
    for group in groups:
        for item in group:
            box = item["bbox"]

            def close(other):
                return max(abs(a - b) for a, b in zip(box, other["bbox"])) <= 2

            if any(close(v) for v in result):
                continue
            neighbours = [[v for v in g if close(v)] for g in groups]
            hits = [g[0] for g in neighbours if g]
            if len(hits) < 2 or any(len(g) > 1 for g in neighbours):
                continue
            if (
                max(v["confidence"] for v in hits) < 85
                or len({(v["raw"], v["label"], v["value_mm"]) for v in hits}) != 1
            ):
                continue
            if any(
                max(abs(a - b) for a, b in zip(item["label_bbox"], v["label_bbox"])) > 3
                for v in hits
            ):
                continue
            result.append(min(hits, key=lambda v: v["confidence"]))
    return result


def _section(page, api, heading, note):
    from .recognition import region, tess_words

    x, y, h = heading.cx, heading.cy, heading.height
    rect = (
        round(max(0, x - 26.3 * h)),
        round(y - 12 * h),
        round(min(1000, x + 26.3 * h)),
        round(y - 6 * h),
    )
    if rect[1] < 0 or (rect[2] - rect[0]) * (rect[3] - rect[1]) > 100000:
        return []
    groups = []
    for edge in (6100, 6900, 6450, 5900):
        words = tess_words(api, region(page, rect, edge), rect)
        if len(words) > 140:
            return []
        groups.append(list(_squares(words, note)))
        if len(groups) == 1 and len(groups[0]) < 2:
            return []
        if len(groups) == 3 and len(_matches(groups)) == max(map(len, groups)):
            break
    results = _matches(groups)
    if len(results) < 3 or not any("Carriageway" in item["label"] for item in results):
        return []
    return results


def _ends(image, pos, centre, half_width, *, vertical=False):
    """Require extensions meeting a continuous shaft on both sides of the lettering."""
    from PIL import Image

    if vertical:
        image = image.transpose(Image.Transpose.TRANSPOSE)
    n, m = image.size
    if not 12 < pos < m - 12 or not half_width < centre < n - half_width:
        return
    ink = image.point([int(i < 205) for i in range(256)]).tobytes()
    row = max(range(pos - 4, pos + 5), key=lambda y: ink[n * y : n * (y + 1)].count(1))
    hits = []
    for sign in (-1, 1):
        start = centre + sign * half_width
        crossings = 0
        last = None
        for k in range(start, 0 if sign < 0 else n - 1, sign):
            high = ink[(row - 8) * n + k : row * n + k : n].count(1)
            low = ink[(row + 1) * n + k : (row + 9) * n + k : n].count(1)
            # A continuous section line can cross a span dimension. Do
            # not use it as a terminal or cross a second interruption.
            if not vertical and min(high, low) >= 7:
                if last is None or abs(k - last) > 1:
                    crossings += 1
                    if crossings > 1:
                        return
                last = k
                continue
            if max(high, low) >= 7 and (ink[row * n + k] or ink[(row + 1) * n + k]):
                if abs(k - start) < 16:
                    return
                break
            if not any(ink[n * dy + k] for dy in (row - 1, row, row + 1)):
                return
        else:
            return
        stroke = [
            ink[(row - 5) * n + k - sign * i : (row + 6) * n + k - sign * i : n].count(1)
            for i in range(2, 18)
        ]
        if max(stroke) < 4 or median(stroke[-5:]) <= median(stroke[:4]):
            return
        hits.append(k)
    return hits


def _opening(words, note, heading, image, rect):
    if len(words) > 100 or any(
        re.search(
            r"\b(?:SKEW|CIRCA|VARIES|APPROX\w*|ESTIMATED|EXCLUDING|EXCL|ASSUMED|NOMINAL|TBC)\b|[±<>~%]",
            w.text,
            re.I,
        )
        for w in words
    ):
        return
    a, t, r, b = rect
    sx, sy = image.width / (r - a), image.height / (b - t)
    sizes = sorted(
        [
            w
            for w in words
            if re.fullmatch(r"[1-9]\d{4,5}", w.text) and 3 < w.height < 8 and w.confidence >= 78
        ],
        key=lambda v: v.cy,
    )
    if len(sizes) != 2:
        return
    upper, lower = sizes
    if not (
        abs(lower.cx - upper.cx) < 2
        and 3 * lower.height < lower.cy - upper.cy < 10 * lower.height
        and 1 < int(upper.text) / int(lower.text) < 1.4
    ):
        return
    limits = []
    for num in sizes:
        span = _ends(
            image,
            round((num.cy - t) * sy),
            round((num.cx - a) * sx),
            round((num.right - num.left) * sx / 2) + 7,
        )
        if not span or abs(sum(span) / 2 - (num.cx - a) * sx) > 4 * sx:
            return
        limits.append([round(a + x / sx) for x in span])
    (x, y), (j, k) = limits
    if not (x < j - 1 and j + 40 < k < y - 1):
        return
    opening = [
        v
        for v in words
        if re.fullmatch(r"[1-9]\d{3}", v.text)
        and v.confidence >= 83
        and j < v.cx < k
        and v.cy > lower.cy + 25
    ]
    if len(opening) != 1:
        return
    height = opening[0]
    suffix = [
        w
        for w in words
        if w.text.lower() == "(min.)"
        and w.confidence >= 80
        and 0 < w.left - height.right < 5
        and abs(w.cy - height.cy) < 1.5
    ]
    if len(suffix) != 1:
        return
    label = join([height, suffix[0]])
    extent = _ends(
        image,
        round((label.cx - a) * sx),
        round((label.cy - t) * sy),
        round(label.height * sy / 2) + 7,
        vertical=True,
    )
    if not extent:
        return
    top, bottom = [round(t + v / sy) for v in extent]
    if not lower.cy + 10 < top < label.cy - 10 < label.cy + 10 < bottom:
        return
    for fig, kind, name, context, line in [
        (
            [lower],
            "span",
            "Inner span on elevation",
            "Inner arrows between the supports. Confirm the support faces and skew. The outer length is separate.",
            [j, round(lower.cy - 0.5), k, round(lower.cy + 0.5)],
        ),
        (
            [height, suffix[0]],
            "clearance",
            "Minimum vertical clearance on elevation",
            "Printed minimum under the deck. Confirm the reference surface and verify actual clearance independently.",
            [round(label.cx - 0.5), top, round(label.cx + 0.5), bottom],
        ),
    ]:
        if item := _detail(kind, name, fig, fig[0].text, heading, note, context):
            yield {**item, "line_bbox": line}


def read(page, words, note, engine):
    """One bridge elevation, one numbered section and an explicit sheet note."""
    from .recognition import region, tess_words

    if (
        note["unit"] != "mm"
        or note["method"] != "layout"
        or not {"BRIDGE", "PLAN", "SECTION", "ELEVATION", "UNDERBRIDGE"} <= {w.token for w in words}
    ):
        return
    rows = [join(row) for row in dim._segments(words) if len(row) == 2]
    sections = [v for v in rows if re.fullmatch(r"SECTION ([1-9])-\1", v.text.upper())]
    elevations = [v for v in rows if re.fullmatch(r"ELEVATION [A-Z]", v.text.upper())]
    if len(sections) != 1 or len(elevations) != 1:
        return
    sec, elev = sections[0], elevations[0]
    if not (
        7 < sec.height < 15
        and abs(sec.height - elev.height) < 1
        and 23 * sec.height < elev.cy - sec.cy < 42 * sec.height
    ):
        return
    if any(
        re.fullmatch(r"\(?\d{3,6}", w.text)
        and w.cx < 800
        and (
            sec.cy - 13 * sec.height < w.cy < sec.cy or elev.cy - 24 * elev.height < w.cy < elev.cy
        )
        for w in words
    ):
        return
    api = engine()
    section = _section(page, api, sec, note)
    if not section:
        return
    yield from section
    x, y, h = elev.cx, elev.cy, elev.height
    rect = round(x - 8.5 * h), round(y - 24 * h), round(x + 13 * h), round(y - 5.5 * h)
    if min(rect) < 0 or max(rect) > 1000 or (rect[2] - rect[0]) * (rect[3] - rect[1]) > 66000:
        return
    image = region(page, rect, 4400)
    groups = []
    for edge in (7470, 8650):
        words = tess_words(api, region(page, rect, edge), rect)
        groups.append(list(_opening(words, note, elev, image, rect)))
    yield from _matches(groups)
