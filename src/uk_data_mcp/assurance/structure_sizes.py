"""Printed bridge and gantry sizes with the limits of each callout preserved."""

from __future__ import annotations

import re

from . import dimensions as dim
from .title_block import bbox, join

_SIZE = re.compile(r"[1-9]\d{2,5}")
_BAD = re.compile(
    r"\b(?:NOT|TOLERANCE|DRAFT|TBC|TO|EXAMPLE|VOID|OBSOLETE|CANCELLED|REDUCED|"
    r"MINIMUM|MAXIMUM|APPROX\w*|NOMINAL|EXCEPT|LEVEL|OFFSET|CHAINAGE|CH|AOD)\b|[±≈+*/×<>]",
    re.I,
)


def _note(note, kind, name, figure, caption, *, raw=None):
    item = dim._candidate(
        kind, name, figure, figure.text, "mm", "sheet_note", "layout", note=note, ref=caption
    )
    if item:
        yield {
            **item,
            "raw": raw or figure.text,
            "context": f"{name}. Confirm the endpoints, measurement direction and drawing issue.",
        }


def _unqualified(row, words):
    label = join(row)
    h = row[0].height
    return not any(
        v not in row
        and label.left - 2 * h < v.cx < label.right + 2 * h
        and abs(v.cy - label.cy) < 1.1 * h
        and _BAD.search(v.text)
        for v in words
    )


def _paired_spans(words, rows, note):
    """Two measurements of a span. Keep the skew and square readings independent."""
    axes = [w for w in words if w.token in {"ABUTMENT", "PIER"}]
    lower = [
        row
        for row in rows
        if 2 <= len(row) <= 5
        and _SIZE.fullmatch(row[0].text)
        and "".join(v.text for v in row[1:]) == "(SQUARE)"
    ]
    for row in rows:
        if len(row) != 2 or row[1].text != "(SKEW)" or not _SIZE.fullmatch(row[0].text):
            continue
        first = join(row)
        h = row[0].height
        if not 2 < h < 16 or not _unqualified(row, words):
            continue
        mates = [
            r
            for r in lower
            if 1.15 * h < r[0].cy - first.cy < 2.2 * h
            and abs(join(r).cx - first.cx) < 0.32 * h
            and abs(r[0].height - h) < 0.14 * h
        ]
        if len(mates) != 1 or not _unqualified(mates[0], words):
            continue
        second = mates[0]
        if not 1 <= int(row[0].text) / int(second[0].text) < 1.6:
            continue
        supports = sorted(
            [w for w in axes if 0.7 * h < first.cy - w.cy < 3 * h], key=lambda w: w.cx
        )
        if not (
            3 <= len(supports) <= 10
            and supports[0].token == supports[-1].token == "ABUTMENT"
            and all(w.token == "PIER" for w in supports[1:-1])
            and any(
                a.cx - 5 * h < first.cx < b.cx - 1.5 * h
                and abs((a.cx + b.cx) / 2 - first.cx) < 5 * h
                for a, b in zip(supports, supports[1:])
            )
        ):
            continue
        for r, name in ((row, "Skew span"), (second, "Square span")):
            yield from _note(note, "span", name, r[0], join(r[1:]), raw=join(r).text)


def _paired_decks(rows, words, note):
    """Two adjacent structures may be drawn in one view."""
    directions = {"EAST": "WEST", "NORTH": "SOUTH", "WEST": "EAST", "SOUTH": "NORTH"}
    found = []
    for row in rows:
        if not (4 <= len(row) <= 10 and _unqualified(row, words)):
            continue
        box = join(row)
        if m := re.fullmatch(r"TOTAL LENGTH OF (\w+) OVERBRIDGE [1-9]\d{3,5}", box.text):
            found.append(("length", "overbridge length", m[1], row[-1], row[:-1]))
        elif m := re.fullmatch(
            r"[1-9]\d{3,5} WIDTH OF THE DECK FOR (\w+) OVERBRIDGE \(SQUARE\)", box.text
        ):
            found.append(("width", "square deck width", m[1], row[0], row[1:]))
        elif m := re.fullmatch(
            r"[1-9]\d{3,5} (\w+) CARRIAGEWAY \(SQUARE\)(?: VARIES| VARGE)?", box.text
        ):
            if len(row) > 4 and row[4].left - row[3].right < row[0].height:
                continue
            found.append(("width", "square carriageway width", m[1], row[0], row[1:4]))
    edges = [
        r for r in rows if len(r) == 2 and re.fullmatch(r"[1-9]\d{2} \(SQUARE\)", join(r).text)
    ]
    if (
        len(edges) == 2
        and edges[0][0].text == edges[1][0].text
        and abs(edges[0][0].cy - edges[1][0].cy) < 1
    ):
        left, right = sorted((join(r) for r in edges), key=lambda w: w.cx)
        between = [
            (name, side)
            for kind, name, side, fig, parts in found
            if kind == "width"
            and left.cx < fig.cx < right.cx
            and abs(left.cy - fig.cy) < 6 * fig.height
        ]
        if (
            len(set(between)) == 4
            and {q[0] for q in between} == {"square carriageway width", "square deck width"}
            and len({q[1] for q in between}) == 2
        ):
            for edge in edges:
                if _unqualified(edge, words):
                    yield from _note(
                        note, "width", "Square edge width in deck section", edge[0], edge[1]
                    )
    for kind, name, side, fig, parts in found:
        if side not in directions:
            continue
        if (
            sum(
                other == name
                and end == directions[side]
                and abs(v.cx - fig.cx) < fig.height
                and 1.1 * fig.height < abs(v.cy - fig.cy) < 2.2 * fig.height
                for _, other, end, v, _ in found
            )
            != 1
        ):
            continue
        yield from _note(note, kind, f"{side.title()} {name}", fig, join(parts))


