"""Read minimum headroom and qualified spans without discarding their conditions."""

from __future__ import annotations

import math
import re

from .title_block import join


def title_letter(words, hits):
    """Preserve a separated parenthesised drawing suffix before a labelled issue."""
    from .drawing import drawing_identifier

    ids = [h for h in hits if h["key"] == "drawing_id"]
    issues = [h for h in hits if h["key"] == "revision"]
    if len(ids) != 1 or len(issues) != 1:
        return
    item = ids[0]
    if item["label"] != "Drawing number" or not re.fullmatch(
        r"[A-Z]{2}[0-9]{6}/[A-Z]{2,6}/[0-9]+(?:\.[0-9]+){1,4}", item["value"]
    ):
        return
    x, t, b, z = item["bbox"]
    h = z - t
    a, u, _, v = issues[0]["bbox"]
    if not (h >= 4 and b + h < a and abs(u + v - t - z) < 0.55 * h):
        return
    rest = [w for w in words if b <= w.cx < a - 1 and abs(w.cy - (t + z) / 2) < 0.6 * h]
    if len(rest) != 1:
        return
    tail = rest[0]
    if (
        not re.fullmatch(r"\([A-Z]\)", tail.text)
        or not 0.75 * h < tail.height < 1.25 * h
        or not -0.04 * h < tail.left - b < 0.6 * h
        or tail.right + h > a
    ):
        return
    rev = [
        w
        for w in words
        if w.token == "REV"
        and abs(w.cx - (a + issues[0]["bbox"][2]) / 2) < h
        and 0.35 * h < t - w.cy < 1.6 * h
    ]
    value = item["value"] + tail.text
    if len(rev) == 1 and drawing_identifier(value):
        item.update(
            value=value, bbox=[x, t, round(tail.right), z], label="Drawing number with sheet suffix"
        )


_VERTICAL = re.compile(
    r"(?<![\w.,+±/–-])(?:[1-9]\d{2,4}|HEADROOM|MIN(?:IMUM)?\.?|MAX(?:IMUM)?\.?|TYP(?:ICAL)?\.?|APPROX\.?|NOMINAL|VARIES|PROPOSED|EXISTING)(?![\w.,%±/–-])",
    re.I,
)


def minima(text, raw, bounds, rotation, transform, aspect):
    """A number and a separate minimum headroom caption, both read bottom to top."""
    from .bridge_sections import _linear, _oriented_run

    if "headroom" not in raw.lower():
        return
    upright = []
    for i, m in enumerate(_VERTICAL.finditer(raw)):
        if i >= 600:
            return
        found = _oriented_run(text, raw, *m.span(), bounds, rotation, transform)
        if not found:
            continue
        chars, angle = found
        if abs(math.remainder(angle + math.pi / 2, math.tau)) > 0.035 or not _linear(
            chars, angle, aspect
        ):
            continue
        upright.append(join(chars, ""))
    if len(upright) > 200:
        return
    for fig in upright:
        h = fig.right - fig.left
        if not fig.text.isdecimal() or not 1.7 < h < 10:
            continue
        near = [
            v
            for v in upright
            if v != fig and abs(v.cx - fig.cx) < 3.25 * h and abs(v.cy - fig.cy) * aspect < 3.75 * h
        ]
        items = {v.token: v for v in near}
        if (
            len(items) != len(near)
            or "HEADROOM" not in items
            or not ({"MIN", "MINIMUM"} & items.keys())
            or items.keys() - {"MIN", "MINIMUM", "HEADROOM", "PROPOSED", "EXISTING"}
            or {"PROPOSED", "EXISTING"} <= items.keys()
            or {"MIN", "MINIMUM"} <= items.keys()
        ):
            continue
        limit = items.get("MIN") or items["MINIMUM"]
        title = items["HEADROOM"]
        if any(not 0.73 * h < v.right - v.left < 1.27 * h for v in near):
            continue
        a, b = sorted([fig, limit], key=lambda w: -w.cy)
        if abs(fig.cx - limit.cx) < 0.32 * h:
            if not (
                -0.15 * h < (a.top - b.bottom) * aspect < 0.8 * h
                and 0.72 * h < title.cx - fig.cx < 2.97 * h
                and abs((a.cy + b.cy) / 2 - title.cy) * aspect < 0.82 * h
            ):
                continue
            if title.cx - fig.cx > 1.95 * h and len(near) == 2:
                continue
        elif abs(title.cx - limit.cx) < 0.28 * h:
            if not (
                -0.15 * h < (limit.top - title.bottom) * aspect < 0.85 * h
                and 0.75 * h < title.cx - fig.cx < 1.98 * h
                and abs((limit.bottom + title.top) / 2 - fig.cy) * aspect < 0.78 * h
            ):
                continue
        else:
            continue
        yield "minimum", fig, join(sorted(near, key=lambda w: (w.cx, -w.cy)))


def spans(rows, words, note, candidate):
    """An approximate span keeps its square or skew qualifier as printed."""
    from .bridge_labels import _compact

    for row in rows:
        if len(row) != 4 or not _compact(row):
            continue
        fig = row[0]
        label = join(row[1:])
        if not re.fullmatch(r"[1-9]\d{3,5}", fig.text) or not re.fullmatch(
            r"APPROX\.? (SQUARE|SKEW) SPAN", label.text.upper()
        ):
            continue
        if any(
            v not in row
            and max(v.left - row[-1].right, fig.left - v.right) < fig.height * 0.95
            and abs(v.cy - fig.cy) < 0.55 * fig.height
            for v in words
        ):
            continue
        item = candidate(
            "span",
            label.text.capitalize(),
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
            ref=label,
        )
        if item:
            item["context"] = (
                "Approximate span only. Verify the axis, section and supports on the original."
            )
            yield item


def assumed_clearance(rows, candidate):
    # A level or freeboard above the same paragraph never supplies the clearance.
    for row in rows:
        if not 7 <= len(row) <= 8:
            continue
        if len(row) == 8 and not re.fullmatch(r"\d{1,2}[.()]", row[0].text):
            continue
        start = row[-7:]
        if join(start).text.upper() != "ASSUMED MINIMUM CLEARANCE FROM FGL TO DECK":
            continue
        tails = [
            seq
            for seq in rows
            if len(seq) == 3
            and join(seq[:2]).text.upper() == "SOFFIT ="
            and abs(seq[0].left - start[0].left) < 0.4 * start[0].height
            and 0.9 < (seq[0].cy - start[0].cy) / start[0].height < 1.75
        ]
        if len(tails) != 1:
            continue
        end = tails[0]
        if any(
            abs(w.cy - x[0].cy) > 0.22 * x[0].height
            or abs(w.height - start[0].height) > 0.35 * start[0].height
            for x in [start, end]
            for w in x
        ):
            continue
        fig = end[-1]
        if (
            not re.fullmatch(r"[1-9]\d?(?:\.\d{1,3})?m", fig.text)
            or not 0 < fig.left - end[1].right < fig.height
        ):
            continue
        item = candidate(
            "clearance",
            "Assumed minimum clearance from FGL to deck soffit",
            fig,
            fig.text[:-1],
            "m",
            "value",
            "layout",
            ref=join(start + end[:2]),
        )
        if item:
            item["context"] = (
                "Assumption printed on the drawing. Confirm the level reference and design option."
            )
            yield item
