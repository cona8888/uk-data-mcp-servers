"""Printed dimensions on bridge sections with a combined general units note.

Never infer a measurement from the scale or the distance between arrows.
Keep the note local to these patterns. It does not authorise unlabelled
dimensions elsewhere on the sheet.
"""

from __future__ import annotations

import ctypes
import re
from contextlib import closing

from .. import _bridge_layout as layout
from . import dimension_lines, section_callouts
from . import dimensions as dim
from .section_chains import Rule, _horizontal
from .title_block import Word, bbox, join

_GENERAL = {
    "ALL",
    "DIMENSIONS",
    "CHAINAGES",
    "LEVELS",
    "COORDINATES",
    "UNLESS",
    "DEFINED",
    "OTHERWISE",
}
_RAIL = {"RAIL", "LEVEL", "SECTION", "WINGWALL", "EXISTING", "STRUCTURE", "BRIDGE"}
_STRIP = {"CARRIAGEWAY", "WIDE", "HARD", "STRIP"}
_NUM = re.compile(r"[1-9][0-9]{2,5}")
_UNSAFE = re.compile(
    r"\b(?:APPROX(?:IMATELY)?|MIN(?:IMUM)?|MAX(?:IMUM)?|OFFSET|DATUM|AOD|"
    r"NOM(?:INAL)?|TO|NOT|VOID|SUPERSEDED|VARIES|TBC|TYP(?:ICAL)?|FT|CM|MM|M)\b|"
    r"[±~≈≤≥+%°=<>×]",
    re.I,
)


def _only(items):
    first = next(items, None)
    return first if next(items, None) is None else None


def _clear(layer, *parts):
    return layer.clear(*parts) and not any(layer.translucent(w) for w in parts)


def _missing(font, code):
    """Reject the common hollow replacement glyph, even for a mapped digit."""
    from pypdfium2 import raw

    path = raw.FPDFFont_GetGlyphPath(font, code, 12.0)
    if not path:
        return True
    n = raw.FPDFGlyphPath_CountGlyphSegments(path)
    if n != 10:
        return n < 2
    # Two four-sided closed paths. Decline even if the font's PDF character
    # codes differ from Unicode. Do not substitute a more plausible digit.
    kinds = []
    for i in range(n):
        segment = raw.FPDFGlyphPath_GetGlyphPathSegment(path, i)
        if not segment:
            return True
        kinds.append(raw.FPDFPathSegment_GetType(segment))
    return (
        kinds
        == [raw.FPDF_SEGMENT_MOVETO]
        + [raw.FPDF_SEGMENT_LINETO] * 4
        + [raw.FPDF_SEGMENT_MOVETO]
        + [raw.FPDF_SEGMENT_LINETO] * 4
    )


def _check_digits(page, layer, transform, *, limit=16000, max_suspects=5000):
    from pypdfium2 import raw

    bounds, rotation = page.get_bbox(), page.get_rotation()
    missing = {}
    with closing(page.get_textpage()) as text:
        if not 0 <= text.count_chars() <= limit:
            return False
        for i in range(text.count_chars()):
            code = raw.FPDFText_GetUnicode(text, i)
            if not 48 <= code <= 57:
                continue
            obj = raw.FPDFText_GetTextObject(text, i)
            if not obj or not (font := raw.FPDFTextObj_GetFont(obj)):
                return False
            key = ctypes.cast(font, ctypes.c_void_p).value, code
            if key not in missing:
                if len(missing) >= 256:
                    return False
                missing[key] = _missing(font, code)
            if missing[key]:
                # The font cell can extend into an adjacent, intact line.
                # Use the centre of the missing glyph, with a small buffer.
                cell = Word("?", *transform(text.get_charbox(i, loose=True), bounds, rotation))
                layer.suspects.append(
                    Word("?", cell.cx - 0.2, cell.cy - 0.2, cell.cx + 0.2, cell.cy + 0.2)
                )
                if len(layer.suspects) > max_suspects:
                    return False
    return True


