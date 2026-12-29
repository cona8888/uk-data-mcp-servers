"""Read the dimension lines in gully, bedding and headwall details.

Reducers and kerbs can share a drawing with pipes. Associate each leader
with its own view and report the printed width, height or layer thickness.
"""

from __future__ import annotations

import re

from . import dimensions as dim
from .section_chains import _horizontal, _pairs, _qualified


def side_leader(paths, aspect, arrow):
    """Two horizontal witnesses and outside heads. One tail turns toward the number."""
    if not all(paths):
        return
    a, b, tail, leader, *heads = paths
    left, right = sorted(
        ([(y, x) for x, y in tri] for tri in heads), key=lambda p: sum(t for t, _ in p)
    )
    upper, lower = arrow(left, 1, 1 / aspect), arrow(right, -1, 1 / aspect)
    if not upper or not lower or abs(upper[2] - lower[2]) > 0.15 or abs(upper[3] - lower[3]) > 0.2:
        return
    x, top, base = upper[2], upper[1], lower[1]
    if not 1 < base - top < 50:
        return
    for seg, t in zip(sorted((a, b), key=lambda v: v[0][1]), (top, base)):
        if not all(abs(y - t) < 0.2 for _, y in seg) or not min(u for u, _ in seg) < x < max(
            u for u, _ in seg
        ):
            return
    if not all(abs(u - x) < 0.2 for u, _ in [*tail, *leader[:2]]):
        return
    start, end, far = leader
    first, last = upper[0], lower[0]
    if start[1] > base:
        first, last = last, first
    if not (
        abs(first - start[1]) < 0.2
        and min(abs(y - last) for _, y in tail) < 0.2
        and (start[1] - end[1]) * (last - first) > 0
        and abs(end[1] - far[1]) < 0.15
        and 4 < abs(far[0] - x) < 45
    ):
        return
    return (x, top, base, far[0], far[1])


def _item(fig, ref, name, kind, note, box):
    local = fig.text.lower().endswith("mm")
    item = dim._candidate(
        kind,
        name,
        fig,
        fig.text[:-2] if local else fig.text,
        "mm",
        "value" if local else "sheet_note",
        "layout",
        ref=ref,
        note=None if local else note,
    )
    if item:
        yield {
            **item,
            "line_bbox": box,
            "context": "Check the detail, layer and arrow endpoints on the original drawing.",
        }


def _bedding(words, rows, note, leaders):
    titles = []
    for w in words:
        if w.token != "BEDDING":
            continue
        kinds = [
            v
            for v in words
            if v.token == "TYPE"
            and abs(v.cx - w.cx) < w.height
            and 0.8 * w.height < w.cy - v.cy < 2 * w.height
        ]
        if len(kinds) == 1:
            titles.append(w)
    for x, top, base, end, level in leaders:
        figs = [
            w
            for w in words
            if re.fullmatch(r"[1-9]\d{1,3}mm", w.text, re.I)
            and abs(w.cx - (x + end) / 2) < 0.45 * w.height
            and 0 < level - w.bottom < 0.6 * w.height
            and min(x, end) - 1 < w.left < w.right < max(x, end) + 1
        ]
        if len(figs) != 1 or not _qualified(words, figs[0]):
            continue
        w = figs[0]
        anchors = [
            v
            for v in titles
            if 2 * w.height < v.cy - base < 18 * w.height and abs(v.cx - x) < 7 * w.height
        ]
        if len(anchors) != 1:
            continue
        yield from _item(
            w,
            anchors[0],
            "Bedding detail thickness",
            "thickness",
            note,
            [round(x - 0.6), round(top), round(x + 0.6), round(base)],
        )
    for w, rule in rows:
        title = [
            v
            for v in titles
            if abs(v.cx - w.cx) < w.height and 5 * w.height < v.cy - w.cy < 27 * w.height
        ]
        if len(title) == 1 and w.text.lower().endswith("mm"):
            yield from _item(w, title[0], "Bedding detail width", "width", note, rule.box)


