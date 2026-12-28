"""Check paired square and skew dimensions on an outlined bridge elevation.

Geometry selects small OCR regions. No page length, scale factor, or inferred
symmetry supplies any dimension. Only matching transcriptions are returned.
"""

from __future__ import annotations

import re

import pypdfium2 as pdf
from PIL import Image

from . import dimensions as dim
from . import ruled_scans as rs
from .title_block import Word, bbox, join, lines

_BODY = (104, 326, 750, 755)
_NOTE = (842, 91, 995, 204)


def _rules(im):
    panel = rs.Panel(im, _BODY, None)
    central = im.crop((round(im.width * 0.17), 0, round(im.width * 0.764), im.height))
    rows = rs.rules(central, False, 0.62, 1)
    if len(rows) > 90:
        return
    for y in rows:
        if not 2 <= y <= im.height - 3:
            continue
        ink = im.crop((0, y - 1, im.width, y + 2)).point(lambda v: 255 if v < 170 else 0)
        runs = rs.bands(rs.profile(ink, True), 55, 7)
        for x, r in runs:
            if 0.46 * im.width < r - x < 0.93 * im.width and x > 4 and r < im.width - 4:
                a, t, b, _ = panel.box((x, y, r, y))
                yield round(a), round(t), round(b)


def _layout(im):
    """A broad span pair below an aligned roadway strip and its base."""
    bars = list(_rules(im))
    for (x, y, r), (a, b, c) in zip(bars, bars[1:]):
        if not (9 <= b - y <= 17 and max(abs(x - a), abs(r - c)) <= 4):
            continue
        above = [
            v for v in bars if y - 100 < v[1] < y - 17 and abs(v[0] - x) < 16 and abs(v[2] - r) < 16
        ]
        for road, base in zip(above, above[1:]):
            if (
                13 <= base[1] - road[1] <= 27
                and 24 <= y - base[1] <= 61
                and max(abs(road[0] - base[0]), abs(road[2] - base[2])) < 8
            ):
                yield x, y, r, b, road[1], base[1]


def _agreed(first, second):
    return (
        first.text.upper() == second.text.upper()
        and min(first.confidence, second.confidence) >= 80
        and max(abs(a - b) for a, b in zip(bbox(first), bbox(second))) <= 2
    )


def _pairs(source, api, rect, scales, turn=False):
    from .recognition import region, tess_words

    # Local coordinates are used only to read the perpendicular captions.
    box = (0, 0, 1000, 1000) if turn else rect
    views = []
    for edge in scales:
        im = region(source, rect, edge)
        if turn:
            im = im.transpose(Image.Transpose.ROTATE_270)
        words = tess_words(api, im, box)
        forbidden = {"VARIES", "MAXIMUM", "MAX", "NOMINAL", "TYPICAL", "APPROX", "TYP", "TBC"}
        if not turn:
            forbidden.update(("MIN", "MINIMUM"))
        if not 2 <= len(words) <= 120 or any(
            v.token in forbidden
            or (
                any(mark in v.text for mark in "±~<>≤≥")
                and not (
                    turn
                    and v.text in {"<", ">"}
                    and (v.left == 0 or v.right >= 999)
                    and not any(
                        abs(n.cy - v.cy) < 0.5 * n.height and n.text[:1].isdigit() for n in words
                    )
                )
            )
            for v in words
        ):
            return
        views.append(words)
    for w in views[0]:
        if turn:
            matches = [
                v
                for v in views[1]
                if w.text.upper() == v.text.upper()
                and abs(w.cx - v.cx) < 18
                and abs(w.cy - v.cy) < 22
                and min(w.confidence, v.confidence) >= 85
            ]
        else:
            matches = [v for v in views[1] if _agreed(w, v)]
        if len(matches) == 1:
            yield w


def _unit(source, api):
    from .recognition import region, tess_words

    results = []
    for edge in (5250, 6600):
        words = tess_words(api, region(source, _NOTE, edge), _NOTE)
        notes = dim.unit_notes(words, "ocr")
        if (
            len(notes) != 1
            or notes[0]["unit"] != "mm"
            or notes[0]["confidence"] < 87
            or not {"DIMENSIONS", "UNLESS", "NOTED"} <= {w.token for w in words}
        ):
            return
        results.append(notes[0])
    a, b = results
    if a["raw"] == b["raw"] and max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])) <= 2:
        return a


