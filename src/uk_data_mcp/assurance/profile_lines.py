"""Match dimensions to complete opposing arrows, with no scale conversion."""

from __future__ import annotations

import re

from . import dimensions as dim
from . import road_profiles as road
from .section_callouts import _fresh
from .title_block import join


def _measure(words, leaders):
    """Keep only figures with their own centred rule, in the orientation of the text."""
    for fig in words:
        if not (
            2 < fig.height < 12 and road._METRIC.fullmatch(fig.text) and road._clear(fig, words)
        ):
            continue
        found = [
            r
            for r in leaders
            if 0.32 < (r.y - fig.cy) / fig.height < 1.65
            and abs(r.x - fig.cx) < 0.63 * fig.height
            and r.left < fig.left
            and r.right > fig.right
        ]
        if len(found) == 1 and not any(
            w != fig
            and abs(w.cy - fig.cy) < 0.58 * fig.height
            and found[0].left < w.cx < found[0].right
            for w in words
        ):
            yield fig, found[0]


def _typical_views(words, vertical, horizontal, upright, restore):
    views = {}
    for row in dim._segments(words):
        label = join(row)
        if label.token in ("TYPICALPLAN", "TYPICALELEVATION"):
            if label.token in views:
                return
            views[label.token] = label
    if len(views) != 2:
        return
    plan, elevation = views["TYPICALPLAN"], views["TYPICALELEVATION"]
    if not 60 < elevation.cy - plan.cy < 520 or abs(plan.cx - elevation.cx) > 55:
        return
    wide = list(_measure(words, horizontal))
    high = list(_measure(vertical, upright))
    if len(wide) != 1 or len(high) != 2:
        return
    length, rule = wide[0]
    (width, side), (height, top) = sorted(high, key=lambda entry: -entry[0].cx)
    if not (
        abs(rule.x - plan.cx) < 38
        and rule.y < 1000 - side.right < 1000 - side.left < plan.cy
        and plan.cy < 1000 - top.right < 1000 - top.left < elevation.cy
        and 0 < side.y - rule.right < 72
        and 0 < top.y - rule.right < 72
        and abs(top.y - side.y) < 45
        and float(length.text[:-1]) > float(width.text[:-1])
    ):
        return
    # Require matching view identifiers *inside* both dimensioned objects.
    # A nearby detail or a different elevation cannot supply the height.
    ids = []
    for edge in (side, top):
        inside = [
            v.token
            for v in words
            if rule.left < v.cx < rule.right
            and 1000 - edge.right < v.cy < 1000 - edge.left
            and v.height >= 1.5 * length.height
            and re.fullmatch(r"[A-Z]{2,6}", v.token)
        ]
        if len(inside) != 1:
            return
        ids.extend(inside)
    if ids[0] != ids[1]:
        return
    for fig, line, kind, caption in (
        (length, rule, "length", plan),
        (width, side, "width", plan),
        (height, top, "height", elevation),
    ):
        name = "Typical " + ("elevation" if kind == "height" else "plan") + " " + kind
        if item := dim._candidate(
            kind, name, fig, fig.text[:-1], "m", "value", "layout", ref=caption
        ):
            item["line_bbox"] = line.box
            if fig is not length:
                item["rotate_ccw"] = 270
                for key in ("bbox", "line_bbox"):
                    item[key] = restore(item[key], 270)
            item["context"] = "Typical view. Check the object, orientation and issue before use."
            yield item


def _channel(words, vertical, note, horizontal):
    if not note or note["unit"] != "mm" or note["method"] != "layout":
        return
    if not any(w.token == "FREEBOARD" for w in vertical):
        return
    candidates = []
    water = []
    for row in dim._segments(words):
        phrase = join(row)
        if phrase.token == "WATERCOURSE":
            water.append(phrase)
        if not re.fullmatch(r"[1-9]\d{2,4} MIN(?:IMUM)?\.?", phrase.text.upper()):
            continue
        fig = row[0]
        if len(row) != 2 or not road._clear(fig, [v for v in words if v != row[1]]):
            continue
        found = [
            r
            for r in horizontal
            if r.left < phrase.left
            and phrase.right < r.right
            and abs(phrase.cx - r.x) < fig.height
            and 0.3 < (r.y - fig.cy) / fig.height < 1.55
        ]
        if len(found) == 1:
            candidates.append((fig, phrase, found[0]))
    if len(candidates) != 2:
        return
    (_, left, first), (_, right, second) = sorted(candidates, key=lambda entry: entry[2].x)
    if not (
        sum(
            first.right < w.cx < second.left and 0 < w.cy - first.y < 10 * left.height
            for w in water
        )
        == 1
        and abs(first.y - second.y) < left.height * 0.5
        and left.text == right.text
        and abs((first.right - first.left) - (second.right - second.left)) < left.height
    ):
        return
    for fig, phrase, line in candidates:
        if item := dim._candidate(
            "clearance",
            "Minimum horizontal clearance",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
            ref=phrase,
        ):
            item.update(
                raw=phrase.text,
                line_bbox=line.box,
                context="Minimum marked beside a watercourse. Verify the two arrow endpoints.",
            )
            yield item


def _road(words, horizontal):
    for fig, line in _measure(words, horizontal):
        if line.right - line.left < 10 * fig.height:
            continue
        above = [
            v
            for v in words
            if line.left < v.cx < line.right and 1.5 < (fig.cy - v.cy) / fig.height < 7
        ]
        if len(above) != 2:
            continue
        ref = join(sorted(above, key=lambda v: v.cx))
        if (
            ref.text.upper() == "EXISTING ROAD"
            and abs(ref.cx - fig.cx) < fig.height * 5
            and abs(above[0].cy - above[1].cy) < fig.height / 2
            and not any(
                w.token in {"VARIES", "MIN", "MAX", "TAPER", "VARIABLE"}
                and line.left < w.cx < line.right
                and abs(w.cy - fig.cy) < 3 * fig.height
                for w in words
            )
        ):
            if item := road._entry(fig, ref, "Road section"):
                item["line_bbox"] = line.box
                yield item


def read(source, words, vertical, note, existing, transform, restore):
    from .dimension_lines import _rules
    from .section_chains import Rule, _horizontal

    tokens = {v.token for v in words}
    channel = {"WATER", "COURSE", "ELEVATION"} <= tokens and note
    views = {"PLAN", "ELEVATION", "TYPICAL"} <= tokens and vertical
    road_section = {"EXISTING", "ROAD", "LANE", "SECTION", "VERGE"} <= tokens
    if not (channel or views or road_section):
        return
    turned = (vertical or {}).get(270, ())
    if not road_section and not any(
        v.token == "FREEBOARD" or road._METRIC.fullmatch(v.text) for v in turned
    ):
        return
    arrows = list(_rules(source, transform))
    horizontal = list(_horizontal(arrows))
    upright = [
        Rule(1000 - b, 1000 - a, x)
        for is_vertical, (a, b, x, gaps) in arrows
        if is_vertical and not gaps and 0 < a < b < 1000 and 1 < x < 999
    ]
    if channel:
        yield from _channel(words, turned, note, horizontal)
    if views:
        yield from _typical_views(words, turned, horizontal, upright, restore)
    if road_section:
        for item in _road(words, horizontal):
            if _fresh(item, existing):
                yield item