def _top_widths(words, rows, note, clear):
    for row in rows:
        if not 1 <= len(row) <= 4 or not re.fullmatch("WIDTH OF (THE )?DECK|NMU", join(row).text):
            continue
        label = join(row)
        h = label.height
        above = [
            v
            for v in words
            if _SIZE.fullmatch(v.text)
            and abs(v.cx - label.cx) < 0.4 * h
            and 1.35 * h < label.cy - v.cy < 2.3 * h
            and 0.8 * h < v.height < 1.25 * h
        ]
        if len(above) != 1 or not clear([above[0], *row], words):
            continue
        fig = above[0]
        if label.token == "NMU":
            if not (
                any(
                    v.token in {"PARAPET", "BEARING", "CARRIAGEWAY", "VERGE"}
                    and abs(v.cx - fig.cx) < 34 * h
                    and abs(v.cy - label.cy) < 16 * h
                    for v in words
                )
                or any(
                    v.token == "NMU"
                    and abs(v.cx - label.cx) < h
                    and abs(v.cy - label.cy) > 20 * h
                    and any(
                        z.text == fig.text
                        and 1.35 * h < v.cy - z.cy < 2.3 * h
                        and abs(v.cx - z.cx) < 0.4 * h
                        for z in words
                    )
                    for v in words
                )
            ):
                continue
            yield from _note(note, "width", "NMU width", fig, label)
            continue
        yield from _note(note, "width", "Deck width", fig, label)
        # Confirm a matching pair of small outer values above a row of
        # carriageway and verge captions. Never add them to the deck total.
        caps = [
            v for v in words if 2 * h < v.cy - label.cy < 6 * h and abs(v.cx - label.cx) < 42 * h
        ]
        if not {"CARRIAGEWAY", "VERGE"} <= {v.token for v in caps}:
            continue
        side = [
            v
            for v in words
            if 0.67 * h < v.cy - label.cy < 3.5 * h
            and 7 * h < abs(v.cx - label.cx) < 41 * h
            and re.fullmatch(r"[1-9]\d{2}", v.text)
            and _unqualified([v], words)
        ]
        if (
            len(side) == 2
            and side[0].text == side[1].text
            and abs(side[0].cy - side[1].cy) < 0.6 * h
        ):
            left, right = sorted(side, key=lambda v: v.cx)
            if left.cx < min(
                v.cx for v in caps if v.token in {"CARRIAGEWAY", "VERGE"}
            ) and right.cx > max(v.cx for v in caps if v.token in {"CARRIAGEWAY", "VERGE"}):
                for v in side:
                    yield from _note(note, "width", "Edge width in deck section", v, label)


