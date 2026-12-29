"""Read pairs of dimension arrows in a bridge section or a gantry elevation.

Use only printed values. The pairing establishes which line to highlight,
without assuming a scale or inferring a usable clearance.
"""

from __future__ import annotations

import re

from . import dimensions as dim
from .bridge_sections import _clear
from .title_block import join


def _find(line, words, *, offset=0.5):
    lo, hi, axis, gaps = line
    if gaps or hi - lo < 18:
        return
    fits = [
        w
        for w in words
        if re.fullmatch(r"[1-9]\d{2,5}", w.text)
        and 2 < w.height < 11
        and lo < w.left < w.right < hi
        and abs(w.cx - (lo + hi) / 2) < offset * w.height
        and 0.43 * w.height < axis - w.cy < 0.98 * w.height
    ]
    if len(fits) != 1 or not _clear(fits[0], words):
        return
    fig = fits[0]
    if any(
        w != fig
        and abs(w.cy - fig.cy) < 0.55 * fig.height
        and max(fig.left - w.right, w.left - fig.right) < 1.2 * fig.height
        for w in words
    ):
        return
    return fig


def _item(fig, rule, kind, title, caption, note, *, vertical=False):
    lo, hi, axis, _ = rule
    value = dim._candidate(
        kind, title, fig, fig.text, "mm", "sheet_note", "layout", ref=caption, note=note
    )
    if not value:
        return
    if vertical:
        from .recognition import _turned_box

        value["bbox"] = _turned_box(value["bbox"], 270)
        value["rotate_ccw"] = 270
        box = axis, lo, axis, hi
    else:
        box = lo, axis, hi, axis
    yield {
        **value,
        "line_bbox": [round(i) for i in box],
        "context": "Printed figure between opposing arrows. Verify the visible print, endpoints and section. No usable clearance is established.",
    }


def _truss(words, vert, note, rules):
    sections = [w for w in words if w.token == "SECTION"]
    trusses = [w for w in words if w.token == "TRUSS"]
    if len(sections) > 15 or len(trusses) > 14:
        return
    spans = []
    widths = []
    for upright, rule in rules:
        if upright or not (fig := _find(rule, words)):
            continue
        lo, hi, y, _ = rule
        size = hi - lo
        labels = [
            w for w in sections if abs(w.cx - fig.cx) < min(size * 0.32, 35) and 48 < w.cy - y < 260
        ]
        if len(labels) != 1:
            continue
        label = labels[0]
        if (
            size > 185
            and any(lo < w.cx < hi and 4 < w.cy - y < 50 for w in trusses)
            and any(
                w.token == "FOOTBRIDGE" and lo < w.cx < hi and y < w.cy < label.cy for w in words
            )
        ):
            spans.append((fig, rule, label))
        if 34 < size < 170 and any(0 < w.cx - hi < 55 and y < w.cy < label.cy for w in trusses):
            widths.append((fig, rule, label))
    if len(widths) != 1 or len(spans) != 1:
        return
    top, span, side = spans[0]
    fig, rule, label = widths[0]
    lo, hi, y, _ = rule
    if not (side.cy < y < label.cy and int(fig.text) < int(top.text) and abs(top.cx - fig.cx) < 40):
        return
    yield from _item(top, span, "span", "Truss span in longitudinal section", side, note)
    yield from _item(fig, rule, "width", "Footbridge section width", label, note)
    heights = []
    for upright, (a, b, x, gaps) in rules:
        if upright and lo < x < (lo + hi) / 2 and y < a < b < label.cy and not gaps:
            val = _find((1000 - b, 1000 - a, x, []), vert)
            if val:
                heights.append((val, (a, b, x, gaps)))
    if len(heights) == 1:
        yield from _item(
            *heights[0],
            "height",
            "Height at side of footbridge section",
            label,
            note,
            vertical=True,
        )