def _units(layer):
    """Require the whole three-line statement, including the exception clause."""
    if layer.hidden:
        return
    all_words = [v for group in layer.words.values() for v in group]
    units = [
        w
        for w in all_words
        if w.token
        in {
            "MILLIMETRES",
            "MILLIMETERS",
            "METRES",
            "METERS",
            "CENTIMETRES",
            "CENTIMETERS",
            "INCHES",
            "FEET",
            "YARDS",
            "MILLIMETRE",
            "MILLIMETER",
            "METRE",
            "METER",
        }
    ]
    if len(units) != 1 or units[0].token not in {"MILLIMETRES", "MILLIMETERS"}:
        return
    if any(dim.unit_notes(group, "layout") for group in layer.words.values()):
        return
    words = layer.words[0]
    rows = list(dim._segments(words))
    for row in rows:
        if not re.fullmatch(
            r"(?:[0-9]{1,2}\.? )?ALL DIMENSIONS,? CHAINAGES,? LEVELS AND", join(row).text, re.I
        ):
            continue
        first = row[-5:]
        start = first[0]
        h = start.height
        if not 2 < h < 13:
            continue
        group = list(first)
        for phrase in (r"COORDINATES ARE IN MILLIMET(?:RE|ER)S UNLESS", r"DEFINED OTHERWISE\.?"):
            part = sorted(
                (
                    w
                    for w in words
                    if start.left - 0.6 * h < w.cx < first[-1].right + 2 * h
                    and 0.86 * h < w.cy - group[-1].cy < 1.75 * h
                ),
                key=lambda w: w.left,
            )
            if not part or not re.fullmatch(phrase, join(part).text, re.I):
                break
            if abs(part[0].left - start.left) > 0.5 * h or any(
                w.left - v.right > 1.1 * h or abs(w.cy - v.cy) > 0.22 * h
                for v, w in zip(part, part[1:])
            ):
                break
            group.extend(part)
        else:
            note = join(group)
            if not _clear(layer, note) or any(
                w not in group and note.left < w.cx < note.right and note.top < w.cy < note.bottom
                for w in words
            ):
                return
            return {
                "unit": "mm",
                "raw": note.text,
                "bbox": bbox(note),
                "method": "layout",
                "confidence": None,
            }


def _line(r, vertical=False):
    box = r.box
    return [box[1], box[0], box[3], box[2]] if vertical else box


def _read(layer, fig, parts, label, note, *, kind="width", rule=None, angle=0, context=None):
    """Return separate boxes for the number, identifying words and arrow pair."""
    match = re.fullmatch(r"([1-9][0-9]{0,5}(?:\.[0-9]{1,3})?)(m|mm)?", fig.text, re.I | re.ASCII)
    if not match or not 1.8 < fig.height < 15:
        return
    unit = match[2]
    if not unit and (not note or not _NUM.fullmatch(fig.text)):
        return
    ink = layout.displayed(fig, angle)
    if not _clear(layer, ink, *parts):
        return
    if any(
        w is not fig
        and max(w.left - fig.right, fig.left - w.right) < 0.65 * fig.height
        and abs(w.cy - fig.cy) < 0.46 * fig.height
        and (
            min(w.right, fig.right) > max(w.left, fig.left)
            or _UNSAFE.search(w.text)
            or re.fullmatch(r"[-−.,/]|[0-9]+(?:[.,][0-9]+)?", w.text)
        )
        for w in layer.words[angle]
        if w not in parts
    ):
        return
    if any(
        ink.left - 0.25 <= q.cx <= ink.right + 0.25 and ink.top - 0.25 <= q.cy <= ink.bottom + 0.25
        for turn, words in layer.words.items()
        if turn != angle
        for v in words
        for q in [layout.displayed(v, turn)]
    ):
        return
    item = dim._candidate(
        kind,
        label,
        ink,
        match[1],
        unit.lower() if unit else "mm",
        "value" if unit else "sheet_note",
        "layout",
        note=None if unit else note,
        ref=join(parts),
    )
    if item:
        if angle:
            item["rotate_ccw"] = angle
        if rule:
            item["line_bbox"] = _line(rule, bool(angle))
        if context:
            item["context"] = context
    return item