def _deck_notes(words, rows, note, clear):
    for row in rows:
        if len(row) > 10 or not row:
            continue
        phrase = join(row)
        if (
            len(row) == 3
            and _SIZE.fullmatch(row[0].text)
            and [v.text for v in row[1:]] == ["HIGH", "PARAPET"]
            and clear(row, words)
        ):
            yield from _note(note, "height", "Parapet height", row[0], join(row[1:]))
        if (
            len(row) == 2
            and row[0].token == "POSTS"
            and (m := re.fullmatch(r"AT([1-9]\d{2,3})C/C", row[1].text))
            and clear(row, words)
        ):
            item = dim._candidate(
                "spacing",
                "Post spacing",
                row[1],
                m[1],
                "mm",
                "sheet_note",
                "layout",
                note=note,
                ref=row[0],
            )
            if item:
                yield item
        for i, fig in enumerate(row):
            parsed = re.fullmatch(r"([1-9]\d{1,3})mm", fig.text)
            if not parsed or not _unqualified([fig], words):
                continue
            caption = " ".join(v.text for v in row[i + 1 :])
            if caption not in {"THK REINFORCED", "MIN THICK", "REINFORCED"}:
                continue
            h = fig.height
            endings = [
                r
                for r in rows
                if len(r) == 2
                and r[0].token == "CONCRETE"
                and r[1].token == "DECK"
                and abs(r[0].left - fig.left) < 0.5 * h
                and 0.8 * h < r[0].cy - fig.cy < 4.4 * h
            ]
            if len(endings) != 1:
                continue
            scope = join(row[i + 1 :] + endings[0])
            name = (
                "Minimum deck thickness" if caption.startswith("MIN") else "Concrete deck thickness"
            )
            if item := dim._candidate(
                "thickness", name, fig, parsed[1], "mm", "value", "layout", ref=scope
            ):
                yield {
                    **item,
                    "raw": join(row[i:]).text,
                    "context": "Check the layer and any minimum requirement against the full deck note.",
                }
        if len(row) >= 2 and "INCLUDING" in phrase.text:
            for a, b in zip(row, row[1:]):
                if a.token != "INCLUDING" or not _SIZE.fullmatch(b.text):
                    continue
                h = b.height
                foot = [
                    r
                    for r in rows
                    if len(r) >= 2
                    and r[0].token == "MIN"
                    and r[1].token in {"REDWAY", "CYCLEWAY", "FOOTWAY"}
                    and abs(r[0].left - a.left) < h
                    and 0.85 * h < r[0].cy - a.cy < 1.6 * h
                ]
                if len(foot) == 1 and any(
                    w.token == "VERGE"
                    and 0.85 * h < a.cy - w.cy < 1.6 * h
                    and 0 < w.cx - a.left < 6 * h
                    for w in words
                ):
                    yield from _note(
                        note,
                        "width",
                        "Minimum width included in verge",
                        b,
                        join(foot[0][:2]),
                        raw=join([a, b, *foot[0][:2]]).text,
                    )


def read(rows, words, note, tokens, clear):
    if not (tokens & {"OVERBRIDGE", "UNDERBRIDGE", "BRIDGE", "VIADUCT", "FOOTBRIDGE"}):
        return
    if {"ELEVATION", "ABUTMENT", "PIER", "SKEW"} <= tokens:
        yield from _paired_spans(words, rows, note)
    if {"OVERBRIDGE", "SQUARE", "DECK", "CARRIAGEWAY"} <= tokens:
        yield from _paired_decks(rows, words, note)
    if {"ELEVATION", "SECTION", "PARAPET"} <= tokens:
        yield from _top_widths(words, rows, note, clear)
    if {"PARAPET", "CARRIAGEWAY"} <= tokens:
        yield from _deck_notes(words, rows, note, clear)


def assign(words, figures):
    """Require both arrow ends to have labelled support centrelines."""
    supports = [v for v in words if v.token in {"PIER", "ABUTMENT"}]
    for item in figures:
        if item["kind"] != "unassigned" or not _SIZE.fullmatch(item["raw"]):
            continue
        if not item.get("line_bbox"):
            continue
        x, y, r, b = item["line_bbox"]
        if r - x < 35 or abs(y - b) > 2:
            continue
        h = item["bbox"][3] - item["bbox"][1]
        points = []
        for s in supports:
            if abs(s.cy - y) > 2.85 * h or not 0.75 * h < s.height < 1.3 * h:
                continue
            marks = [
                v
                for v in words
                if v.token in {"CL", "C", "L", "LOF", "CLOF"}
                and 0 < s.left - v.left < 3.2 * h
                and abs(s.cy - v.cy) < 0.6 * h
            ]
            if not marks:
                continue
            m = min(marks, key=lambda c: c.left)
            axis = m.left + 0.18 * (m.right - m.left) if m.token in {"CLOF", "LOF"} else m.cx
            if abs(axis - x) < 0.52 * h or abs(axis - r) < 0.52 * h:
                points.append((axis, s))
        if len(points) != 2 or abs(points[0][0] - points[1][0]) < r - x - 1.1 * h:
            continue
        if any(
            w.token in {"SKEW", "SQUARE", "CLEAR", "TOTAL", "LENGTH"}
            and x < w.cx < r
            and abs(w.cy - y) < 3 * h
            for w in words
        ):
            continue
        item.update(
            kind="span",
            label="Span between support centrelines",
            label_bbox=bbox(join([s for _, s in points])),
            context="Check support axes, skew and measurement direction on the elevation.",
        )