def _reading(figure, title, kind, name, note, context):
    item = dim._candidate(
        kind, name, figure, figure.text, "mm", "sheet_note", "ocr", note=note, ref=title
    )
    if item:
        item["context"] = context
        return item


def _spans(words, top, bottom, centre, note):
    groups = list(lines(words))
    headings = [
        row
        for row in groups
        if bottom + 11 < row[0].cy < bottom + 53 and join(row).text.upper() == "SQUARE ELEVATION"
    ]
    if len(headings) != 1:
        return
    found = []
    for name, y in (("SQUARE", top), ("SKEW", bottom)):
        row = sorted(
            [w for w in words if abs(w.cy - y + 4) < 2.9 and abs(w.cx - centre) < 86],
            key=lambda w: w.cx,
        )
        if (
            len(row) != 3
            or not re.fullmatch(r"[1-9]\d{3,5}", row[0].text)
            or row[1].text not in {"-", "–"}
            or row[2].text.upper() != name
            or abs(join(row).cx - centre) > 10
        ):
            return
        item = _reading(
            row[0],
            row[2],
            "span",
            name.capitalize() + " span",
            note,
            "Printed elevation pair. Check the support axes, issue and design basis.",
        )
        if not item:
            return
        found.append(item)
    if int(found[1]["raw"]) > int(found[0]["raw"]):
        yield from found


def _widths(words, level, note):
    strip = sorted([w for w in words if abs(w.cy - level + 4) < 2.2], key=lambda w: w.cx)
    below = [v for v in words if 1 < v.cy - level < 9 and v.token in {"NMU", "VERGE", "FOOTWAY"}]
    core = []
    others = []
    for i, fig in enumerate(strip):
        if not re.fullmatch(r"[1-9]\d{3,4}", fig.text):
            continue
        label = None
        main = False
        if i + 2 < len(strip) and strip[i + 1].text in {"-", "–"}:
            rest = strip[i + 2 : i + 4]
            if rest[0].token == "CARRIAGEWAY":
                label = rest[0]
            elif join(rest).text.upper() == "CENTRAL RESERVE":
                label = join(rest)
            if not label or not 0 <= label.left - fig.right <= 12:
                continue
            main = True
        else:
            near = [w for w in below if abs(w.cx - fig.cx) < 2.5]
            if len(near) != 1:
                continue
            label = near[0]
        name = label.text.capitalize() if label.token != "NMU" else "NMU"
        item = _reading(
            fig,
            label,
            "width",
            name + " width",
            note,
            "Roadway on the elevation. Check which route the width refers to.",
        )
        if item:
            (core if main else others).append(item)
    if len(others) > 12:
        return
    if [v["label"] for v in core] == [
        "Carriageway width",
        "Central reserve width",
        "Carriageway width",
    ]:
        yield from core
        yield from others


def _original(word, rect):
    x, t, r, b = rect
    return Word(
        word.text,
        x + word.top * (r - x) / 1000,
        b - word.right * (b - t) / 1000,
        x + word.bottom * (r - x) / 1000,
        b - word.left * (b - t) / 1000,
        word.confidence,
    )


def _lower_labels(source, api, words, level):
    # On narrow paths an extension line can touch a word in the row OCR.
    # Inspect a complete second line under an otherwise unqualified value.
    from PIL import ImageOps

    from .recognition import region, tess_words

    for fig in words:
        if not (re.fullmatch(r"[1-9]\d{3,4}", fig.text) and abs(fig.cy - level + 4) < 2.2):
            continue
        if (
            fig.cx < 12
            or fig.cx > 988
            or any(
                (0 < w.left - fig.right < 8 and w.text == "-")
                or (abs(w.cx - fig.cx) < 3 and 1 < w.cy - level < 9)
                for w in words
            )
        ):
            continue
        x = round(fig.cx)
        rect = (x - 11, level, x + 11, level + 10)
        seen = []
        for edge in (4990, 5970):
            crop = region(source, rect, edge)
            padded = ImageOps.expand(crop, 13, 255)
            sx, sy = 13 * 22 / crop.width, 13 * 10 / crop.height
            box = (x - 11 - sx, level - sy, x + 11 + sx, level + 10 + sy)
            result = tess_words(api, padded, box, 7)
            if len(result) == 1 and result[0].text.upper() in {"NMU", "VERGE", "FOOTWAY"}:
                seen.extend(result)
        if len(seen) == 2 and _agreed(*seen):
            yield seen[0]