def _gully(words, rows, note):
    for w, rule in rows:
        h = w.height
        if not w.text.isdigit():
            continue
        plans = [
            v
            for v in words
            if v.token == "PLAN" and abs(v.cx - w.cx) < h and 6 * h < v.cy - w.cy < 23 * h
        ]
        if len(plans) == 1 and all(
            any(
                v.token == tag and 0 < v.cx - w.cx < 13 * h and 0 < v.cy - w.cy < 6 * h
                for v in words
            )
            for tag in ("GRATING", "GULLY")
        ):
            yield from _item(w, plans[0], "Gully plan width", "width", note, rule.box)
            continue
        chain = sorted(
            [(v, q) for v, q in rows if v.text == w.text and abs(q.y - rule.y) < h * 0.4],
            key=lambda p: p[1].x,
        )
        if len(chain) != 3 or not all(
            abs(a.right - b.left) < 0.4 for (_, a), (_, b) in zip(chain, chain[1:])
        ):
            continue
        mid = chain[1][0].cx
        anchors = [
            v
            for v in words
            if v.token == "SURROUND" and 0 < v.cy - w.cy < 8 * h and abs(v.cx - mid) < 7 * h
        ]
        if len(anchors) == 1 and any(
            v.token == "KERB" and abs(v.cx - mid) < h and abs(v.cy - anchors[0].cy) < h
            for v in words
        ):
            yield from _item(w, anchors[0], "Kerb surround width", "width", note, rule.box)


def _headwall(words, rows, note, arrows, aspect):
    for title in (v for v in words if v.token == "HEADWALL"):
        if not any(
            v.token == "PRECAST"
            and abs(v.cy - title.cy) < title.height * 0.6
            and 0 < title.cx - v.cx < title.height * 13
            for v in words
        ):
            continue
        aligned = [
            (w, rule)
            for w, rule in rows
            if w.text.isdigit()
            and abs(w.cx - title.cx) < 13 * title.height
            and 4 * title.height < title.cy - w.cy < 45 * title.height
        ]
        for first, top in aligned:
            for second, base in aligned:
                h = first.height
                if not (
                    abs(first.cx - second.cx) < h * 0.45
                    and 10 * h < base.y - top.y < 34 * h
                    and 1.15 < int(second.text) / int(first.text) < 4
                    and 0.96
                    < ((base.right - base.left) / (top.right - top.left))
                    * int(first.text)
                    / int(second.text)
                    < 1.04
                ):
                    continue
                scale = (base.right - base.left) / int(second.text)
                heights = [
                    (w, a, b, x)
                    for vertical, (a, b, x, gaps) in arrows
                    if vertical
                    and len(gaps) <= 1
                    and base.right < x < base.right + 6 * h
                    and abs(a - top.y) < 2 * h
                    and 0 < base.y - b < 6 * h
                    for w in words
                    if re.fullmatch(r"[1-9]\d{2,3}", w.text)
                    and abs(w.cy - (a + b) / 2) < h
                    and abs(w.cx - x) < h
                    and all(lo < w.top < w.bottom < hi and hi - lo < 3 * h for lo, hi in gaps)
                    and _qualified(words, w)
                    and 0.96 < (b - a) * aspect / int(w.text) / scale < 1.04
                ]
                if len(heights) == 1:
                    w, a, b, x = heights[0]
                    yield from _item(first, title, "Headwall top width", "width", note, top.box)
                    yield from _item(second, title, "Headwall base width", "width", note, base.box)
                    yield from _item(
                        w,
                        title,
                        "Headwall height",
                        "height",
                        note,
                        [round(x - 0.6), round(a), round(x + 0.6), round(b)],
                    )


def drainage(words, note, arrows, leaders, tokens, aspect):
    if len(arrows) > 350:
        return
    rules = _horizontal(arrows)
    rows = [
        (w, rule)
        for rule, w, full, _ in _pairs(words, rules, False)
        if w is full and not rule.leader
    ]
    if {"GULLY", "KERB", "GRATING"} <= tokens:
        yield from _gully(words, rows, note)
    if {"BEDDING", "TRENCH", "TYPE"} <= tokens:
        for rule in rules:
            for w in words:
                if (
                    re.fullmatch(r"[1-9]\d{2,3}mm", w.text, re.I)
                    and abs(w.cx - rule.x) < w.height * 0.4
                    and 0.45 * w.height < rule.y - w.cy < 1.5 * w.height
                    and rule.left < w.left < w.right < rule.right
                    and _qualified(words, w)
                ):
                    rows.append((w, rule))
        yield from _bedding(words, rows, note, leaders)
    if {"PRECAST", "HEADWALL", "DETAIL"} <= tokens:
        yield from _headwall(words, rows, note, arrows, aspect)
