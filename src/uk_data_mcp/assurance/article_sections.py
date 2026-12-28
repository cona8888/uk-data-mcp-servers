"""Read independent, explicitly dimensioned technical illustrations.

Only use the units on each value. Adjacent diagrams, body text, page numbers,
scale bars and dimensions inferred from drawing proportions cannot supply units.
"""

from __future__ import annotations

import re

import pypdfium2 as pdf
from PIL import ImageOps

from . import dimensions
from . import ruled_scans as rs
from .title_block import bbox, join

_COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_PLATE = ("CROSSSECTIONS", "OF", "BRIDGE", "DECKS")


def _reverse_rows(view):
    """Find reverse type between two dark bands on the same column."""
    w, h = view.size
    for x in (0, w // 2):
        col = view.crop((x, 0, x + w // 2, h))
        mask = col.point(lambda v: 255 if v < 153 else 0)
        bars = []
        for t, b in rs.bands(rs.profile(mask), 161, 2):
            if not 0.003 * h <= b - t <= 0.011 * h or t < h * 0.19:
                continue
            row = mask.crop((0, t, mask.width, b))
            for lft, rgt in rs.bands(rs.profile(row, True), 146, 9):
                if 0.32 * w < rgt - lft < 0.48 * w:
                    bars.append(
                        (
                            round(1000 * (x + lft) / w),
                            round(t * 1000 / h),
                            round(1000 * (x + rgt) / w),
                            round(b * 1000 / h),
                        )
                    )
        for (left, top, right, mid), (a, b, c, end) in zip(bars, bars[1:]):
            if (
                max(abs(a - left), abs(c - right)) <= 3
                and 2 <= b - mid <= 8
                and 14 <= end - top <= 28
            ):
                yield left, top, right, end


def _span_caption(words):
    """Demand an explicit number of spans in the local caption."""
    if (
        not 6 <= len(words) <= 37
        or words[0].token != "FIG"
        or not re.fullmatch(r"[1-9]\d*\.?", words[1].text)
    ):
        return
    count = []
    for i, w in enumerate(words):
        if w.text.lower() not in _COUNTS:
            continue
        part = words[i : i + 3]
        if (
            len(part) == 3
            and part[1].token in {"STEEL", "CONCRETE", "MASONRY"}
            and part[2].token == "SPANS"
        ):
            title = join(part)
            if title.confidence >= 84:
                count.append((_COUNTS[w.text.lower()], title))
    if len(count) == 1:
        return count[0]


def _millimetres(words):
    """Require consecutive explicit units on the same row."""
    found = []
    if len(words) > 55 or any(
        v.token in {"VARIES", "TOTAL", "MIN", "MAX", "APPROX", "TYP"} for v in words
    ):
        return []
    for w in words:
        if not re.fullmatch(r"[1-9]\d{3,5}", w.text):
            continue
        units = [
            v
            for v in words
            if v.text == "mm" and abs(v.cy - w.cy) < 2 and 0 <= v.left - w.right < 4
        ]
        if len(units) != 1:
            return []
        found.append((w.text, join([w, units[0]])))
    return sorted(found, key=lambda pair: pair[1].cx)


def _spans(first, second, count, title):
    row = _millimetres(first)
    alt = _millimetres(second)
    if len(row) != count or len(alt) != count:
        return
    for (value, w), (candidate, v) in zip(row, alt):
        if (
            abs(w.cy - row[0][1].cy) > 3
            or abs(v.cy - alt[0][1].cy) > 3
            or value != candidate
            or min(w.confidence, v.confidence) < 67
            or max(w.confidence, v.confidence) < 86
            or max(abs(x - y) for x, y in zip(bbox(w), bbox(v))) > 3
        ):
            return
    if any(b.left - a.right < 9 for (_, a), (_, b) in zip(row, row[1:])):
        return
    for (value, w), (_, v) in zip(row, alt):
        item = dimensions._candidate(
            "span", "Illustrated span", w, value, "mm", "value", "ocr", ref=title
        )
        if item:
            item["confidence"] = min(item["confidence"], v.confidence)
            item["context"] = (
                "Span count agrees with the figure caption. Confirm the support axes and "
                "the issue of the underlying drawing."
            )
            yield item


def _girders(source, api, view, box):
    """A second diagram can have a separate caption and different units."""
    from .recognition import region, tess_words

    left, _, right, caption_end = box
    # A narrower section drawing may occupy only part of the column.
    # Search the subsection occupying the inner two thirds of the column.
    right = round(left + (right - left) * 0.76)
    left = max(0, left - 10)
    col = view.crop((left * view.width // 1000, 0, right * view.width // 1000, view.height))
    ink = col.point(lambda v: 255 if v < 154 else 0)
    frames = []
    for top, end in rs.bands(rs.profile(ink), 122, 2):
        if (
            not 0.016 * view.height < end - top < 0.032 * view.height
            or top < max(0.47, (caption_end + 218) / 1000) * view.height
        ):
            continue
        band = ink.crop((0, top, ink.width, end))
        for a, b in rs.bands(rs.profile(band, True), 120, 6):
            length = round(1000 * (b - a) / view.width)
            if 255 < length < 336:
                frames.append(
                    (left + round(1000 * a / view.width), round(1000 * top / view.height))
                )
    if len(frames) != 1:
        return
    x, y = frames[0]
    if x < 4 or x > 728 or y > 966:
        return
    box = x - 2, y - 3, x + 239, y + 28
    titles = []
    for edge in (3600, 4560):
        words = tess_words(api, ImageOps.invert(region(source, box, edge)), box, 7)
        if not any(w.token == "FIG" for w in words):
            return
        for i, w in enumerate(words):
            if w.token != "THREE":
                continue
            part = join(words[i : i + 5])
            if part.text.lower() == "three main steel plate girders" and part.confidence >= 83:
                titles.append(part)
    if len(titles) != 2 or abs(titles[0].cx - titles[1].cx) > 3:
        return
    caption = titles[0]
    upper = x + 34, y - 180, x + 237, y - 148
    lower = x + 79, y - 106, x + 195, y - 8
    widths = []
    notes = []
    for edge in (3600, 4560):
        values = _millimetres(tess_words(api, region(source, upper, edge), upper))
        if len(values) == 2:
            widths.append(values)
        text = tess_words(api, region(source, lower, edge), lower)
        for i, w in enumerate(text):
            if not re.fullmatch(r"[1-9]\d{1,2}", w.text) or i + 1 >= len(text):
                continue
            unit = text[i + 1]
            if unit.text != "mm" or abs(unit.cy - w.cy) > 2 or not 0 <= unit.left - w.right < 5:
                continue
            value = join([w, unit])
            labels = [
                v
                for v in text
                if v.token == "BALLAST"
                and abs(v.cx - value.cx) < 6
                and 5 < v.cy - value.cy < 13
                and v.confidence >= 84
            ]
            if (
                len(labels) == 1
                and value.confidence >= 84
                and not any(
                    v.token in {"MIN", "MAX", "MINIMUM", "MAXIMUM", "APPROX", "VARIES", "TYP"}
                    for v in text
                )
            ):
                notes.append((value, w.text, labels[0]))
    if len(widths) != 2:
        return
    for pairs in zip(*widths):
        (value, a), (other, b) = pairs
        if not (
            value == other
            and min(a.confidence, b.confidence) >= 86
            and abs(a.cx - b.cx) < 3
            and abs(a.cy - b.cy) < 2
        ):
            return
    (_, a), (_, b) = widths[0]
    if not (abs(a.cy - b.cy) < 3 and 45 < b.cx - a.cx < 116):
        return
    for value, fig in widths[0]:
        item = dimensions._candidate(
            "width", "Girder bay width", fig, value, "mm", "value", "ocr", ref=caption
        )
        if item:
            item["context"] = (
                "Two separate widths on a three-girder section. Check centre lines and deck edges."
            )
            yield item
    if len(notes) == 2 and notes[0][1] == notes[1][1] and abs(notes[0][0].cx - notes[1][0].cx) < 3:
        value, number, label = notes[0]
        item = dimensions._candidate(
            "thickness", "Ballast thickness", value, number, "mm", "value", "ocr", ref=label
        )
        if item:
            item["context"] = (
                "Printed ballast detail. Verify the layer limits against the design section."
            )
            yield item


def elevation(source, api):
    """Two-column or facing-page scans may include more than one diagram."""
    from .recognition import region, tess_words

    w, h = source.get_size()
    if not (1.24 < w / h < 1.72 and 1 <= pdf.raw.FPDFPage_CountObjects(source) <= 120):
        return
    if not next(source.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE], max_depth=1), None):
        return
    view = region(source, (0, 0, 1000, 1000), 2040)
    boxes = list(_reverse_rows(view))
    if len(boxes) != 1:
        return
    x, t, r, b = boxes[0]
    box = (x + 3, t - 1, r - round(0.055 * (r - x)), b - 3)
    captions = []
    for edge, mode in ((3890, 7), (4910, 6)):
        words = tess_words(api, ImageOps.invert(region(source, box, edge)), box, mode)
        found = _span_caption(words)
        if not found:
            return
        captions.append(found)
    (count, title), (other, ref) = captions
    if count != other or title.text != ref.text or abs(title.cx - ref.cx) > 3:
        return
    # The row must sit under a narrow dark band over the same part of the figure.
    strip = view.crop((round(x * view.width / 1000), 0, round(r * view.width / 1000), view.height))
    ink = strip.point(lambda v: 255 if v < 158 else 0)
    bands = [
        (round(1000 * y / view.height), round(1000 * z / view.height))
        for y, z in rs.bands(rs.profile(ink), 90, 2)
    ]
    candidates = [
        y
        for (y, z), (u, v) in zip(bands, bands[1:])
        if 96 < t - y < 166 and z - y <= 2 and 10 < u - y < 37 and 4 <= v - u <= 12
    ]
    if len(candidates) != 1:
        return
    y = candidates[0]
    area = (x + 26, y - 19, r - 49, y + 22)
    readings = [tess_words(api, region(source, area, scale), area) for scale in (4930, 5800)]
    spans = list(_spans(*readings, count, title))
    if spans:
        yield from spans
        yield from _girders(source, api, view, boxes[0])


def plate_caption(words):
    """The existing text layer directs OCR. Check the visible caption again."""
    if not 15 <= len(words) <= 220 or not 2 <= sum(w.token == "BRIDGE" for w in words) <= 9:
        return
    headings = [
        words[i : i + 4]
        for i, v in enumerate(words)
        if v.token == "CROSSSECTIONS" and tuple(v.token for v in words[i : i + 4]) == _PLATE
    ]
    if len(headings) == 1:
        return join(headings[0])


def _lines(view):
    w, h = view.size
    for y in rs.rules(view, False, 0.32, 1):
        if not 0.08 * h < y < 0.93 * h:
            continue
        row = view.crop((0, y - 1, w, y + 2)).point(lambda v: 255 if v < 188 else 0)
        runs = rs.bands(rs.profile(row, True), 50, 8)
        for a, r in runs:
            if 0.48 * w < r - a < 0.92 * w and abs((a + r) / 2 - w / 2) < 0.04 * w:
                level = round(1000 * y / h)
                yield [round(1000 * a / w), level, round(1000 * r / w), level]


def _row_word(words, level):
    choices = [
        w
        for w in words
        if abs(w.cx - 500) < 24
        and 6 < level - w.cy < 15
        and re.fullmatch(r"[1-9]\d{0,2}\.\d{1,3}m", w.text)
    ]
    if len(choices) != 1:
        return
    value = choices[0]
    if any(
        (w.token or w.text in {"+", "-", "~", "±"})
        and w != value
        and abs(w.cx - value.cx) < 80
        and abs(value.cy - w.cy) < value.height * 0.65
        for w in words
    ):
        return
    return value


def plate(source, api, words, heading):
    from .recognition import region, tess_words

    w, h = source.get_size()
    if not 1.24 < h / w < 1.76 or heading.cy < 570 or abs(heading.cx - 500) > 60:
        return
    view = region(source, (0, 0, 1000, 1000), 2040)
    lines = []
    for line in _lines(view):
        level = line[1]
        word = _row_word(words, level)
        if word and any(
            w.token == "BRIDGE"
            and abs(w.cx - 500) < 72
            and level + 58 < w.cy < min(level + 210, heading.cy - 15)
            for w in words
        ):
            lines.append((line, word))
    if not 2 <= len(lines) <= 6 or any(b[0][1] - a[0][1] < 72 for a, b in zip(lines, lines[1:])):
        return
    y = round(heading.cy)
    if y >= 980:
        return
    box = (245, y - 20, 752, y + 19)
    cap = tess_words(api, region(source, box, 3980), box, 7)
    if (
        len(cap) != 6
        or tuple(w.token for w in cap[2:]) != _PLATE
        or min(w.confidence for w in cap) < 78
    ):
        return
    title = join(cap[2:])
    for line, word in lines:
        y = line[1]
        box = (411, y - 25, 596, y)
        readings = []
        for edge in (3690, 5260):
            read = _row_word(tess_words(api, region(source, box, edge), box), y)
            if (
                read
                and read.text == word.text
                and abs(word.cx - read.cx) < 4
                and read.confidence >= 82
            ):
                readings.append(read)
        if len(readings) != 2 or abs(readings[0].cy - readings[1].cy) > 2:
            continue
        fig = min(readings, key=lambda v: v.confidence)
        item = dimensions._candidate(
            "width", "Deck section width", fig, fig.text[:-1], "m", "value", "ocr", ref=title
        )
        if item:
            item["line_bbox"] = line
            item["context"] = (
                "Section width corroborated by printed and selectable text. The plate compares "
                "multiple decks. Check the individual subfigure and bridge."
            )
            yield item