def _vertical(words, rect, note):
    labels = []
    for row in lines(words, tolerance=0.46):
        if (
            len(row) == 2
            and re.fullmatch(r"[1-9]\d{3,4}", row[0].text)
            and row[1].token in {"MIN", "MINIMUM"}
        ):
            labels.append((row[0], row[1]))
    beam = [w for w in words if w.token == "BEAM"]
    materials = [w for w in words if w.token in {"STEEL", "PRECAST", "CONCRETE"}]
    numbers = [w for w in words if re.fullmatch(r"[1-9]\d{3,4}", w.text)]
    if len(labels) != 1 or len(beam) != 1 or len(numbers) != 2 or len(materials) != 1:
        return
    fig, minimum = labels[0]
    number = next((w for w in numbers if w != fig), None)
    if not number:
        return
    title = join([materials[0], beam[0]])
    if not (
        number.cy - fig.cy > 200
        and 38 < title.cy - number.cy < 175
        and abs(title.cx - number.cx) < 105
    ):
        return
    for value, key, kind, name, context in (
        (
            fig,
            minimum,
            "clearance",
            "Minimum clearance",
            "Minimum marked on the elevation. Verify the vertical envelope and road levels.",
        ),
        (
            number,
            title,
            "depth",
            title.text.capitalize() + " depth",
            "Vertical beam callout. Verify the section limits and any surfacing separately.",
        ),
    ):
        item = _reading(_original(value, rect), _original(key, rect), kind, name, note, context)
        if item:
            item["rotate_ccw"] = 270
            yield item


def read(source, api):
    """Coarse layout first. Don't run a full-page text pass on dense path drawings."""
    from .recognition import region

    if isinstance(source, Image.Image):
        return
    w, h = source.get_size()
    if not (1.22 < w / h < 1.78 and 1200 <= pdf.raw.FPDFPage_CountObjects(source) <= 30000):
        return
    groups = list(_layout(region(source, _BODY, 3920)))
    if len(groups) != 1 or not (note := _unit(source, api)):
        return
    x, top, r, bottom, road, base = groups[0]
    centre = (x + r) // 2
    band = (centre - 181, top - 28, centre + 167, top + 61)
    if band[0] < 0 or band[2] > 1000 or band[3] > 1000:
        return
    pair = list(_pairs(source, api, band, (4800, 6250)))
    spans = list(_spans(pair, top, bottom, centre, note))
    if not spans:
        return
    yield from spans
    across = (x - 10, road - 14, r + 10, base + 3)
    if across[0] < 0 or across[2] > 1000:
        return
    widths = list(_pairs(source, api, across, (5390, 6400)))
    items = list(_widths(widths, road, note))
    if not items:
        across = (x - 8, road - 15, min(1000, r + 11), base + 2)
        widths = list(_pairs(source, api, across, (5390, 7400)))
        items = list(_widths(widths, road, note))
    if not items:
        return
    if len(items) < 6:
        supplements = list(_lower_labels(source, api, widths, road))
        if supplements:
            items = list(_widths(widths + supplements, road, note))
    yield from items
    # The two vertical callouts are beside the first carriageway.
    first = items[0]
    near = first["label_bbox"][2]
    rect = (near - 6, road - 69, near + 56, road - 3)
    if rect[0] < 0 or rect[1] < 0 or rect[2] > 1000:
        return
    vertical = list(_pairs(source, api, rect, (5390, 6630), True))
    yield from _vertical(vertical, rect, note)