def _minimums(layer, note, restore):
    """Reuse the headroom and surfacing checks without exporting the note."""
    vertical = {t: layer.words[t] for t in (90, 270)}
    for v in section_callouts.read(layer.words[0], vertical, note, [], restore):
        if (
            v["label"] not in ("Minimum headroom", "Minimum surfacing thickness")
            or v.get("unit_note") != note
        ):
            continue
        if _clear(layer, Word("", *v["bbox"]), Word("", *v["label_bbox"])):
            yield v


def _attached(r, w):
    a, b, y = r.leader or (r.left, r.right, r.y)
    return (
        abs(w.cx - (a + b) / 2) < min((b - a) * 0.25, 0.73 * w.height)
        and 0.32 * w.height < y - w.cy < 0.92 * w.height
    )


def _single_row(words, r):
    return _only(w for w in words if _NUM.fullmatch(w.text) and _attached(r, w))


def _connected(rules):
    return all(abs(u.right - v.left) < 0.38 for u, v in zip(rules, rules[1:]))


def _raised(layer, rows, rules, note):
    """The two verges and two lanes must close against the printed total."""
    words = layer.words[0]
    for total in rules:
        # The overall text can be offset to avoid a centreline. Require it
        # inside the middle third of the shaft and separate from other text.
        above = _only(
            w
            for w in words
            if _NUM.fullmatch(w.text)
            and abs(w.cx - total.x) < (total.right - total.left) / 6
            and 0.32 * w.height < total.y - w.cy < 0.9 * w.height
        )
        if not above:
            continue
        h = above.height
        group = sorted(
            (
                r
                for r in rules
                if total.left - 0.4 < r.left < r.right < total.right + 0.4
                and 3 * h < r.y - total.y < 10 * h
            ),
            key=lambda r: r.left,
        )
        if (
            len(group) != 4
            or not _connected(group)
            or abs(group[0].left - total.left) > 0.4
            or abs(group[-1].right - total.right) > 0.4
            or not _clear(layer, above)
        ):
            continue
        if not any(
            w.token == "SECTION"
            and abs(w.cx - total.x) < 6 * h
            and 10 * h < w.cy - total.y < 34 * h
            for w in words
        ):
            continue
        selected = []
        for i, r in enumerate(group):
            local = sorted(
                (
                    w
                    for w in words
                    if abs(w.cx - r.x) < 3.5 * h
                    and total.y + 1.6 * h < w.cy < r.y + 2 * h
                    and r.left - 0.35 * h < w.cx < r.right + 0.35 * h
                ),
                key=lambda v: (round((v.cy - r.y) / h), v.left),
            )
            fig = _only(w for w in local if _NUM.fullmatch(w.text))
            if not fig:
                break
            # Datum notes below the chain are outside the dimension caption.
            caption = [w for w in local if w is not fig]
            name = " ".join(w.text.upper() for w in caption)
            if i in (0, 3) and name in ("RAISED VERGE", "RAISED VERGE (TO ACCOMMODATE NMU ROUTE)"):
                label = "Raised verge width" + (" for NMU route" if "NMU" in name else "")
                if abs(fig.cx - r.x) > 0.5 * h or abs(join(caption[:2]).cx - fig.cx) > 0.6 * h:
                    break
            elif i in (1, 2) and name in ("LANE INCLUDING H/S", "LANE"):
                label = "Lane width" + (" including H/S" if len(caption) > 1 else "")
                if (
                    abs((join([fig, caption[0]]).cx if len(caption) > 1 else fig.cx) - r.x)
                    > 0.6 * h
                ):
                    break
            else:
                break
            item = _read(
                layer,
                fig,
                caption,
                label,
                note,
                rule=r,
                context="Printed component of the road opening. Check the view and included strips.",
            )
            if not item:
                break
            selected.append(item)
        if (
            len(selected) == 4
            and sum(int(v["value_mm"]) for v in selected) == int(above.text)
            and selected[1]["label"] == selected[2]["label"]
        ):
            yield from selected
            break
    for row in rows:
        if re.fullmatch(r"[1-9][0-9]{1,3}mm (?:THICK )?CONCRETE FACING", join(row).text, re.I):
            yield _read(layer, row[0], row[1:], "Concrete facing thickness", None, kind="thickness")


