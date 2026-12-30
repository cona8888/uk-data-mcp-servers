"""Review printed bridge openings on sheets with a mixture of ink and search text.

Invisible text may select a region. A reported figure always comes from
visible lettering or two matching readings of a rendered detail.
"""

from __future__ import annotations

import re
from dataclasses import replace

from PIL import Image

from .. import _bridge_layout as layout
from .. import printed_dimensions as printed
from . import dimension_lines
from . import dimensions as dim
from . import road_sections as road
from . import section_details as detail
from .ruled_scans import Panel
from .section_chains import _horizontal
from .title_block import join


def _paired(page, engine, rect, pattern, *, vertical=False):
    from .recognition import _turned_box, region, tess_words

    if (
        min(rect) < 0
        or max(rect) > 1000
        or not 1 <= rect[2] - rect[0] <= 140
        or not 1 <= rect[3] - rect[1] <= 96
    ):
        return
    reads = []
    for edge in (6200, 8200):
        image = region(page, rect, edge)
        bounds = rect
        if vertical:
            image = image.transpose(Image.Transpose.ROTATE_270)
            bounds = _turned_box(rect, 90)
        panel = Panel(image, bounds, lambda *a: tess_words(engine(), *a))
        row = panel.line((0, 0, *image.size), 0)
        if not row or any(w.confidence is None or w.confidence < 82 for w in row):
            return
        if not re.fullmatch(pattern, join(row).text, re.I | re.ASCII):
            return
        reads.append(row)
    if len(reads[0]) != len(reads[1]) or any(
        a.text != b.text or abs(a.cy - b.cy) > 1.1 or abs(a.cx - b.cx) > 1.1
        for a, b in zip(*reads, strict=True)
    ):
        return
    return min(reads, key=lambda row: join(row).confidence)


def _minimums(page, layer, engine):
    # Find the location of a caption only. Never return the search
    # layer's digits. Reject compound terms, suffixes and crowded bands.
    hidden = layer.hidden
    if not 12 <= len(hidden) <= 4500 or any(len(w.text) != 1 for w in hidden):
        return
    body = "".join(w.text for w in hidden)
    hints = list(re.finditer("MINIMUMHEADROOM=", body, re.I))
    if not 1 <= len(hints) <= 5:
        return
    for hint in hints:
        anchor = hidden[hint.start()]
        h = anchor.height
        if not 3.5 < h < 10:
            continue
        row = [
            w
            for w in hidden
            if abs(w.cy - anchor.cy) < 0.4 * h and -1 < (w.cx - anchor.left) / h < 13
        ]
        if len(row) < 18 or len(row) > 28:
            continue
        box = join(row)
        if not 8 * h < box.right - box.left < 13 * h:
            continue
        if any(
            abs(w.cy - anchor.cy) < 0.76 * h
            and max(w.left - box.right, box.left - w.right) < 1.5 * h
            for w in [*layer.words[0], *(q for q in hidden if q not in row)]
        ):
            continue
        rect = (
            round(box.left - 0.13 * h),
            round(anchor.cy - h),
            round(box.right + 0.35 * h),
            round(anchor.cy + h),
        )
        evidence = _paired(page, engine, rect, r"MINIMUM HEADROOM = ?[1-9]\d?\.\d{1,3}m")
        if not evidence or len(evidence) not in (3, 4):
            continue
        val = evidence[-1]
        # Separate the equality sign and check the complete number and unit
        # in isolation. Both crops must still agree at both scales.
        x = val.left + (0.6 if val.text.startswith("=") else -0.16) * val.height
        rect = (
            x,
            val.top - 0.55 * val.height,
            val.right + 0.65 * val.height,
            val.bottom + 0.55 * val.height,
        )
        digits = _paired(page, engine, rect, r"[1-9]\d?\.\d{1,3}m")
        if not digits or len(digits) != 1 or digits[0].text != val.text.lstrip("="):
            continue
        fig = replace(digits[0], confidence=min(val.confidence, digits[0].confidence))
        item = dim._candidate(
            "clearance",
            "Minimum headroom",
            fig,
            fig.text[:-1],
            "m",
            "value",
            "ocr",
            ref=join(evidence[:2]),
        )
        if item:
            item["context"] = (
                "Printed minimum on the profile. Verify clearance, feature and issue on the original."
            )
            yield item


