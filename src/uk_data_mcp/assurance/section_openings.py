"""Identify the role of an existing dimension line in a labelled opening."""

from __future__ import annotations

import re

from .title_block import bbox, join


def _select(item, title, kind, label, context):
    if item["kind"] == "unassigned":
        item.update(kind=kind, label=label, label_bbox=bbox(title), context=context)


def _centre(item):
    a, b, c, d = item["bbox"]
    return (a + c) / 2, (b + d) / 2


def _section(words, centre, y, reach):
    vicinity = [w for w in words if 10 < w.cy - y < 68 and abs(w.cx - centre) < reach + 20]
    if len(vicinity) > 100:
        return
    nearby = [w for w in vicinity if w.token == "SECTION" and abs(w.cx - centre) < reach]
    # Exported CAD text can split a heading into touching glyphs in
    # arbitrary stream order. Rejoin only the complete, level caption.
    for start in vicinity:
        if start.token != "S":
            continue
        line = sorted(
            (
                w
                for w in vicinity
                if 0 <= w.left - start.left < 4 * start.height
                and abs(w.cy - start.cy) < 0.1 * start.height
                and abs(w.height - start.height) < 0.1 * start.height
            ),
            key=lambda w: w.left,
        )
        group = [start]
        for word in line[1:]:
            if abs(word.left - group[-1].right) > 0.1 * start.height:
                break
            group.append(word)
        if "".join(w.text for w in group).upper() == "SECTION":
            heading = join(group, "")
            if abs(heading.cx - centre) < reach:
                nearby.append(heading)
    return nearby[0] if len(nearby) == 1 else None


def _box_section(item, words, tokens, vertical, heights):
    left, y, right, _ = item["line_bbox"]
    span = right - left
    mid = (left + right) / 2
    if not 55 <= span <= 310 or not (section := _section(words, mid, y, 37)):
        return
    if abs(_centre(item)[0] - mid) > 5:
        return
    # Only a clear-height label *inside* the opening and the two
    # extension lines can support the adjacent taller dimension.
    if "SUBWAY" in tokens:
        pairs = []
        for side in vertical:
            x, top, _, bottom = side["line_bbox"]
            if not (8 < left - x < 0.6 * span and 12 < y - bottom < 56 and bottom - top > 45):
                continue
            for clear in heights:
                cx, cy = _centre(clear)
                if (
                    left < cx < right
                    and abs(2 * cy - top - bottom) < 0.26 * (bottom - top)
                    and 0.5 < int(clear["value_mm"]) / int(side["value_mm"]) < 1
                ):
                    pairs.append(side)
        if len(pairs) == 1:
            _select(
                item,
                section,
                "width",
                "Subway opening width",
                "Between the two inner extension lines. Check the section and any internal lining.",
            )
            _select(
                pairs[0],
                section,
                "height",
                "Subway section height",
                "Outer vertical dimension alongside a separate clear-height note. Check its endpoints.",
            )
    elif {"UNDERPASS", "BOX", "PRECAST"} <= tokens:
        sides = [
            w
            for w in words
            if abs(w.cy - _centre(item)[1]) < 2.5
            and (0 < left - w.cx < 12 or 0 < w.cx - right < 12)
            and w.text.isdecimal()
        ]
        cross = [
            v
            for v in vertical
            if 10 < v["line_bbox"][0] - right < span * 0.7
            and 9 < y - v["line_bbox"][3] < 55
            and v["line_bbox"][3] - v["line_bbox"][1] > 50
        ]
        if (
            len(cross) == 1
            and len(sides) == 2
            and sides[0].text == sides[1].text
            and min(v.cx for v in sides) < left < right < max(v.cx for v in sides)
        ):
            detail = "Paired dimensions in the precast box section. Check the two extension lines and finishes."
            _select(item, section, "width", "Box opening width", detail)
            _select(cross[0], section, "height", "Box opening height", detail)


def _twin_box(item, words, horizontal):
    left, y, right, _ = item["line_bbox"]
    if right - left < 95:
        return
    mid = (left + right) / 2
    title = _section(words, mid, y, 28)
    if not title:
        return
    inner = sorted(
        (
            v
            for v in horizontal
            if left < v["line_bbox"][0] < v["line_bbox"][2] < right
            and 9 < y - v["line_bbox"][1] < 28
        ),
        key=lambda x: x["line_bbox"][0],
    )
    if len(inner) != 2 or inner[0]["value_mm"] != inner[1]["value_mm"]:
        return
    a, b, c, _ = inner[0]["line_bbox"]
    e, f, g, _ = inner[1]["line_bbox"]
    walls = [
        w
        for w in words
        if left < w.cx < right
        and 0 < b - w.cy < 9
        and re.fullmatch(r"\d{2,3}", w.text)
        and not (a < w.cx < c or e < w.cx < g)
    ]
    if not (
        0 < a - left < 18
        and 0 < right - g < 18
        and 0 < e - c < 35
        and abs(b - f) < 2
        and len(walls) == 4
        and len({w.text for w in walls}) == 1
        and 0
        <= int(item["value_mm"]) - 2 * int(inner[0]["value_mm"]) - 4 * int(walls[0].text)
        <= 100
    ):
        return
    _select(
        item,
        title,
        "width",
        "Overall twin box width",
        "Across both boxes. Check walls and joint gaps.",
    )
    for part in inner:
        _select(
            part,
            title,
            "width",
            "Individual box opening width",
            "Internal dimension in the twin box section.",
        )