def _decks(layer, rows, rules, vertical, note):
    """Keep the overall, the components and the variable slip road distinct."""
    words = layer.words[0]
    for row in rows:
        title = join(row)
        match = re.fullmatch(
            r"(?:[A-Z] )?(EXISTING|PROPOSED) BRIDGE DECK CROSS SECTION", title.text, re.I
        )
        if not match or not _clear(layer, *row):
            continue
        status = match[1].capitalize()
        h = title.height
        near = [
            r for r in rules if 6 * h < title.cy - r.y < 15 * h and abs(r.x - title.cx) < 29 * h
        ]
        if not 5 <= len(near) <= 40:
            continue
        # One continuous chain beneath the numerals, with an arrow pair for
        # each part. The same ordinate may include unrelated sections.
        chains = []
        for r in sorted(near, key=lambda q: q.left):
            chain = next(
                (c for c in chains if abs(c[-1].right - r.left) < 0.4 and abs(c[-1].y - r.y) < 0.4),
                None,
            )
            if chain:
                chain.append(r)
            else:
                chains.append([r])
        chain = _only(c for c in chains if len(c) >= 5 and c[0].left < title.cx < c[-1].right)
        if not chain:
            continue
        left, right, y = chain[0].left, chain[-1].right, chain[0].y
        directions = "".join(
            v.token
            for v in sorted(words, key=lambda w: w.left)
            if left < v.cx < right and y + h < v.cy < title.cy - h
        )
        if not any(
            a in directions and b in directions
            for a, b in (("EASTBOUND", "WESTBOUND"), ("NORTHBOUND", "SOUTHBOUND"))
        ):
            continue
        for r in chain:
            fig = _single_row(words, r)
            if not fig:
                continue
            if any(
                w.token in {"VARIES", "APPROXIMATELY", "MIN", "MAX", "TYPICAL"}
                and abs(w.cx - fig.cx) < 1.6 * fig.height
                and abs(w.cy - fig.cy) < 1.8 * fig.height
                for w in words
            ):
                continue
            yield _read(
                layer,
                fig,
                row,
                status + " deck component width",
                note,
                rule=r,
                context="A printed part width. Exclude variable parts and check extents before adding widths.",
            )
        for r in near:
            if not (r.left <= left and r.right >= right and 0.55 * h < y - r.y < 2 * h):
                continue
            overall = _only(w for w in words if w.token == "OVERALL" and _attached(r, w))
            if overall:
                fig = _only(
                    w
                    for w in words
                    if abs(w.cx - overall.cx) < 0.35 * overall.height
                    and _NUM.fullmatch(w.text)
                    and 0.93 * overall.height < overall.cy - w.cy < 1.62 * overall.height
                )
                if fig:
                    yield _read(
                        layer,
                        fig,
                        [overall],
                        status + " overall deck width",
                        note,
                        rule=r,
                        context="Printed overall width. The component chain may cover a different extent.",
                    )
    for row in rows:
        if not re.fullmatch(r"SQUARE SPAN - [1-9][0-9]{3,5}", join(row).text, re.I):
            continue
        fig = row[-1]
        run = join(row)
        r = _only(
            q
            for q in rules
            if abs(q.x - run.cx) < 1.1 * fig.height
            and q.left < run.left < run.right < q.right
            and (
                0.35 * fig.height < q.y - run.cy < 2.3 * fig.height
                or 0.35 * fig.height < run.cy - q.y < 1.5 * fig.height
            )
        )
        if not r:
            continue
        yield _read(layer, fig, row[:-1], "Square span", note, kind="span", rule=r)
        group = layer.words[270]
        for name in group:
            if name.token != "CLEARANCE":
                continue
            tag = layout.displayed(name, 270)
            if not (r.left < tag.cx < r.right and abs(tag.cy - r.y) < 2 * fig.height):
                continue
            number = _only(
                w
                for w in group
                if 0.8 * name.height < name.cy - w.cy < 1.8 * name.height
                and abs(w.cx - name.cx) < 0.5 * name.height
                and _NUM.fullmatch(w.text)
            )
            if number:
                q = _only(
                    v
                    for v in vertical
                    if abs(v.x - tag.cy) < name.height
                    and abs(v.y - tag.cx) < name.height
                    and v.left < r.y < v.right
                )
                if q:
                    yield _read(
                        layer,
                        number,
                        [tag],
                        "Vertical clearance",
                        note,
                        angle=270,
                        kind="clearance",
                        rule=q,
                        context="Printed clearance in section. Verify actual clearance separately.",
                    )


