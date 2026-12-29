"""Dimensions established by several aligned and independently labelled rows."""

from __future__ import annotations

import re
from decimal import Decimal

from . import dimensions as dim
from . import section_callouts as labels
from . import section_widths as widths
from .title_block import bbox, join


def _plan_rule(page, fig):
    """Check for two ruled extensions and opposing arrowheads beside a sloping label."""
    from .recognition import region

    if not (84 < fig.cx < 916 and 25 < fig.cy < 975 and 3 < fig.height < 9):
        return
    left, top = fig.cx - 82, fig.cy - 24
    im = region(page, (left, top, fig.cx + 82, fig.cy + 24), 5150)
    w, h = im.size
    cx, cy = w // 2, h // 2
    if not 565 <= w <= 846 or not 135 <= h <= 250:
        return
    pixels = im.load()
    gap = round((fig.right - fig.left) * w / 328) + 4
    if not 12 < gap < 50:
        return

    def ends(sign):
        # Locate thin extension lines near a broad tip. Then check the shaft
        # back to the printed value, without assuming that the line is level.
        peaks = []

        def band(i):
            # Exclude unrelated lines crossing above/below the wedge.
            size = min(cy - 9, round(0.15 * i) + 6)
            return [y for y in range(cy - size, cy + size + 1) if pixels[cx + sign * i, y] < 105]

        for x in range(gap + 60, cx - 6):
            dark = band(x)
            if len(dark) >= 9:
                peaks.append(x)
        if len(peaks) > 52:
            return []
        found = []
        for x in peaks:
            centres = []
            for i in range(x - 17, x - 6):
                ink = band(i)
                if 4 <= len(ink) <= 9 and ink[-1] - ink[0] < 9:
                    centres.append((i, (ink[0] + ink[-1]) / 2))
            if len(centres) < 5:
                continue
            slopes = sorted((y - cy) / i for i, y in centres)
            slope = slopes[len(slopes) // 2]
            if not 0.016 < abs(slope) < 0.15 or abs(slope * x) > cy - 17:
                continue

            def n(i, span):
                middle = round(cy + slope * i)
                return sum(
                    pixels[cx + sign * i, y] < 170 for y in range(middle - span, middle + span + 1)
                )

            if n(x, 10) < 8:
                continue
            line = [n(i, 5) for i in range(gap, x - 18)]
            if line.count(0) > 0.06 * len(line) or sum(v > 3 for v in line) > 0.23 * len(line):
                continue
            found.append((x, cy + slope * x))
        if found and found[-1][0] - found[0][0] < 5:
            return found[len(found) // 2]

    a, b = ends(-1), ends(1)
    if a and b and abs(a[0] - b[0]) < 6 and abs(a[1] + b[1] - 2 * cy) < 9:
        return [
            round(left + (cx - a[0]) * 164 / w),
            round(top + a[1] * 48 / h),
            round(left + (cx + b[0]) * 164 / w),
            round(top + b[1] * 48 / h),
        ]


def paired_plan(source, words, existing):
    """Require the two printed plan lengths, labelled breadths and a separate caption."""
    rows = list(dim._segments(words))
    summary = [
        row
        for row in rows
        if re.fullmatch(r"[1-9]\d{3,4} [x×] [1-9]\d{3,4}mm Footbridge", join(row).text, re.I)
    ]
    widths = [w for w in existing if w["label"] == "Minimum internal bridge width"]
    if len(summary) != 1 or len(widths) != 2:
        return
    caption = summary[0]
    if not all(w["value_mm"] == caption[2].text[:-2] for w in widths):
        return
    lengths = sorted(
        (
            row[0]
            for row in rows
            if len(row) == 1
            and re.fullmatch(r"[1-9]\d?\.\d{1,3}m", row[0].text)
            and Decimal(row[0].text[:-1]) * 1000 == int(caption[0].text)
            and row[0].cy > caption[0].cy
            and labels._clear(row, words)
        ),
        key=lambda v: v.cy,
    )
    if len(lengths) != 2:
        return
    upper, lower = lengths
    if not (
        abs(upper.cx - lower.cx) < 3 * upper.height
        and 8 * upper.height < lower.cy - upper.cy < 43 * upper.height
        and upper.text == lower.text
    ):
        return
    lines = [_plan_rule(source, v) for v in lengths]
    if not all(lines):
        return
    a, b = lines
    if abs((a[0] - a[2]) - (b[0] - b[2])) > 2 or abs(a[1] - a[3] - b[1] + b[3]) > 2:
        return
    for fig, line in zip(lengths, lines):
        item = dim._candidate(
            "length",
            "Footbridge length in plan",
            fig,
            fig.text[:-1],
            "m",
            "value",
            "layout",
            ref=join(caption),
        )
        if item:
            item["line_bbox"] = [line[0], min(line[1::2]), line[2], max(line[1::2])]
            yield item


def paired_title(words):
    """Require both independent metric title sizes and both named callouts.

    This addresses a general arrangement where PDF font transforms prevent
    reliable orientation grouping. It never supplies units for other values.
    """
    if not 10 <= len(words) <= 1500 or {"STRUCTURE", "WIDTH", "LENGTH", "BRIDGE"} - {
        v.token for v in words
    }:
        return []
    rows = list(dim._segments(words))
    size = r"[1-9]\d?(?:\.\d{1,3})?m"
    labels_at_title = [v for v in words if v.token == "STRUCTURE" and v.left > 650 and v.cy > 760]
    captions = [
        row
        for row in rows
        if row[0].left > 650
        and row[0].cy > 760
        and re.fullmatch(rf"{size} [x×] {size} (?:[A-Z]+ )?BRIDGE", join(row).text, re.I)
    ]
    if len(labels_at_title) != 1 or len(captions) != 1:
        return []
    title = captions[0]
    label = labels_at_title[0]
    if not (
        0 < title[0].left - label.right < title[0].height
        and abs(title[0].cy - label.cy) < 0.4 * title[0].height
    ):
        return []
    length = [
        row
        for row in rows
        if len(row) == 4 and [w.token for w in row[1:]] == ["OVERALL", "BRIDGE", "LENGTH"]
    ]
    width = [row for row in rows if [v.token for v in row] == ["CLEAR", "WIDTH"]]
    if len(length) != 1 or len(width) != 1:
        return []
    caption = join(width[0])
    figures = [
        v[0]
        for v in rows
        if len(v) == 1
        and abs(v[0].cx - caption.cx) < 0.4 * caption.height
        and 0.76 * caption.height < caption.cy - v[0].cy < 1.8 * caption.height
    ]
    if len(figures) != 1:
        return []
    result = []
    for kind, fig, group, explicit in [
        ("length", length[0][0], length[0], title[0]),
        ("width", figures[0], [figures[0], *width[0]], title[2]),
    ]:
        if not (
            re.fullmatch(r"[1-9]\d{3,4}", fig.text)
            and fig.cy < 850
            and Decimal(explicit.text[:-1]) * 1000 == int(fig.text)
            and labels._clear(group, words)
        ):
            return []
        name = "Overall bridge length" if kind == "length" else "Clear width"
        if item := dim._candidate(
            kind, name, fig, fig.text, "mm", "title_pair", "layout", ref=join(group)
        ):
            item["unit_note"] = {
                "bbox": bbox(join(title)),
                "raw": join(title[:3]).text,
                "unit": "m",
                "method": "layout",
                "confidence": None,
            }
            item["context"] = (
                "Unit inferred from both metre values in the title. Check the length and width on the drawing."
            )
            result.append(item)
    return result if len(result) == 2 else []


def _value(kind, fig, note, label, ref):
    if result := dim._candidate(
        kind, label, fig, fig.text, note["unit"], "sheet_note", "layout", note=note, ref=ref
    ):
        result["context"] = (
            f"{label}. Confirm the view, dimension lines and stated limits on the drawing."
        )
        yield result


def _bearing_pair(rows, words, note):
    for group in rows:
        if len(group) != 2 or group[1].text.upper() != "CLEARANCE":
            continue
        fig = group[0]
        if not re.fullmatch(r"\d{1,2}\.\d{3}", fig.text) or not labels._clear(group, words):
            continue
        box = join(group)
        h = fig.height
        heads = [
            row
            for row in rows
            if len(row) in (3, 4)
            and 2.4 < (box.cy - row[0].cy) / h < 3.8
            and abs(join(row).cx - box.cx) < 0.65 * h
            and "".join(w.text.upper() for w in row) == "BEARING℄℄BEARING"
        ]
        if len(heads) != 1:
            continue
        pair = heads[0]
        # A second, orthogonal measurement is necessary to tell the width
        # from the vertical clearance under an arch.
        if pair[0].right < box.cx < pair[-1].right and 3 * h < pair[-1].cx - pair[0].cx < 9 * h:
            yield fig, join([*pair, *group])


def _bridge_width(rows, words, vertical, note, restore):
    from .title_block import Word

    sideways = [
        Word(w.text, *restore((w.left, w.top, w.right, w.bottom), angle))
        for angle, group in (vertical or {}).items()
        for w in group
        if re.fullmatch(r"[1-9]\d?\.\d{3}", w.text)
    ]
    for fig, title in _bearing_pair(rows, words, note):
        if any(
            abs(z.cx - fig.cx) < 1.4 * fig.height
            and 2.8 * fig.height < z.cy - fig.cy < 7 * fig.height
            for z in sideways
        ):
            yield from widths._value(fig, title, note, "Horizontal clearance at bearing lines")
    centred = [row for row in rows if len(row) == 2 and join(row).text.upper() == "℄ BRIDGE"]
    for row in rows:
        if len(row) != 5 or not re.fullmatch(
            r"\d{1,2}\.\d{3} CLEAR WIDTH BETWEEN PARAPETS", join(row).text.upper()
        ):
            continue
        anchor = join(row)
        h = anchor.height
        lines = [
            g
            for g in centred
            if abs(g[0].cx - anchor.cx) < 0.55 * h and 8 * h < anchor.cy - g[0].cy < 24 * h
        ]
        if len(lines) != 1:
            continue
        centre = lines[0][0]
        options = [
            w
            for w in words
            if re.fullmatch(r"\d{1,2}\.\d{3}", w.text)
            and 1.8 * h < centre.cy - w.cy < 3.5 * h
            and abs(centre.cx - w.cx) < 0.25 * h
            and Decimal(row[0].text) < Decimal(w.text) < Decimal(row[0].text) * Decimal("1.65")
        ]
        if len(options) == 1 and labels._clear(options, words):
            yield from widths._value(
                options[0], join([*lines[0], *row]), note, "Outer bridge section width"
            )


def _paired_limits(rows, words, note):
    """A drawing can show minimum surfacing and nominal deck in adjacent leaders."""
    items = []
    for row in rows:
        if len(row) != 2 or row[1].text.upper() not in {"MIN.", "NOMINAL"}:
            continue
        fig = row[0]
        if not re.fullmatch(r"[1-9]\d{1,2}", fig.text):
            continue
        h = fig.height
        title = join(row)
        parts = sorted(
            (
                v
                for v in words
                if abs(v.cx - title.cx) < 2.15 * h
                and 0.56 * h < v.cy - fig.cy < 2.24 * h
                and 0.8 * h < v.height < 1.2 * h
            ),
            key=lambda v: (round((v.cy - fig.cy) / h), v.cx),
        )
        if len(parts) != 2 or not labels._clear([*row, *parts], words):
            continue
        text = join([row[1], *parts]).text.upper()
        if text == "MIN. SURFACING THK'S":
            items.append((fig, "Minimum surfacing thickness", join([*row, *parts])))
        if text == "NOMINAL DECK THK'S":
            items.append((fig, "Nominal deck thickness", join([*row, *parts])))
    for fig, name, ref in items:
        if (
            sum(
                1
                for z, title, _ in items
                if name != title
                and abs(fig.cy - z.cy) < 1.7 * fig.height
                and 4 * fig.height < abs(fig.cx - z.cx) < 22 * fig.height
            )
            == 1
        ):
            yield from _value("thickness", fig, note, name, ref)


def _chain(words, note):
    """Check the printed total of a deck with a parapet plinth at each end."""
    totals = [v for v in words if re.fullmatch(r"[1-9]\d{4}", v.text)]
    if len(totals) > 55:
        return
    for overall in totals:
        h = overall.height
        if not labels._clear([overall], words):
            continue
        below = [
            v
            for v in words
            if 1.4 * h < v.cy - overall.cy < 6.8 * h
            and abs(v.cx - overall.cx) < 23 * h
            and 0.78 * h < v.height < 1.24 * h
        ]
        plinths = sorted([v for v in below if v.token == "PLINTH"], key=lambda w: w.cx)
        if len(plinths) != 2 or not plinths[0].cx < overall.cx < plinths[1].cx:
            continue
        if any(
            not any(
                p.token == "PARAPET" and 0 < v.left - p.right < h and abs(p.cy - v.cy) < 0.28 * h
                for p in below
            )
            for v in plinths
        ):
            continue
        tokens = {v.token for v in below}
        if not {"VERGE", "LANE", "CARRIAGEWAY", "STRIP", "SHOULDER"} <= tokens:
            continue
        line = sorted(
            (
                v
                for v in below
                if re.fullmatch(r"[1-9]\d{2,3}", v.text)
                and 0.45 * h < v.cy - plinths[0].cy < 1.65 * h
            ),
            key=lambda v: v.cx,
        )
        if not 6 <= len(line) <= 14 or line[0].text != line[-1].text:
            continue
        others = [v for v in words if v not in line]
        if abs((line[0].cx + line[-1].cx) * 0.5 - overall.cx) > h or any(
            abs(v.cy - line[0].cy) > 0.26 * h or not labels._clear([v], others) for v in line
        ):
            continue
        total = sum(int(v.text) for v in line)
        delta = abs(total - int(overall.text))
        if delta:
            # A near miss is a query, never an adjusted or inferred value.
            # Require one distinct group with the same two edge features.
            if (
                delta > 0.025 * int(overall.text)
                or len([v for v in below if v.token == "CARRIAGEWAY"]) < 2
                or len([v for v in below if v.token == "VERGE"]) != 2
                or any(abs(p.cx - v.cx) > 4 * h for p, v in zip(plinths, (line[0], line[-1])))
            ):
                continue
            for value in widths._value(
                overall, join(line), note, "Printed deck width (sum differs)"
            ):
                value["context"] = (
                    f"The {len(line)} visible widths add to {total:,} mm. The printed overall "
                    f"width is {int(overall.text):,} mm, a difference of {delta:,} mm. "
                    "Check the extent, any omitted terms and the dimension lines with the issuer."
                )
                yield value
        else:
            yield from widths._value(
                overall, join(line), note, "Overall deck width (checked printed sum)"
            )
        for v in line:
            yield from widths._value(
                v,
                join([*plinths, overall]),
                note,
                "Deck component (sum differs)" if delta else "Component of checked deck width",
            )


def _truss(rows, words, note):
    for row in rows:
        if not 4 <= len(row) <= 9 or not re.fullmatch(
            r"\(SINGLE SPAN TRUSS BRIDGE(?: - \w+)?\)", join(row).text.upper()
        ):
            continue
        caption = join(row)
        h = caption.height
        totals = [
            v
            for v in words
            if abs(v.cx - caption.cx) < 2.4 * h
            and h < v.cy - caption.cy < 4 * h
            and re.fullmatch(r"[1-9]\d{4,5}", v.text)
        ]
        if len(totals) != 1:
            continue
        fig = totals[0]
        chain = sorted(
            (
                v
                for v in words
                if abs(v.cx - fig.cx) < 47 * h
                and 1.2 * h < v.cy - fig.cy < 2.55 * h
                and re.fullmatch(r"[1-9]\d{2,3}", v.text)
            ),
            key=lambda v: v.cx,
        )
        if (
            4 <= len(chain) <= 40
            and abs((chain[0].cx + chain[-1].cx) * 0.5 - fig.cx) < h
            and len({v.text for v in chain}) == 1
            and sum(int(v.text) for v in chain) == int(fig.text)
            and all(abs(v.cy - chain[0].cy) < 0.2 * h for v in chain)
            and labels._clear([fig], words)
        ):
            yield from _value("span", fig, note, "Single truss span (checked printed sum)", caption)


def _footbridge(rows, words, vertical, note, restore):
    clearances = [
        g for g in rows if len(g) == 2 and re.fullmatch(r"[1-9]\d{3} CLEAR", join(g).text.upper())
    ]
    heights = [
        row
        for row in rows
        if 3 <= len(row) <= 5 and re.fullmatch(r"\d{3,4}MM HIGH PARAPET", join(row).text.upper())
    ]
    for group in clearances:
        name = join(group)
        h = name.height
        close = [
            g
            for g in heights
            if abs(join(g).cx - name.cx) < 5 * h and 2 * h < name.cy - g[0].cy < 7 * h
        ]
        if len(close) != 1 or not labels._clear(group, words):
            continue
        outer = sorted(
            (
                w
                for w in words
                if abs(w.cx - name.cx) < 0.62 * h
                and 9 * h < w.cy - name.cy < 20 * h
                and re.fullmatch(r"[1-9]\d{3}", w.text)
            ),
            key=lambda v: v.cy,
        )
        if len(outer) != 2 or not (
            0.95 * h < outer[1].cy - outer[0].cy < 2.5 * h
            and int(group[0].text)
            < int(outer[0].text)
            < int(outer[1].text)
            < 2 * int(group[0].text)
            and all(labels._clear([v], words) for v in outer)
        ):
            continue
        yield from widths._value(
            group[0], join([*close[0], *group]), note, "Clear width between parapets"
        )
        yield from widths._value(
            outer[-1], join([*group, *outer]), note, "Outer width of footbridge section"
        )
    if not vertical:
        return
    for last in words:
        if last.token not in {"PARAPET", "PARAPETS"}:
            continue
        h = last.height
        near = [
            w for w in words if abs(w.cx - last.cx) < 8 * h and -3.2 * h < w.cy - last.cy < 0.55 * h
        ]
        if not (
            {"CYCLE", "PEDESTRIAN", "PROPOSED", "PARAPETS"} <= {v.token for v in near}
            or {"PARAPET", "AND", "INFILL", "PANELS"} <= {v.token for v in near}
        ):
            continue
        for turn, group in vertical.items():
            options = []
            for v in group:
                if not re.fullmatch(r"[1-9]\d{3}", v.text) or not labels._clear([v], group):
                    continue
                box = restore([v.left, v.top, v.right, v.bottom], turn)
                x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                below = -2 * h < y - last.cy < 9 * h
                if below and -9 * h < x - last.cx < 4 * h:
                    options.append((v, box, x))
            if len(options) != 1:
                continue
            v, box, side = options[0]
            if last.token == "PARAPETS":
                across = [
                    w
                    for w in words
                    if 3 * h < side - w.cx < 12 * h
                    and 5 * h < last.cy - w.cy < 15 * h
                    and re.fullmatch(r"[1-9]\d{3}", w.text)
                ]
                if len(across) != 1 or not labels._clear(across, words):
                    continue
                same = [
                    r
                    for r in rows
                    if len(r) == 2 and r[0].text == across[0].text and r[1].token == "MIN"
                ]
                if len(same) != 1:
                    continue
                yield from widths._value(
                    across[0], join(near), note, "Width between proposed parapets"
                )
            elif not any(v.text + "MM" == g[0].text.upper() for g in heights):
                continue
            for item in _value("height", v, note, "Parapet height in section", join(near)):
                yield {**item, "bbox": [round(t) for t in box], "rotate_ccw": turn}


def read(rows, words, note, tokens, vertical, restore):
    if note["unit"] == "m" and "BRIDGE" in tokens:
        yield from _bridge_width(rows, words, vertical, note, restore)
    elif note["unit"] == "mm":
        if {"PLINTH", "PARAPET", "CARRIAGEWAY", "LANE"} <= tokens:
            yield from _chain(words, note)
            yield from _paired_limits(rows, words, note)
        if {"SINGLE", "TRUSS", "SPAN"} <= tokens:
            yield from _truss(rows, words, note)
        if {"FOOTBRIDGE", "PARAPET", "SECTION"} <= tokens:
            yield from _footbridge(rows, words, vertical, note, restore)