def _overbridge(layer, note):
    if (
        not note
        or note["unit"] != "mm"
        or note["method"] != "layout"
        or printed._note(layer) != note
    ):
        return
    # Keep the complete exception statement and the levels convention
    # separate. Never borrow a metre unit from the chainage note.
    x, y, r, b = note["bbox"]
    labels = sorted(
        [v for v in layer.words[0] if x - 1 < v.cx < r + 65 and y - 1 < v.cy < b + 53],
        key=lambda w: w.cy,
    )
    text = []
    for row in sorted(dim._segments(labels), key=lambda v: v[0].cy):
        text.extend(row)
    if not re.match(
        r"ALL DIMENSIONS ARE IN MILLIMETRES UNLESS NOTED OTHERWISE[.]? "
        r"ALL LEVELS AND CHAINAGES ARE IN METRES UNLESS NOTED OTHERWISE[.]? "
        r"ALL STRUCTURE POSITIONS ARE INDICATIVE\b",
        join(text).text.upper() if text else "",
    ):
        return
    if not detail._clear(layer, *text[:23]):
        return
    return note


def _number(layer, rule):
    return detail._one(
        w
        for w in layer.words[0]
        if abs(w.cx - rule.x) < 0.15 * w.height
        and 0.3 < (rule.y - w.cy) / w.height < 0.95
        and road._NUM.fullmatch(w.text)
        and detail._clear(layer, w)
    )


def _reserve(layer, note, rules):
    words = layer.words[0]
    for line in rules:
        if not 8 < line.right - line.left < 70 or not (fig := _number(layer, line)):
            continue
        h = fig.height
        caption = detail._one(
            w
            for w in words
            if w.text == "CR" and abs(w.cx - line.x) < 0.18 * h and 0.35 < (w.cy - line.y) / h < 1.2
        )
        if not caption or not detail._clear(layer, caption):
            continue
        neighbours = []
        for end, side in ((line.left, -1), (line.right, 1)):
            other = detail._one(
                q
                for q in rules
                if abs(q.y - line.y) < 0.25
                and (q.x - line.x) * side > 0
                and abs((q.right if side == -1 else q.left) - end) < 0.25
            )
            if not other:
                break
            label = detail._one(
                w
                for w in words
                if w.token == "CARRIAGEWAY"
                and abs(w.cx - other.x) < h
                and abs(w.cy - caption.cy) < 0.28 * h
                and detail._clear(layer, w)
            )
            if label:
                neighbours.append(label)
        if len(neighbours) == 2:
            yield road._read(
                layer,
                fig,
                [caption],
                "CR width between carriageways",
                note,
                rule=line,
                context="CR between two carriageways. Confirm the abbreviation and section limits.",
            )


def _abutments(layer, note, rules):
    words = layer.words[0]
    for line in rules:
        if line.right - line.left < 100 or not (fig := _number(layer, line)):
            continue
        h = fig.height
        labels = []
        for end, sign in ((line.left, -1), (line.right, 1)):
            post = detail._one(
                w
                for w in words
                if w.token == "ABUTMENT"
                and 1.2 < sign * (w.cx - end) / h < 6
                and 0 < (line.y - w.cy) / h < 3.2
            )
            if not post:
                break
            label = detail._one(
                w
                for w in words
                if w.token in ("NORTH", "SOUTH", "EAST", "WEST")
                and abs(w.cx - post.cx) < 0.4 * h
                and 1.6 < (w.cy - post.cy) / h < 3.3
            )
            if not label or not detail._clear(layer, post, label):
                break
            labels.extend((post, label))
        if len(labels) == 4 and {labels[1].token, labels[-1].token} in (
            {"EAST", "WEST"},
            {"NORTH", "SOUTH"},
        ):
            yield road._read(
                layer,
                fig,
                labels,
                "Span between abutments",
                note,
                kind="span",
                rule=line,
                context="Verify the faces indicated by both arrows and the stage of design.",
            )