def _abutment(layer, rows, rules, note):
    """Check two square widths on opposite sides of a carriageway row."""
    words = layer.words[0]
    pair = []
    for state in ("WIDENED", "EXISTING"):
        row = _only(
            row
            for row in rows
            if re.fullmatch(state + r" STRUCTURE [1-9][0-9]{3,5} \(SQUARE\)", join(row).text, re.I)
        )
        if not row:
            return
        label = join(row)
        rule = _only(
            r
            for r in rules
            if r.left < label.left < label.right < r.right
            and abs(label.cx - r.x) < 1.1 * label.height
            and 0.35 * label.height < r.y - label.cy < label.height
        )
        if not rule:
            return
        pair.append((row, rule))
    (_, wide), (_, old) = pair
    if not (wide.left < old.left < old.right < wide.right and 0 < old.y - wide.y < 110):
        return
    cross = sorted(
        (v for v in words if wide.y < v.cy < old.y - 10 and wide.left < v.cx < wide.right),
        key=lambda v: v.left,
    )
    if sorted(w.token for w in cross) != [
        "CARRIAGEWAY",
        "CARRIAGEWAY",
        "CENTRAL",
        "RESERVE",
        "VERGE",
        "VERGE",
    ]:
        return
    if not _clear(layer, *cross) or not any(
        re.search(r"\bELEVATION OF (?:\w+ )?ABUTMENT\b", join(row).text, re.I)
        and join(row).left < wide.x < join(row).right
        and row[0].cy > old.y
        for row in rows
    ):
        return
    for row, rule in pair:
        yield _read(
            layer,
            row[2],
            [row[0], row[1], row[3]],
            row[0].text.capitalize() + " structure square width",
            note,
            rule=rule,
            context="Width across the abutment. Check the existing and widened states separately.",
        )


def _verges(layer, rules, note):
    """Part widths in a road chain bounded by two labelled verge segments."""
    words = layer.words[0]
    ends = [
        r
        for r in rules
        if any(v.token == "VERGE" and _attached(r, v) and _clear(layer, v) for v in words)
    ]
    if not 2 <= len(ends) <= 20:
        return
    for left in ends:
        right = min(
            (r for r in ends if r.left > left.right and abs(r.y - left.y) < 0.55),
            key=lambda r: r.left,
            default=None,
        )
        if not right:
            continue
        group = sorted(
            (
                r
                for r in rules
                if left.right - 0.3 <= r.left < r.right <= right.left + 0.3
                and abs(r.y - left.y) < 0.55
            ),
            key=lambda r: r.left,
        )
        values = [(r, w) for r in group if (w := _single_row(words, r))]
        if len(values) < 3:
            continue
        above = [
            w
            for w in words
            if left.left < w.cx < right.right
            and 1.2 * w.height < left.y - w.cy < 6 * w.height
            and w.token in {"EASTBOUND", "WESTBOUND", "SOUTHBOUND", "NORTHBOUND"}
        ]
        if not above or not _clear(layer, *above):
            continue
        for r, fig in values:
            yield _read(
                layer,
                fig,
                above,
                "Road section component width",
                note,
                rule=r,
                context="Printed segment between the two labelled verges. Check the route and section.",
            )