def _pipe_length(item, items):
    left, y, right, _ = item["line_bbox"]
    extensions = [
        z
        for z in items
        if z["kind"] == "length"
        and "culvert extension" in z["label"].lower()
        and abs(_centre(z)[1] - _centre(item)[1]) < 2
    ]
    if item["kind"] != "unassigned" or len(extensions) != 2:
        return
    start, end = sorted((_centre(v)[0] for v in extensions))
    if 5 < left - start < 60 and 5 < end - right < 60 and right - left > 80:
        item.update(
            kind="length",
            label="Length between culvert extensions",
            label_bbox=[
                min(z["label_bbox"][0] for z in extensions),
                y,
                max(z["label_bbox"][2] for z in extensions),
                max(z["label_bbox"][3] for z in extensions),
            ],
            context="The two extensions are labelled on either side. Check the limits of the intervening run.",
        )


def _plan_width(words, items, vertical):
    """A transverse dimension next to the abutments in a bridge plan."""
    spans = [v for v in items if v["kind"] == "span" and v["label"] == "Clear span"]
    if len(spans) != 1 or len(vertical) != 1:
        return
    centre, y = _centre(spans[0])
    item = vertical[0]
    x, top, _, bottom = item["line_bbox"]
    if not (80 < bottom - top < 360 and 15 < top - y < 60 and x < centre):
        return
    plans = [w for w in words if w.token == "PLAN" and abs(w.cx - centre) < 35 and w.cy > bottom]
    if len(plans) != 1:
        return
    # Require two distinct abutment bubbles either side of the clear span
    # and wing-wall labels at all four corners. Do not use the sheet scale.
    supports = sorted(
        (w for w in words if w.token in {"WA", "EA", "NA", "SA"} and 0 < y - w.cy < 65),
        key=lambda w: w.cx,
    )
    if len(supports) != 2 or {w.token for w in supports} not in ({"WA", "EA"}, {"NA", "SA"}):
        return
    left, right = supports
    if not (
        x < left.cx < centre < right.cx
        and abs(left.cy - right.cy) < 3
        and abs((right.cx + left.cx) / 2 - centre) < 10
    ):
        return
    wings = [w for w in words if w.token == "WING" and y - 50 < w.cy < plans[0].cy]
    if len(wings) == 4 and all(
        any(u < w.cx < v and p < w.cy < q for w in wings)
        for u, v in ((0, left.cx), (right.cx, 1000))
        for p, q in ((y - 50, top), (bottom, plans[0].cy))
    ):
        _select(
            item,
            plans[0],
            "width",
            "Transverse width in bridge plan",
            "Dimension across the approach next to the abutment. Check both endpoints and the adjoining wing walls.",
        )


def assign(words, tokens, items, figures):
    if not tokens & {"BRIDGE", "SUBWAY", "UNDERPASS", "CULVERT", "CULVERTS"}:
        return
    horizontal = [
        v
        for v in figures
        if v["kind"] == "unassigned"
        and v["value_mm"].isdecimal()
        and v["line_bbox"][2] - v["line_bbox"][0] > 30
        and abs(v["line_bbox"][3] - v["line_bbox"][1]) <= 2
    ]
    vertical = [
        v
        for v in figures
        if v["kind"] == "unassigned"
        and v["value_mm"].isdecimal()
        and abs(v["line_bbox"][2] - v["line_bbox"][0]) <= 2
        and v["line_bbox"][3] - v["line_bbox"][1] > 30
    ]
    heights = [
        v
        for v in items
        if v["kind"] == "height"
        and v["value_mm"].isdecimal()
        and v.get("rotate_ccw") in (90, 270)
        and v["label"] == "Clear height"
    ]
    if len(horizontal) > 60 or len(vertical) > 30:
        return
    if {"BRIDGE", "PLAN", "PARAPET", "ABUTMENT", "WING", "CLEAR", "SPAN"} <= tokens:
        _plan_width(words, items, vertical)
    for item in horizontal:
        if item["kind"] != "unassigned":
            continue
        if "SECTION" in tokens and tokens & {"SUBWAY", "UNDERPASS"}:
            _box_section(
                item, words, tokens, [v for v in vertical if v["kind"] == "unassigned"], heights
            )
        if {"BOX", "PRECAST", "CULVERTS", "SECTION"} <= tokens:
            _twin_box(item, words, [v for v in horizontal if v["kind"] == "unassigned"])
        if "CULVERT" in tokens and "PIPES" in tokens:
            _pipe_length(item, items)
