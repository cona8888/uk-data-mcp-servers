"""Read a scanned general arrangement from one bounded greyscale working image.

The PDF search layer locates possible fields. It never supplies characters,
confidence, dimensions, units or as-built status. Confirm the printed title
before looking at any section and use OCR coordinates for all evidence.
"""

from __future__ import annotations

import re
from dataclasses import replace

from . import component_grid as grid
from . import road_profiles
from .ruled_scans import Panel, _values
from .title_block import Word, reliable, words_from_glyphs


def locate(text, raw, bounds, rotation, transform):
    """Discard the unpainted text after locating a table and section bands."""
    if len(raw) > 18000 or not all(
        v in raw.upper() for v in ("PIN", "ORIGINATOR", "LOCATION", "CARRIAGEWAY")
    ):
        return
    glyphs = []
    for i, ch in enumerate(raw):
        if ch.isspace() or not ch.isprintable():
            continue
        x, y, u, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
        if 0 < x < u < 1000 and 0 < y < b < 1000 and b - y < 35:
            glyphs.append(Word(ch, x, y, u, b))
    a, t, c, b = bounds
    aspect = (b - t) / (c - a)
    words = words_from_glyphs(glyphs, 1 / aspect if rotation % 180 else aspect)
    frame = grid.grid(words)
    if not frame or frame.top < 810 or frame.left < 670:
        return
    regions = []
    for w in words:
        if (
            w.cx > 812
            or not 3 < w.height < 11
            or not ("CARRIAGEWAY" in w.token or w.token.endswith("ERGE"))
        ):
            continue
        nearby = [
            v
            for v in words
            if abs(v.cx - w.cx) < w.height
            and 0.8 * w.height < w.cy - v.cy < 2.4 * w.height
            and re.fullmatch(r"\d{1,2}\.\d{1,3}m?", v.text, re.I)
        ]
        if len(nearby) == 1 and 22 < w.cx < 790 and 24 < w.cy < 975:
            # The two boxes are for the centre of the printed value and
            # the full caption. No field gets its own expected string.
            value = nearby[0]
            centre = value.cx if value.text.lower().endswith("m") else w.cx
            regions.append((centre, w.cy, value.cy, w.height))
        if len(regions) > 10:
            return
    if max(frame.bounds(-3, -2, 163, 44)) <= 1000:
        return replace(frame, prefix=""), regions


def _region(image, area):
    return image.crop(tuple(round(x * dim / 1000) for x, dim in zip(area, image.size * 2)))


def _title(image, loc, ocr, page):
    """Require visible headings and a separately printed project reference."""
    from .recognition import region

    bounds = loc.bounds(-3, -2, 163, 44)
    words = ocr(region(image, bounds, 6000), bounds, 11)
    expected = {
        "DRAWING": (0, 0),
        "PIN": (0, 6),
        "ORIGINATOR": (45, 6),
        "VOLUME": (76, 6),
        "LOCATION": (0, 39),
        "NUMBER": (96, 39),
        "REVISION": (131, 24),
        "PROJECT": (130, 0),
    }
    for label, (x, y) in expected.items():
        a, b, _, _ = loc.bounds(x, y, x + 1, y + 1)
        if not any(
            word.token == label
            and reliable(word, 65)
            and abs(word.left - a) < 13
            and abs(word.cy - b) < 3.2
            for word in words
        ):
            return []
    rect = loc.bounds(131, 4, 159, 13)
    panel = Panel(_region(image, rect), rect, ocr)
    project = _values(
        panel, (0, 0, *panel.image.size), r"[A-Z]{2}\d{5,8}", 65, variants=(0, 1, 2, 3)
    )
    if not project:
        return []
    possible = [
        w
        for w in words
        if w.token == project.text and abs(w.cy - project.cy) < 2 and w.cx > loc.right
    ]
    if not possible:
        return []
    frame = replace(loc, prefix=project.text)
    result = grid.read(frame, lambda box: _region(image, box), ocr, project_only=True)
    if len(result) == 1 and result[0]["key"] == "revision":
        # Re-render just this panel when downsampling joined adjacent
        # characters. The independent issue must agree on both readings.
        again = grid.read(frame, lambda box: region(page, box, 4200), ocr, project_only=True)
        if len(again) == 2 and again[0]["value"] == result[0]["value"]:
            return again
    return result


def _width(image, ocr, area):
    x, y, fy, h = area

    def confirmed(cy, dx, dy, pattern):
        rect = (x - dx, cy - dy, x + dx, cy + dy)
        if min(rect) < 0 or max(rect) > 1000:
            return
        im = _region(image, rect)
        return _values(Panel(im, rect, ocr), (0, 0, *im.size), pattern, 80, variants=(0, 1, 3))

    metric = r"[1-9]\d?\.\d{1,3}m"
    fig = confirmed(fy, min(11, 1.8 * h), 0.57 * h, metric)
    if not fig:
        fig = confirmed(fy, 1.24 * h, 0.51 * h, metric)
    if not fig or not re.fullmatch(metric, fig.text) or abs(fig.cx - x) > h * 0.44:
        return
    label = confirmed(y, min(17, 2.95 * h), 0.60 * h, "(?i:Carriageway|Verge)")
    if not label:
        label = confirmed(y + 0.13 * h, 2.05 * h, 0.49 * h, "(?i:Carriageway)")
    if not label and 0.84 < (y - fy) / h < 1.38:
        label = confirmed(y, 1.16 * h, 0.52 * h, "(?i:Verge)")
    if not label or label.token not in {"CARRIAGEWAY", "VERGE"} or abs(label.cx - fig.cx) > 0.6 * h:
        return
    # Check a wider patch for ranges, conversions and qualifiers. A
    # neighbouring claim must not be truncated into an exact width.
    area = (x - 22, fy - 1.8 * h, x + 22, y + 1.3 * h)
    if min(area) < 0 or max(area) > 1000:
        return
    wide = ocr(_region(image, area), area, 6)
    if not wide:
        return
    for w in wide:
        if w.token == label.token or w.text == fig.text:
            continue
        if abs(w.cx - x) < 2.7 * h and (
            (abs(w.cx - x) < 2.25 * h or w.text.isalpha())
            and (
                road_profiles._QUALIFIER.search(w.text)
                or re.search(r"\d", w.text)
                or w.token
                in {
                    "SEE",
                    "NOTE",
                    "TO",
                    "OR",
                    "ALSO",
                    "UP",
                    "PROPOSED",
                    "EXISTING",
                    "ASPHALT",
                    "INCL",
                    "EXCL",
                }
            )
        ):
            return
    return road_profiles._entry(fig, label, label.text.capitalize())


def read(page, image, api, areas):
    from .recognition import _struck_serial, tess_words

    frame, positions = areas

    def ocr(*args):
        return tess_words(api, *args)

    hits = _title(image, frame, ocr, page)
    if len(hits) != 2 or any(_struck_serial(image, item, 0) for item in hits):
        return [], []
    readings = []
    for area in positions:
        if item := _width(image, ocr, area):
            readings.append(item)
    return hits, readings