def _underpass(layer, rows, rules, vertical, note):
    """A pair of half widths over the centreline of a named box section."""
    words = layer.words[0]
    for row in rows:
        title = join(row)
        if not re.fullmatch(r"(EXISTING|PROPOSED) UNDERPASS", title.text, re.I) or not _clear(
            layer, *row
        ):
            continue
        h = title.height
        name = _only(
            w
            for w in words
            if w.token == "UNDERPASS"
            and abs(w.cx - title.cx) < 1.6 * h
            and 17 * h < title.cy - w.cy < 38 * h
            and w.height < 0.9 * h
        )
        if (
            not name
            or not _clear(layer, name)
            or not any(
                v.token == "SECTION"
                and abs(v.cx - title.cx) < 4 * h
                and h < title.cy - v.cy < 8 * h
                for v in words
            )
        ):
            continue
        pair = sorted(
            (
                r
                for r in rules
                if min(abs(r.left - name.cx), abs(r.right - name.cx)) < 0.3 * h
                and 1.8 * h < r.y - name.cy < 5 * h
            ),
            key=lambda r: r.left,
        )
        if len(pair) != 2 or not _connected(pair) or abs(pair[0].y - pair[1].y) > 0.4:
            continue
        a, b = pair
        if abs(a.right - a.left - b.right + b.left) > 0.5:
            continue
        v1, v2 = (_single_row(words, r) for r in pair)
        if not v1 or not v2 or v1.text != v2.text:
            continue
        state = row[0].text.capitalize() + " underpass "
        for r, w in zip(pair, (v1, v2)):
            yield _read(
                layer,
                w,
                [name],
                state + "half width",
                note,
                rule=r,
                context="One printed width to the centreline. It is not the whole opening.",
            )
        # Outer and inner vertical arrow pairs. A height on the outer pair
        # cannot be used as headroom or added to the inner dimension.
        side = sorted(
            (
                r
                for r in vertical
                if b.right < r.y < b.right + 6 * h
                and b.y + h < r.left < r.right < title.cy - 6 * h
                and r.right - r.left > 8 * h
            ),
            key=lambda r: r.y,
        )
        if len(side) != 2:
            continue
        inner, outer = side
        if not outer.left < inner.left < inner.right < outer.right:
            continue

        def vertical_figure(r):
            return _only(
                w
                for w in layer.words[270]
                if _NUM.fullmatch(w.text)
                and _attached(r, Word(w.text, 1000 - w.right, w.top, 1000 - w.left, w.bottom))
            )

        fig = vertical_figure(outer)
        if fig:
            yield _read(
                layer,
                fig,
                row,
                state + "outside height",
                note,
                rule=outer,
                angle=270,
                kind="height",
                context="Outer dimension in section. Do not use as free headroom.",
            )
        roof = _only(
            r
            for r in vertical
            if abs(r.left - outer.left) < 0.4
            and abs(r.right - inner.left) < 0.4
            and abs(r.y - inner.y) < 0.4
        )
        if roof and (w := vertical_figure(roof)):
            yield _read(
                layer,
                w,
                row,
                state + "roof thickness",
                note,
                angle=270,
                kind="thickness",
                rule=roof,
            )
        for r in rules:
            if abs(r.left - a.left) > 0.4 or not (
                inner.left < r.y < inner.right and r.right - r.left < (a.right - a.left) * 0.36
            ):
                continue
            if w := _single_row(words, r):
                yield _read(layer, w, row, state + "wall thickness", note, kind="thickness", rule=r)


def _strip(layer, rows):
    """Only a single explicit width with its own unit, side and hard-strip caption."""
    for row in rows:
        match = re.fullmatch(
            r"ON THE (LEFT|RIGHT) AND ([1-9][0-9]?(?:\.[0-9]{1,3})?m) WIDE", join(row).text, re.I
        )
        if not match:
            continue
        side = "RIGHT" if match[1].upper() == "LEFT" else "LEFT"
        box = join(row)
        below = _only(
            r
            for r in rows
            if join(r).text.upper() == "HARD STRIP ON THE " + side
            and abs(join(r).cx - box.cx) < 0.6 * box.height
            and 0.85 * box.height < r[0].cy - box.cy < 1.65 * box.height
        )
        if not below or not _clear(layer, box, join(below)):
            continue
        if not any(
            v.token == "CARRIAGEWAY"
            and abs(v.cx - box.cx) < box.height
            and 1.7 * box.height < box.cy - v.cy < 4 * box.height
            and _clear(layer, v)
            for v in layer.words[0]
        ):
            continue
        yield _read(
            layer,
            row[-2],
            [row[-1], *below],
            side.capitalize() + " hard strip width",
            None,
            context="Explicit width on one side of the carriageway. Check the chainage and direction.",
        )