def vertical_limits(words, rotated, note, arrows, tokens):
    """Keep a local minimum, its direction, and the two arrow tips together."""
    from .recognition import _turned_box
    from .title_block import Word

    if len(rotated) > 800 or len(words) > 2600:
        return
    for row in dim._segments(rotated):
        if len(row) != 2 or not re.fullmatch(r"[1-9]\d{3} (?:MIN|\(MIN\))", join(row).text):
            continue
        caption = join(row)
        y = 1000 - caption.cx
        h = caption.height
        rules = [
            (a, b, x)
            for vertical, (a, b, x, gaps) in arrows
            if vertical
            and not gaps
            and 0.4 * h < x - caption.cy < 1.8 * h
            and abs((a + b) / 2 - y) < 0.5 * h
            and a < 1000 - caption.right
            and b > 1000 - caption.left
        ]
        if len(rules) != 1:
            continue
        a, b, x = rules[0]
        if (
            {"DECK", "FALL", "VERGE", "RAISED", "SECTION"} <= tokens
            and any(v.token == "FALL" and 0 < v.cx - x < 12 * h and a < v.cy < b for v in words)
            and any(
                v.token == "VERGE" and 0 < a - v.cy < 10 * h and abs(v.cx - x) < 8 * h
                for v in words
            )
        ):
            label, kind = "Minimum height above deck", "height"
        elif {"MVL", "RAILWAY", "ELEVATION"} <= tokens and any(
            v.token == "RAILWAY" and abs(v.cx - x) < 18 * h and a < v.cy < b for v in words
        ):
            label, kind = "Minimum vertical clearance at railway", "clearance"
        else:
            continue

        def original(w):
            return Word(w.text, *_turned_box((w.left, w.top, w.right, w.bottom), 270))

        for q in _note(note, kind, label, original(row[0]), original(caption), raw=caption.text):
            q["line_bbox"] = [round(x - 0.6), round(a), round(x + 0.6), round(b)]
            yield q


def clearances(rows, words, note, tokens, clear):
    labels = [r for r in rows if 1 <= len(r) <= 2 and join(r).text == "HEAD ROOM"]
    for row in rows:
        if len(row) == 2 and _SIZE.fullmatch(row[0].text) and row[1].token == "MIN":
            fig = row[0]
            below = [
                r
                for r in labels
                if abs(join(r).cx - join(row).cx) < fig.height
                and 0.81 * fig.height < r[0].cy - fig.cy < 1.58 * fig.height
            ]
            if len(below) == 1 and clear(row + below[0], words):
                yield from _note(
                    note, "clearance", "Minimum headroom", fig, join([row[1], *below[0]])
                )
    if not {"GANTRY", "ELEVATION", "PLAN", "WORKING"} <= tokens:
        return
    for row in rows:
        if len(row) != 3:
            continue
        val = join(row)
        if re.fullmatch(r"[1-9]\d{3} \+ SAG", val.text):
            unit, number, subs = "mm", row[0].text, [r"MIN(?:I|U)MUM HEADROOM"]
        elif re.fullmatch(r"[1-9]\.\d{1,2}M PLUS SAG", val.text):
            unit, number, subs = (
                "m",
                row[0].text[:-1],
                [r"CURVE COMPENSATION", r"MINIMUM CLEARANCE"],
            )
        else:
            continue
        group = row[:]
        for pattern in subs:
            matches = [
                r
                for r in rows
                if len(r) == 2
                and re.fullmatch(pattern, join(r).text)
                and abs(join(r).cx - val.cx) < val.height
                and 0.8 * val.height < r[0].cy - group[-1].cy < 1.62 * val.height
            ]
            if len(matches) != 1:
                break
            group.extend(matches[0])
        else:
            if not clear(group, words):
                continue
            total = join(group)
            item = dim._candidate(
                "clearance",
                "Base term only, sag allowance required",
                row[0],
                number,
                unit,
                "sheet_note" if unit == "mm" else "value",
                "layout",
                note=note if unit == "mm" else None,
                ref=total,
            )
            if item:
                yield {
                    **item,
                    "raw": total.text,
                    "context": "Base term only. Sag and any curve compensation remain unresolved. "
                    "No usable clearance can be determined from this figure.",
                }