def _gantry(words, vert, note, rules):
    captions = [
        join(row)
        for row in dim._segments(words)
        if len(row) == 2 and row[0].token == "CL" and row[1].token
    ]
    legs = [w for w in captions if w.text.upper() == "CL LEG"]
    if len(legs) != 1:
        return
    leg = legs[0]
    across = []
    for vertical, rule in rules:
        lo, hi, y, _ = rule
        if vertical or abs(lo - leg.left) > 5 or not 2 < y - leg.cy < 42:
            continue
        if fig := _find(rule, words, offset=1.65):
            across.append((fig, rule))
    if len(across) != 2:
        return
    (outer, full), (inner, short) = sorted(across, key=lambda r: r[1][2])
    a, b, y, _ = full
    if not (
        abs(a - short[0]) < 1
        and a + 35 < short[1] < b - 8
        and y + 6 < short[2] < y + 33
        and int(inner.text) < int(outer.text)
    ):
        return
    other = [w for w in captions if abs(w.left - short[1]) < 4 and 2 < short[2] - w.cy < 14]
    if len(other) != 1:
        return
    yield from _item(outer, full, "width", "Gantry width from leg centreline", leg, note)
    yield from _item(
        inner, short, "width", "Between indicated gantry centrelines", join([leg, other[0]]), note
    )
    heights = []
    for upright, (t, e, x, gaps) in rules:
        if not upright or gaps or t <= short[2] or e - t < 35:
            continue
        if val := _find((1000 - e, 1000 - t, x, []), vert):
            heights.append((val, (t, e, x, gaps)))
    ends = [z for z in heights if 0 < z[1][2] - b < 18 and 4 < z[1][0] - short[2] < 45]
    if len(ends) != 1:
        return
    edge = ends[0]
    legs = [z for z in heights if 0 < z[1][2] - a < 35 and abs(z[1][0] - edge[1][1]) < 7]
    if len(legs) == 1:
        yield from _item(*edge, "height", "Gantry frame height", other[0], note, vertical=True)
        yield from _item(
            *legs[0], "height", "Gantry leg height in elevation", leg, note, vertical=True
        )


def _envelope(words, vert, note, rules):
    """Match a vertical minimum to a nearby clearance envelope in elevation."""
    from .section_callouts import _clear as clear_text

    labels = [
        join(row)
        for row in dim._segments(words)
        if [w.token for w in row] == ["CLEARANCE", "ENVELOPE"] and clear_text(row, words)
    ]
    elevations = [w for w in words if w.token == "ELEVATION"]
    if not 1 <= len(labels) <= 8 or len(elevations) > 12:
        return
    minimums = [
        row
        for row in dim._segments(vert)
        if len(row) == 2
        and re.fullmatch(r"[1-9][0-9]{3,4}", row[0].text)
        and row[1].text.upper() in {"(MINIMUM)", "(MIN.)", "(MIN)"}
        and 2 < row[0].height < 10
        and clear_text(row, vert)
    ]
    for row in minimums:
        value, limit = row
        phrase = join(row)
        matches = [
            (lo, hi, x, gaps)
            for upright, (lo, hi, x, gaps) in rules
            if upright
            and not gaps
            and hi - lo >= 30
            and 1000 - hi < value.left < limit.right < 1000 - lo
            and abs(1000 - phrase.cx - (lo + hi) / 2) < value.height
            and 0.45 * value.height < x - value.cy < 1.2 * value.height
        ]
        if len(matches) != 1:
            continue
        lo, hi, x, _ = matches[0]
        within = [w for w in elevations if 9 < w.cy - hi < 90 and abs(w.cx - x) < 130]
        near = [
            w for w in labels if abs(w.cx - x) < 68 and (0 < w.cy - hi < 40 or 0 < lo - w.cy < 80)
        ]
        if len(within) != 1 or len(near) != 1:
            continue
        for item in _item(
            value,
            matches[0],
            "clearance",
            "Minimum clearance in elevation",
            near[0],
            note,
            vertical=True,
        ):
            yield {**item, "raw": phrase.text}


