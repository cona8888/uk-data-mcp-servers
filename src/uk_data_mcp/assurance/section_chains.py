"""Read printed sizes along section arrows. The distance between tips is never a size."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import dimensions as dim
from .title_block import join

_ROAD = {"CARRIAGEWAY", "VERGE", "LANE", "FOOTWAY", "HARDSTRIP", "RESERVE", "BRIDLEWAY"}
_LIMIT = re.compile(
    r"\b(?:MINIMUM|MAXIMUM|AOD|DATUM|LEVELS?|CH|CHAINAGE|OFFSET|GRADIENT|SLOPE|"
    r"NOT|VOID|CANCELLED|SCALE|TBC|SUPERSEDED|APPROXIMATELY)\b|[±~≈≤≥+%°=<>×]",
    re.I,
)
_METRE = re.compile(r"([0-9]{1,2}\.[0-9]{1,2})(m)?(\))?")
_MM = re.compile(r"[1-9][0-9]{2,5}")


@dataclass(frozen=True)
class Rule:
    left: float
    right: float
    y: float
    leader: tuple | None = None

    @property
    def x(self):
        return (self.right + self.left) / 2

    @property
    def box(self):
        return [round(n) for n in (self.left, self.y - 0.6, self.right, self.y + 0.6)]


def _horizontal(arrows, extra=()):
    unique = {}
    for vertical, (a, b, y, gaps) in arrows:
        if not vertical and not gaps and 0 <= a < b <= 1000 and 1 < y < 999:
            rule = Rule(a, b, y)
            unique[tuple(rule.box)] = rule
        if len(unique) > 180:
            return []
    for rule in extra:
        unique[tuple(rule.box)] = rule
    return list(unique.values()) if len(unique) <= 180 else []


def _close(words, v):
    return sorted(
        (
            w
            for w in words
            if w is not v
            and abs(w.cy - v.cy) < 0.45 * v.height
            and max(v.left - w.right, w.left - v.right) < 1.05 * v.height
        ),
        key=lambda w: w.left,
    )


def _qualified(words, fig, leader=None):
    """Include only unambiguous, complete variants. Preserve the qualification in the output."""
    near = _close(words, fig)
    if leader and len(near) == 1 and re.fullmatch(r"[AM]\d{1,4}", near[0].text):
        # A road name can follow an adjacent label just beyond the end
        # of the leader. Confirm both the caption and the separation.
        road = near[0]
        if (
            leader[0] <= fig.left < fig.right <= leader[1] < road.left
            and road.left - fig.right > 0.65 * fig.height
            and any(
                w.token in {"NORTHBOUND", "SOUTHBOUND", "EASTBOUND", "WESTBOUND"}
                and 0 < w.left - road.right < fig.height
                and abs(w.cy - road.cy) < 0.3 * fig.height
                for w in words
            )
        ):
            near = []
    if any(_LIMIT.search(w.text) for w in near):
        return
    # Two neighbouring dimension values can be very close. Neither may overlap.
    if any(w.right > fig.left and w.left < fig.right for w in near):
        return
    near = [v for v in near if not _MM.fullmatch(v.text) and not _METRE.fullmatch(v.text)]
    if not near:
        if not fig.text.endswith(")"):
            return fig, ""
        return
    run = sorted([*near, fig], key=lambda w: w.left)
    masks = {
        ("(MIN.", "#"): "Minimum ",
        ("(VARIES)", "#", "MIN"): "Variable minimum ",
        ("#", "APPROX"): "Approximate ",
        ("#", "APPROX."): "Approximate ",
        ("VERGE", "#"): "",
        ("#", "CARRIAGEWAY"): "",
    }
    key = tuple("#" if v is fig else v.text.upper() for v in run)
    if key in masks and fig.text.endswith(")") == (key[0] == "(MIN."):
        return join(run), masks[key]


def _measurement(fig, full, rule, note, ref, kind, label, context):
    suffix = fig.text.rstrip(")").endswith("m")
    number = fig.text.rstrip(")").removesuffix("m")
    item = dim._candidate(
        kind,
        label,
        fig,
        number,
        "m" if suffix else note["unit"],
        "value" if suffix else "sheet_note",
        "layout",
        ref=ref,
        note=None if suffix else note,
    )
    if item:
        return {**item, "line_bbox": rule.box, "raw": full.text, "context": context}


def _pairs(words, rulers, metric):
    figures = [
        v for v in words if 2.2 < v.height < 14 and (_METRE if metric else _MM).fullmatch(v.text)
    ]
    if len(figures) > 300:
        return
    for rule in rulers:
        options = []
        a, b, y = rule.leader or (rule.left, rule.right, rule.y)
        for v in figures:
            if not (
                0.36 < (y - v.cy) / v.height < (3.95 if metric else 3.15)
                or (
                    rule.leader
                    and abs(v.cy - y) < 0.28 * v.height
                    and min(abs(v.left - b), abs(v.right - a)) < v.height * 0.65
                )
            ):
                continue
            x = (a + b) / 2
            if abs(v.cx - x) > 3 * v.height:
                continue
            if not (part := _qualified(words, v, rule.leader if metric else None)):
                continue
            full, prefix = part
            centre = min(abs(w.cx - x) for w in (v, full))
            if rule.leader and max(a - v.right, v.left - b) < 0.5 * v.height:
                centre = 0
            if centre > min(v.height * 0.93, (b - a) * 0.26):
                continue
            if (y - v.cy) > 1.65 * v.height and metric and prefix != "Minimum ":
                continue
            if not metric and not rule.leader and full is v and (v.left <= a or v.right >= b):
                continue
            options.append((v, full, prefix))
        if not metric and len(options) > 1:
            # A narrow feature can have an offset leader one row above a
            # second feature. Require distinct lines for the two labels.
            close = [q for q in options if 0.36 < (y - q[0].cy) / q[0].height < 1]
            if len(close) == 1 and all(
                q == close[0]
                or any(
                    other.leader
                    and other is not rule
                    and other.leader[0] <= q[0].cx <= other.leader[1]
                    and 0.36 < (other.leader[2] - q[0].cy) / q[0].height < 1
                    for other in rulers
                )
                for q in options
            ):
                options = close
        if len(options) == 1:
            yield rule, *options[0]


def road_sheet(words, tokens):
    return (
        25 <= len(words) <= 2600
        and "CROSS" in tokens
        and bool({"SECTION", "SECTIONS"} & tokens)
        and (
            "CARRIAGEWAY" in tokens
            or {"VERGE", "CENTRAL", "RESERVE"} <= tokens
            and ({"EASTBOUND", "WESTBOUND"} <= tokens or {"NORTHBOUND", "SOUTHBOUND"} <= tokens)
        )
        and len(_ROAD & tokens) >= 3
        and sum(bool(_METRE.fullmatch(w.text)) for w in words) >= 4
    )


def road(words, note, arrows, extra=()):
    """Decimal metre chains in a labelled highway cross-section, separate from ordinate tables."""
    rules = _horizontal(arrows, extra)
    pairs = list(_pairs(words, rules, True))
    if len(pairs) < 4:
        return
    captions = [v for v in words if v.token in _ROAD]
    for rule, v, full, prefix in pairs:
        h = v.height
        close = [w for w in captions if abs(w.cx - rule.x) < 4 * h and abs(w.cy - rule.y) < 22 * h]
        row = [u for u, *_ in pairs if abs(u.y - rule.y) < h * 0.95]
        if (not close or len(row) < 2) and not (
            rule.leader
            and any(
                abs(u.y - rule.y) < 5 * h
                and min(abs(u.left - rule.right), abs(u.right - rule.left)) < 1
                for u, *_ in pairs
                if u != rule
            )
            or len(row) >= 2
            and any(abs(w.cy - rule.y) < 18 * h for w in captions)
            or len(pairs) > 12
            and any(
                abs(w.cy - rule.y) < 8 * h
                and w.token in {"POND", "VERGE", "BRIDLEWAY", "ROAD", "RETAINING"}
                and abs(w.cx - rule.x) < 2 * h
                for w in words
            )
            or close
            and len(pairs) >= 8
            and any(abs(w.cx - rule.x) < 2 * h for w in close)
        ):
            continue
        if not close:
            close = [w for w in captions if abs(w.cy - rule.y) < 18 * h]
        if not close or sum(f is v for _, f, *_ in pairs) != 1:
            continue
        if any(
            abs(w.cy - v.cy) < 1.3 * h and abs(w.cx - v.cx) < 3.5 * h and _LIMIT.search(w.text)
            for w in words
            if w is not v
        ):
            continue
        ref = min(close, key=lambda w: abs(w.cx - rule.x) + abs(w.cy - rule.y))
        if not v.text.endswith(("m", "m)")) and len(v.text.partition(".")[2]) != 2:
            if not (
                ref.token == "CARRIAGEWAY"
                and abs(ref.cx - v.cx) < h
                and abs(ref.cy - v.cy) < h * 1.7
                and any(f.text.endswith("m") for u, f, *_ in pairs if u in row)
            ):
                continue
        name = "road section width" if prefix else "Road section width"
        item = _measurement(
            v,
            full,
            rule,
            note,
            ref,
            "width",
            prefix + name,
            "Printed across a road cross-section. The nearby caption locates the row. "
            "Check the arrow endpoints and any qualifiers before assigning a feature.",
        )
        if item:
            yield item
    yield from _labelled_heights(words)


def _labelled_heights(words):
    """Specific, explicit high-level road notes. Keep maximum and datum qualifiers."""
    for row in dim._segments(words):
        if len(row) not in (4, 6) or row[0].cx > 830:
            continue
        group = join(row)
        match = re.fullmatch(
            r"(MAX HEIGHT|HEIGHT ABOVE GROUND LEVEL) = ([1-9]\d?\.\d{1,2})m", group.text, re.I
        )
        if not match or any(
            v.token in {"NOT", "PROPOSED", "TBC", "EXAMPLE", "ESTIMATED", "APPROX", "FOR"}
            and group.left - 8 * group.height < v.cx < group.right + group.height
            and abs(v.cy - group.cy) < 2 * group.height
            for v in words
        ):
            continue
        name = "Maximum height" if row[0].token == "MAX" else "Height above ground level"
        result = dim._candidate(
            "height", name, row[-1], match[2], "m", "value", "layout", ref=join(row[:-2])
        )
        if result:
            yield {
                **result,
                "context": "Read the printed height and check the leader, datum and limits on the original.",
            }


def bridge(words, note, arrows, tokens, extra=()):
    """Labelled spans, cross-section widths and repeated steel girder centres."""
    rules = _horizontal(arrows, extra)
    pairs = list(_pairs(words, rules, False))
    if not pairs:
        return
    caps = [v for v in words if v.token in _ROAD | {"SPAN", "GIRDER", "GIRDERS", "REDWAY"}]
    spans, widths = [], []
    for rule, v, full, prefix in pairs:
        h = v.height
        neighbours = [(u, w) for u, w, *_ in pairs if abs(rule.y - u.y) < 0.6 * h]
        if len(neighbours) < 2 or sum(t is v for _, t, *_ in pairs) != 1:
            continue
        refs = [w for w in caps if abs(w.cx - rule.x) < 2 * h and abs(w.cy - v.cy) < 5 * h]
        if any(w.token == "SPAN" for w in refs) and "PIER" in tokens:
            spans.append((rule, v, full, prefix, next(w for w in refs if w.token == "SPAN")))
        elif any(w.token in _ROAD | {"REDWAY"} for w in refs) and "CARRIAGEWAY" in tokens:
            cap = min(
                (w for w in refs if w.token in _ROAD | {"REDWAY"}), key=lambda w: abs(w.cx - rule.x)
            )
            widths.append((rule, v, full, prefix, cap))
        elif "GIRDER" in tokens and "SECTION" in tokens and len(neighbours) >= 4:
            girders = [w for w in caps if w.token == "GIRDER" and abs(rule.y - w.cy) < 3 * h]
            ordered = sorted(neighbours, key=lambda x: x[0].left)
            if (
                len(girders) == 1
                and all(w.text == v.text for _, w in neighbours)
                and all(abs(u.right - r.left) < 1 for (u, _), (r, _) in zip(ordered, ordered[1:]))
                and ordered[0][0].left - 13 * h < girders[0].cx < ordered[-1][0].right + 13 * h
            ):
                if item := _measurement(
                    v,
                    full,
                    rule,
                    note,
                    girders[0],
                    "spacing",
                    "Girder spacing",
                    "Repeated centres across a girder section. Check the two extension lines.",
                ):
                    yield item
    # Opposing heads can sit outside a narrow extension. Only accept those
    # positions as part of a documented road width chain.
    for rule, v, full, prefix in pairs:
        h = v.height
        group = [
            entry
            for entry in widths
            if abs(entry[0].y - rule.y) < h * (2.3 if rule.leader else 0.6)
        ]
        if not any(cap.token == "CARRIAGEWAY" for *_, cap in group):
            continue
        if any(u == rule for u, *_ in group):
            continue
        if (
            len(group) >= 2
            and int(v.text) <= 3600
            and sum(w is v for _, w, *_ in pairs) == 1
            and any(
                abs(u.left - rule.right) < h * 0.4 or abs(u.right - rule.left) < h * 0.4
                for u, *_ in group
            )
        ):
            widths.append(
                (rule, v, full, prefix, min(group, key=lambda a: abs(a[0].x - rule.x))[-1])
            )
    for group, kind in ((spans, "span"), (widths, "width")):
        for rule, v, full, prefix, ref in group:
            row = [
                u for u in group if abs(rule.y - u[0].y) < v.height * (2.3 if rule.leader else 0.6)
            ]
            if len(row) < 2 or (
                kind == "width" and not any(u[-1].token == "CARRIAGEWAY" for u in row)
            ):
                continue
            label = "Bridge span" if kind == "span" else "Section width"
            if prefix:
                label = prefix + label.lower()
            if item := _measurement(
                v,
                full,
                rule,
                note,
                ref,
                kind,
                label,
                "Printed between dimension arrows. Confirm the feature, endpoints and any limits.",
            ):
                yield item
    yield from _overall(pairs, spans, widths, words, note, tokens)
    if {"PARAPET", "CARRIAGEWAY", "CENTRAL", "RESERVE"} <= tokens:
        yield from _side_widths(pairs, widths, note)


def _side_widths(pairs, widths, note):
    """Look for symmetric, short outer dimensions at the same scale as the lanes."""
    for u, v, full, prefix in pairs:
        if not u.leader or prefix or v is not full or any(u == a for a, *_ in widths):
            continue
        h = v.height
        lanes = [
            a
            for a in widths
            if a[-1].token == "CARRIAGEWAY"
            and abs(a[0].y - u.y) < 3 * h
            and abs(a[0].x - a[-1].cx) < h
        ]
        if len(lanes) != 2 or lanes[0][1].text != lanes[1][1].text:
            continue
        a, b = sorted(lanes, key=lambda a: a[0].x)
        mid = (a[0].x + b[0].x) / 2
        unit = (a[0].right - a[0].left) / int(a[1].text)
        if not (
            0.94 < unit * int(v.text) / (u.right - u.left) < 1.06
            and (
                (u.right < a[0].left and u.left > a[0].left - 16 * h)
                or (u.left > b[0].right and u.right < b[0].right + 16 * h)
            )
        ):
            continue
        mirror = [
            j
            for j, k, *_ in pairs
            if j.leader
            and k.text == v.text
            and (j.x - mid) * (u.x - mid) < 0
            and abs((j.x + u.x) / 2 - mid) < 2 * h
            and abs(u.y - j.y) < h
            and abs((u.right - u.left) - (j.right - j.left)) < 0.35
        ]
        if len(mirror) != 1:
            continue
        ref = a[-1] if u.x < mid else b[-1]
        if item := _measurement(
            v,
            v,
            u,
            note,
            ref,
            "width",
            "Outer section width",
            "Matching outer intervals on the section. Verify the faces and relationship to the parapet.",
        ):
            yield item


def _overall(pairs, spans, widths, words, note, tokens):
    """Keep enclosing dimensions separate from the individual spans and widths."""
    for rule, fig, full, prefix in pairs:
        if int(fig.text) < 10000 or rule.right - rule.left < 110 or rule.leader:
            continue
        related = [
            p
            for p in widths
            if rule.left - 1 <= p[0].left < p[0].right <= rule.right + 1
            and 2 * fig.height < p[0].y - rule.y < 9 * fig.height
        ]
        if (
            len(related) >= 3
            and any(p[-1].token == "CARRIAGEWAY" for p in related)
            and abs(min(p[0].left for p in related) - rule.left) < fig.height * 2
            and abs(max(p[0].right for p in related) - rule.right) < fig.height * 2
        ):
            # A labelled opening can enclose the entire road. The lane
            # dimensions below it cannot relabel the span as a road width.
            if any(
                w.token in {"SPAN", "OPENING", "HEADROOM", "CLEARANCE"}
                and w.left - 2 * fig.height <= fig.cx <= w.right + 2 * fig.height
                and abs(w.cy - fig.cy) < 2.5 * fig.height
                for w in words
            ):
                continue
            kind, label, ref = (
                "width",
                "Overall section width",
                next(p[-1] for p in related if p[-1].token == "CARRIAGEWAY"),
            )
        elif (
            {"ELEVATION", "PARAPET", "BRIDGE"} <= tokens
            and rule.right - rule.left > 250
            and (
                len(
                    [
                        v
                        for v in spans
                        if 2 * fig.height < rule.y - v[0].y < 11 * fig.height
                        and rule.left < v[0].left < v[0].right < rule.right
                    ]
                )
                >= 2
                or "UNDERPASS" in tokens
                and any(
                    w.token == "PARAPET"
                    and 0 < w.cy - rule.y < 3 * fig.height
                    and rule.left < w.cx < rule.right
                    for w in words
                )
            )
        ):
            points = [
                w
                for w in words
                if w.token == "ELEVATION" and 0 < w.cy - rule.y < 340 and abs(w.cx - rule.x) < 80
            ]
            if len(points) != 1:
                continue
            kind, label, ref = "length", "Length on bridge elevation", points[0]
        else:
            continue
        if item := _measurement(
            fig,
            full,
            rule,
            note,
            ref,
            kind,
            prefix + label.lower() if prefix else label,
            "Overall dimension shown above the structure. Check the extent against the extension lines.",
        ):
            yield item
