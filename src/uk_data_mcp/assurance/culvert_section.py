"""Recognise crossing opening dimensions in a named box culvert section."""

from __future__ import annotations

import re

from .bridge_sections import _clear
from .title_block import join


def _sized(bounds, numbers, words, upright=False):
    lo, hi, axis, _ = bounds
    candidates = []
    for w in numbers:
        along, across, h = (w.cy, w.cx, w.right - w.left) if upright else (w.cx, w.cy, w.height)
        if (
            abs(along - (lo + hi) / 2) < 0.22 * h
            and 0.32 * h < axis - across < 0.88 * h
            and lo < (w.top if upright else w.left)
            and (w.bottom if upright else w.right) < hi
            and _clear(w, words, vertical=upright)
        ):
            candidates.append(w)
    if len(candidates) == 1:
        return candidates[0]


def _titles(words):
    for w in words:
        if w.token != "SECTION" or w.left > 800:
            continue
        labels = [
            v
            for v in words
            if abs(v.cy - w.cy) < 0.25 * w.height
            and 0 < v.left - w.right < w.height
            and re.fullmatch(r"([A-Z])-\1", v.text)
        ]
        if len(labels) == 1:
            yield join([w, labels[0]])


def openings(words, numbers, arrows, oblique, note, candidate):
    """An opening needs both arrows inside, two outer widths and a section caption."""
    if len(arrows) > 96 or len(oblique) > 180 or sum(v.token == "SECTION" for v in words) > 40:
        return
    vertical = [fig for key, fig, _ in oblique if key in ("short", "unassigned")]
    if not vertical:
        return
    hlines = []
    vlines = []
    for upright, bounds in arrows:
        lo, hi, axis, gaps = bounds
        if gaps or not 32 < hi - lo < 340:
            continue
        fig = _sized(bounds, vertical if upright else numbers, words, upright)
        if fig:
            (vlines if upright else hlines).append((fig, lo, hi, axis))
    for title in _titles(words):
        across = [
            item
            for item in hlines
            if abs((item[1] + item[2]) / 2 - title.cx) < 1.2 * title.height
            and 26 < title.cy - item[3] < 450
        ]
        matches = [
            (side, base)
            for side in vlines
            for base in across
            if base[1] + 2 < side[3] < base[2] - 2 and side[1] + 2 < base[3] < side[2] - 2
        ]
        if len(matches) != 1:
            continue
        side, base = matches[0]
        middle = (base[1] + base[2]) / 2
        outer = [
            v
            for v in across
            if v[1] < base[1] - 2
            and v[2] > base[2] + 2
            and abs((v[1] + v[2]) / 2 - middle) < 1
            and (v[3] < side[1] or v[3] > side[2])
            and int(v[0].text) > int(base[0].text)
        ]
        repeat = [
            v
            for v in outer
            if any(
                w[0].text == v[0].text
                and max(abs(w[j] - v[j]) for j in (1, 2)) < 1
                and min(w[3], v[3]) < side[1] < side[2] < max(w[3], v[3])
                for w in outer
            )
        ]
        if len(repeat) != 2:
            continue
        for fig, left, right, line in [*repeat, base, side]:
            upright = fig is side[0]
            kind = "height" if upright else "width"
            scope = "opening" if upright or fig is base[0] else "section"
            item = candidate(
                kind,
                "Box culvert " + scope + " " + kind,
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                note=note,
                ref=title,
            )
            if item:
                box = (
                    (line - 0.6, left, line + 0.6, right)
                    if upright
                    else (left, line - 0.6, right, line + 0.6)
                )
                item["line_bbox"] = [max(0, min(1000, round(v))) for v in box]
                if upright:
                    item["rotate_ccw"] = 270
                yield {
                    **item,
                    "context": "Printed dimensions on a section with matching outer widths. Verify extension lines and wall faces.",
                }