def _walkway(page, engine, layer, note, rules, arrows):
    """Pair the signed clear width with the immediately adjacent parapet height."""
    pairs = []
    for r in rules:
        if not 54 < r.right - r.left < 142:
            continue
        for turn, (top, base, x, gaps) in arrows:
            if (
                turn
                and not gaps
                and 34 < base - top < 95
                and 6 < x - r.left < 17
                and 4 < top - r.y < 13
            ):
                pairs.append((r, top, base, x))
    if len(pairs) != 1:
        return
    r, top, base, x = pairs[0]
    y = (top + base) / 2
    matches = [
        w
        for w in layer.words[0]
        if w.token == "CLEAR" and 0 < r.y - w.cy < 6 and 0 < w.cx - r.x < 12
    ]
    if len(matches) > 1:
        return
    v = matches[0] if matches else None
    # Only exact dimensions. No inference from a minimum height or a slope.
    if v:
        width = detail._one(
            w
            for w in layer.words[0]
            if w.right < v.left and v.left - w.right < 3 and abs(w.cy - v.cy) < 0.3
        )
        if not width or not detail._clear(layer, width, v) or abs(join([width, v]).cx - r.x) > 1:
            return
        text = [w for w in layer.words[270] if x < w.cy < x + 7 and top < 1000 - w.cx < base]
        text.sort(key=lambda w: w.cx)
        if [w.token for w in text] != ["EQUESTRIAN", "PARAPET"]:
            return
        height = detail._one(
            w for w in layer.words[270] if x - 6 < w.cy < x and abs(1000 - w.cx - y) < 4
        )
        if not height or not all(printed._clean(layer, w, 270) for w in [*text, height]):
            return
        prefix = road._read(layer, width, [v], "Clear width at parapets", note, rule=r)
        label = [layout.displayed(w, 270) for w in text]
        measured = road._read(
            layer, height, label, "Equestrian parapet height", note, kind="height", angle=270
        )
    else:
        if not any(abs(w.cx - r.x) < 18 and 0 < r.y - w.cy < 8 for w in layer.hidden):
            return
        row = _paired(
            page, engine, (r.x - 27, r.y - 12, r.x + 27, r.y - 0.9), r"[1-9]\d{2,4} Clear"
        )
        if not row or len(row) != 2 or abs(join(row).cx - r.x) > 1.8:
            return
        word = _paired(
            page, engine, (x - 7.5, y - 16, x - 0.7, y + 16), r"[1-9]\d{2,4}", vertical=True
        )
        label = _paired(
            page,
            engine,
            (x + 0.8, top + 1.4, x + 6.5, base - 2.2),
            r"Equestrian parapet",
            vertical=True,
        )
        if not word or not label or abs(1000 - word[0].cx - y) > 1.7:
            return
        prefix = dim._candidate(
            "width",
            "Clear width at parapets",
            row[0],
            row[0].text,
            "mm",
            "sheet_note",
            "ocr",
            ref=row[1],
            note=note,
        )
        height = layout.displayed(word[0], 270)
        measured = dim._candidate(
            "height",
            "Equestrian parapet height",
            replace(height, confidence=word[0].confidence),
            height.text,
            "mm",
            "sheet_note",
            "ocr",
            ref=replace(layout.displayed(join(label), 270), confidence=join(label).confidence),
            note=note,
        )
        if prefix:
            prefix["line_bbox"] = r.box
    if prefix and measured:
        measured.update(
            rotate_ccw=270, line_bbox=[round(x - 0.6), round(top), round(x + 0.6), round(base)]
        )
        for item in [prefix, measured]:
            item["context"] = (
                "Indicative section. Verify faces, parapet type, issue and current dimensions."
            )
            yield item


def read(page, words, engine):
    from .recognition import transform

    if not 28 <= len(words) <= 1800:
        return []
    tokens = {w.token for w in words}
    profile = {"PROFILE", "PLAN", "DATUM", "CHAINAGE"} <= tokens
    structure = {"SECTION", "OVERBRIDGE", "POSITIONS", "INDICATIVE", "MILLIMETRES"} <= tokens
    if not (profile or structure):
        return []
    layer = layout.read(page)
    if not layer or layer.orientation or not layer.hidden:
        return []
    if profile and not structure:
        return list(_minimums(page, layer, engine))
    notes = dim.unit_notes(words, "layout")
    if len(notes) != 1 or not road._check_digits(page, layer, transform):
        return []
    note = _overbridge(layer, notes[0])
    if not note:
        return []
    extra = []
    arrows = list(dimension_lines._rules(page, transform, sections=extra, short_vertical=True))
    rules = _horizontal(arrows, extra)
    items = [
        *_reserve(layer, note, rules),
        *_abutments(layer, note, rules),
        *_walkway(page, engine, layer, note, rules, arrows),
    ]
    return [item for item in items if item][:6]