def _rail(layer, rows, existing):
    """Qualify two existing arrow-supported readings. Never invent a central length."""
    figures = sorted(
        (
            v
            for v in existing
            if v["kind"] == "unassigned"
            and v["method"] == "layout"
            and v["unit_basis"] == "sheet_note"
            and v["printed_unit"] == "mm"
            and v.get("line_bbox")
            and v["line_bbox"][2] - v["line_bbox"][0] > 40
            and abs(v["line_bbox"][1] - v["line_bbox"][3]) <= 2
        ),
        key=lambda v: v["bbox"][0],
    )
    if len(figures) != 2:
        return
    a, b = (q["line_bbox"] for q in figures)
    if abs(a[1] - b[1]) > 1 or a[2] >= b[0]:
        return
    title = _only(
        join(row)
        for row in rows
        if join(row).text.upper() == "EXISTING STRUCTURE"
        and a[2] < row[0].left < row[-1].right < b[0]
        and abs(row[0].bottom - a[1]) < 3
    )
    if not title or not _clear(layer, title):
        return
    if not all(
        any(
            re.fullmatch(name, join(row).text, re.I)
            and a[2] < join(row).cx < b[0]
            and 0 < sign * (row[0].cy - a[1]) < 100
            and _clear(layer, *row)
            for row in rows
        )
        for name, sign in ((r"SECTION \w+-\w+", 1), ("RAIL LEVEL", -1))
    ):
        return
    if not any(
        w.token == "WINGWALL" and 0 < a[0] - w.cx < 42 and abs(w.bottom - a[1]) < 3
        for w in layer.words[0]
    ):
        return
    for v in figures:
        x, _, r, bottom = v["bbox"]
        lft, y, right, _ = v["line_bbox"]
        if not (
            lft < x < r < right
            and abs(x + r - lft - right) < 7
            and abs(bottom - y) < 3
            and _clear(layer, Word("", *v["bbox"]), Word("", *v["unit_note"]["bbox"]))
            and any(w.text == v["raw"] and bbox(w) == v["bbox"] for w in layer.words[0])
        ):
            return
    for side, v in zip(("Left", "Right"), figures):
        yield {
            **v,
            "kind": "length",
            "label": side + " rail section length",
            "label_bbox": bbox(title),
            "context": "Along the section beside the existing structure. Check the line endpoints. The central length is unknown.",
        }


def _candidates(layer, tokens, arrows, extra, existing, restore):
    words = layer.words[0]
    rows = list(dim._segments(words))
    if len(rows) > 900:
        return
    if _STRIP <= tokens:
        yield from _strip(layer, rows)
    if _RAIL <= tokens:
        yield from _rail(layer, rows, existing)
    if _GENERAL <= tokens and (note := _units(layer)):
        rules = _horizontal(arrows, extra)
        vertical = [
            Rule(a, b, x) for turn, (a, b, x, gaps) in arrows if turn and not gaps and 1 < x < 999
        ]
        yield from _minimums(layer, note, restore)
        if {"LANE", "RAISED", "VERGE", "PROPOSED", "LEVEL", "PILE", "CAP", "SECTION"} <= tokens:
            yield from _raised(layer, rows, rules, note)
        if {"BRIDGE", "DECK", "CROSS", "SECTION"} <= tokens:
            yield from _decks(layer, rows, rules, vertical, note)
        if {"STRUCTURE", "ABUTMENT", "SQUARE", "WIDENED", "CARRIAGEWAY"} <= tokens:
            yield from _abutment(layer, rows, rules, note)
        if {"UNDERPASS", "SECTION", "VERGE"} <= tokens:
            yield from _verges(layer, rules, note)
            yield from _underpass(layer, rows, rules, vertical, note)