def _repeated_headroom(words, vert, note, rules):
    """Verify repeated vertical minima against an explicit metric envelope."""
    from .section_callouts import _clear as clear_text

    captions = [
        row
        for row in dim._segments(words)
        if len(row) == 3
        and [w.token for w in row[1:]] == ["HEADROOM", "ENVELOPE"]
        and re.fullmatch(r"[1-9]\.\d{1,3}m", row[0].text, re.I)
        and clear_text(row, words)
    ]
    if len(captions) != 1:
        return
    label = join(captions[0])
    expected = dim._candidate(
        "clearance",
        "Headroom envelope",
        captions[0][0],
        captions[0][0].text[:-1],
        "m",
        "value",
        "layout",
    )
    if not expected:
        return
    found = []
    for row in dim._segments(vert):
        if not (
            len(row) == 2
            and row[0].text == expected["value_mm"]
            and row[1].token in {"MIN", "MINIMUM"}
            and clear_text(row, vert)
        ):
            continue
        fig, limit = row
        group = join(row)
        matches = [
            (a, b, x, gaps)
            for vertical, (a, b, x, gaps) in rules
            if vertical
            and not gaps
            and 25 < b - a < 150
            and 1000 - b < fig.left < limit.right < 1000 - a
            and abs(1000 - group.cx - (a + b) / 2) < 2 * fig.height
            and abs((a + b) / 2 - label.cy) < 40
            and 0.4 * fig.height < x - fig.cy < 1.1 * fig.height
            and any(
                w.token == "CARRIAGEWAY" and abs(w.cx - x) < 50 and abs(w.cy - b) < 28
                for w in words
            )
        ]
        if len(matches) == 1:
            found.append((row, matches[0]))
    if 2 <= len(found) <= 8 and len({round(line[2]) for _, line in found}) == len(found):
        for row, rule in found:
            for item in _item(
                row[0],
                rule,
                "clearance",
                "Minimum headroom in elevation",
                label,
                note,
                vertical=True,
            ):
                yield {**item, "raw": join(row).text}


def rail_minimum(words, vert, note, leaders):
    """Keep the printed minimum and require a named rail line by the lower arrow."""
    from .section_callouts import _clear as clear

    if len(leaders) > 28 or len(vert) > 600:
        return
    rail = [
        join(row)
        for row in dim._segments(words)
        if 2 <= len(row) <= 4
        and row[-1].token == "MAINLINE"
        and all(w.token.isalpha() for w in row)
        and clear(row, words)
    ]
    if not 1 <= len(rail) <= 8:
        return
    for row in dim._segments(vert):
        if not (
            len(row) == 2
            and re.fullmatch(r"[1-9]\d{3,4}", row[0].text)
            and row[1].token in ("MIN", "MINIMUM")
            and clear(row, vert)
        ):
            continue
        fig = row[0]
        h = fig.height
        group = join(row)
        matches = [
            ((lo, hi, x, []), label)
            for start, lo, hi, x in leaders
            for label in rail
            if start < 1000 - group.right < 1000 - group.left < lo
            and 0.4 * h < x - fig.cy < 1.1 * h
            and abs((start + lo) / 2 - (1000 - group.cx)) < h
            and label.left < x < label.right
            and 0.35 * h < label.cy - hi < 2.35 * h
        ]
        if len(matches) == 1:
            rule, label = matches[0]
            for v in _item(
                fig,
                rule,
                "clearance",
                "Minimum above rail line in elevation",
                label,
                note,
                vertical=True,
            ):
                yield {**v, "raw": group.text}


def read(words, vertical, note, tokens, arrows):
    if not 2 <= len(arrows) <= 90:
        return
    vert = vertical.get(270, [])
    if {"HEADROOM", "CARRIAGEWAY", "ENVELOPE", "ELEVATION", "SPAN"} <= tokens:
        yield from _repeated_headroom(words, vert, note, arrows)
    if {"FOOTBRIDGE", "TRUSS", "SECTION", "PLAN", "HALFTHROUGH"} <= tokens:
        yield from _truss(words, vert, note, arrows)
    elif {"GANTRY", "LEG", "ELEVATION", "VMS", "HEADROOM"} <= tokens:
        yield from _gantry(words, vert, note, arrows)
    elif {"CLEARANCE", "ENVELOPE", "ELEVATION", "SPAN"} <= tokens and tokens & {
        "BRIDGE",
        "OVERBRIDGE",
        "UNDERBRIDGE",
        "VIADUCT",
    }:
        yield from _envelope(words, vert, note, arrows)