def _additional(layer, existing, note, issues):
    """Use the shared printed-section rules on exactly this one page.

    Keep a current labelled reading. Upgrade only an exact, unassigned
    occurrence. Do not interpolate or vote across separate drawings.
    """
    from .. import printed_dimensions

    for item in printed_dimensions.inspect(layer)["figures"]:
        if note and item.get("unit_note") and note["unit"] != item["printed_unit"]:
            continue
        x, y, r, b = item["bbox"]
        near = [
            q
            for q in existing
            if min(q["bbox"][2], r) > max(q["bbox"][0], x)
            and min(q["bbox"][3], b) > max(q["bbox"][1], y)
        ]
        if near:
            # The original line reader can return both an overall line
            # and one of its segments before deduplication. Require the
            # very same printed figure on both and never pick a line by
            # length or order.
            if any(q["bbox"] != item["bbox"] for q in near):
                continue
            if len({(q["value_mm"], q["kind"]) for q in near}) > 1:
                continue
            previous = near[0]
            if previous["value_mm"] != item["value_mm"]:
                # Feed conflicts on the same figure to the normal suppression rule.
                if previous["kind"] not in (item["kind"], "unassigned"):
                    issues.append("check_dimension_conflict")
                    continue
            elif previous["kind"] != "unassigned":
                continue
            elif previous.get("line_bbox") and all(
                q.get("line_bbox") == previous["line_bbox"] for q in near
            ):
                item["line_bbox"] = previous["line_bbox"]
        rotation = item.pop("text_rotation")
        if rotation:
            item["rotate_ccw"] = rotation
        context = ["Check the printed section, drawing issue and measurement limits."]
        if item.get("translucent_text"):
            context.append("Translucent text. Check which layer and design state apply.")
        if item.get("mixed_text"):
            context.append("Hidden text elsewhere on this page. Verify the visible wording.")
        if item["kind"] == "clearance":
            context.append("Verify actual clearance separately.")
        item["context"] = " ".join(context)
        yield item


def read(page, words, existing, note, transform, restore, issues):
    """Run only on selected native sheets, within the page worker's limits."""
    if not 24 <= len(words) <= 2400:
        return []
    from . import section_details

    keys = {w.token for w in words}
    detail = section_details.pattern(keys, note)
    tunnel = detail == "bores"
    if len(words) > 1200 and not tunnel:
        return []
    metric = _GENERAL <= keys and bool({"SECTION", "ABUTMENT"} & keys) and not note
    # A rotated headroom note or carriageway name can be absent from
    # the horizontal words. Check those views in the complete layer.
    section = "SECTION" in keys and (
        bool(keys & {"FREEBOARD", "CLEARANCE", "HEADROOM", "CARRIAGEWAY", "PIER"})
        or {"BRIDGE", "CROSS", "ELEVATION"} <= keys
        or {"SPAN", "LANE", "VERGE", "ELEVATION"} <= keys
    )
    if not (detail or metric or section or _STRIP <= keys or (_RAIL <= keys and existing)):
        return []
    layer = layout.read(page, tunnel_section=tunnel)
    if (
        not layer
        or layer.orientation
        or not _check_digits(
            page,
            layer,
            transform,
            limit=42000 if tunnel else 20000 if detail == "lanes" else 16000,
            max_suspects=14000 if tunnel else 5000,
        )
    ):
        return []
    if tunnel:
        return section_details.read(layer, page, transform, note, existing)
    extra = []
    arrows = (
        list(dimension_lines._rules(page, transform, sections=extra, short_vertical=True))
        if metric
        else []
    )
    tokens = keys & {w.token for w in layer.words[0]}
    if not metric:
        tokens = tokens - {"CHAINAGES"}
    readings = [v for v in _candidates(layer, tokens, arrows, extra, existing, restore) if v]
    if detail:
        readings.extend(section_details.read(layer, page, transform, note, [*existing, *readings]))
    if (
        section
        and not metric
        and "SECTION" in tokens
        and len(existing) + len(readings) < dim.MAX_PER_PAGE
    ):
        readings.extend(_additional(layer, [*existing, *readings], note, issues))
    return readings
