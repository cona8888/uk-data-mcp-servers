"""Read dimensions in framed historical illustrations, separately from drawing status.

A caption's unit applies within its own figure. Never borrow a unit from
another diagram, a paragraph, a scale or an engineering record.
"""

from __future__ import annotations

import re

import pypdfium2 as pdf
from PIL import ImageOps

from . import dimensions, ruled_scans
from .title_block import bbox, join


def _bands(view):
    """Pale bars containing a caption printed in reverse."""
    ink = view.point(lambda x: 255 if 45 <= x <= 222 else 0)
    w, h = ink.size
    for t, b in ruled_scans.bands(ruled_scans.profile(ink), 56, 5):
        if not 0.016 * h <= b - t <= 0.061 * h or t < 0.165 * h or t > 0.919 * h:
            continue
        row = ink.crop((0, t, w, b))
        for a, r in ruled_scans.bands(ruled_scans.profile(row, True), 153, 8):
            if r - a > 0.34 * w:
                yield (
                    round(1000 * a / w),
                    round(1000 * t / h),
                    round(1000 * r / w),
                    round(1000 * b / h),
                )


def _caption(words):
    if len(words) > 40 or not any(w.token == "FIG" for w in words):
        return
    sections = [w for w in words if w.token in {"CROSSSECTION", "ELEVATION"} and w.confidence >= 82]
    if not sections and any(w.token == "REPAIRS" and w.confidence >= 86 for w in words):
        sections = [w for w in words if w.token == "PIER" and w.confidence >= 87]
    if len(sections) != 1:
        return
    for start in range(len(words) - 3):
        group = words[start : start + 4]
        s = join(group)
        if (
            re.fullmatch(r"\(all dimensions in mm\)[.,]?[a-z]?", s.text, re.I)
            and s.confidence >= 86
        ):
            return sections[0], s


def _local_note(source, api, rect):
    from .recognition import region, tess_words

    found = []
    for edge in (3680, 4480):
        words = tess_words(api, ImageOps.invert(region(source, rect, edge)), rect, 6)
        if entry := _caption(words):
            found.append(entry)
    if len(found) != 2:
        return
    (title, note), (repeat, second) = found
    if (
        title.token == repeat.token
        and max(abs(x - y) for x, y in zip(bbox(note), bbox(second))) <= 4
    ):
        return title, {
            "unit": "mm",
            "scope": "figure",
            "raw": note.text,
            "bbox": bbox(note),
            "method": "ocr",
            "confidence": min(note.confidence, second.confidence),
        }


def _figures(words):
    """Retain a thousands space only between two complete groups on one baseline."""
    for index, w in enumerate(words):
        if re.fullmatch(r"[1-9]\d?", w.text) and index + 1 < len(words):
            nxt = words[index + 1]
            if (
                re.fullmatch(r"\d{3}", nxt.text)
                and abs(w.cy - nxt.cy) < 2
                and 0 <= nxt.left - w.right < 1.12 * w.height
            ):
                yield join([w, nxt])
        elif re.fullmatch(r"[1-9]\d{2,4}", w.text) and (
            not index
            or not (
                re.fullmatch(r"[1-9]\d?", words[index - 1].text)
                and abs(w.cy - words[index - 1].cy) < 2
            )
        ):
            yield w


def _chain(words, second, heading, note):
    picks = []
    repeated = list(_figures(second))
    for fig in _figures(words):
        matches = [v for v in repeated if abs(fig.cx - v.cx) < 4 and abs(fig.cy - v.cy) < 3]
        if (
            len(matches) == 1
            and fig.token == matches[0].token
            and min(fig.confidence, matches[0].confidence) >= 63
            and max(fig.confidence, matches[0].confidence) >= 85
        ):
            picks.append(fig)
    if not 3 <= len(picks) <= 12 or not 23 < heading.cy - max(w.cy for w in picks) < 200:
        return
    wide = max(([v for v in picks if abs(v.cy - w.cy) < 7] for w in picks), key=len)
    if len(wide) < 3 or max(abs(w.cy - v.cy) for w in wide for v in wide) > 7:
        return
    wide.sort(key=lambda w: w.cx)
    if any(a.right >= b.left for a, b in zip(wide, wide[1:])):
        return
    elevation = heading.token == "ELEVATION"
    kind, title = ("span", "Elevation span") if elevation else ("width", "Cross-section width")
    # A visible overall width above the chain must agree with the printed
    # components. Never generate a missing figure by adding them up.
    totals = [
        v
        for v in picks
        if 10 < wide[0].cy - v.cy < 32
        and abs(v.cx - (wide[0].cx + wide[-1].cx) / 2) < 12
        and int(v.token) == sum(int(w.token) for w in wide)
    ]
    if len(totals) == 1 and not elevation:
        wide.extend(totals)
    # A repeated overall may be hard to OCR because it spans a space.
    # Accept it only if both OCR crops see it and the full widths also agree.
    if not elevation and not totals:
        for top in _figures(words):
            if not (
                10 < wide[0].cy - top.cy < 32
                and abs(top.cx - (wide[0].cx + wide[-1].cx) / 2) < 12
                and int(top.token) == sum(int(w.token) for w in wide)
            ):
                continue
            same = [v for v in repeated if abs(top.cx - v.cx) < 4 and abs(top.cy - v.cy) < 3]
            if (
                len(same) == 1
                and same[0].token == top.token
                and min(top.confidence, same[0].confidence) >= 60
            ):
                wide.append(top)
                break
    for fig in wide:
        item = dimensions._candidate(
            kind, title, fig, fig.token, "mm", "sheet_note", "ocr", note=note, ref=heading
        )
        if item:
            item["context"] = (
                "Unit in the figure caption only. Check individual limits on the illustration."
            )
            yield item


def _local(words):
    return [v for v in words if v.token and v.confidence >= 45]


def _repair_pair(words, centre):
    pier = [
        v for v in words if v.token == "PIER" and abs(v.cx - centre) < 12 and v.confidence >= 87
    ]
    values = sorted(
        (w for w in words if re.fullmatch("[1-9][0-9]{2,4}", w.text)), key=lambda v: v.cx
    )
    if (
        len(pier) != 1
        or len(values) != 2
        or any(w.token in {"VARIES", "MAX", "MIN", "APPROX", "TYP", "NOMINAL"} for w in words)
    ):
        return
    a, b = values
    if (
        abs(a.cy - b.cy) > 2
        or not 34 < b.cx - a.cx < 130
        or abs((a.cx + b.cx) / 2 - pier[0].cx) > 5
        or not 8 < a.cy - pier[0].cy < 24
    ):
        return
    return pier[0], values


def _marks(source, area, vertical, threshold):
    from .recognition import region

    view = region(source, area, 4300).point(lambda v: 255 if v < 190 else 0)
    x, t, r, b = area
    vector = ruled_scans.profile(view, vertical)
    left, right = (x, r) if vertical else (t, b)
    return [
        round(left + (a + end) * 0.5 * (right - left) / len(vector))
        for a, end in ruled_scans.bands(vector, threshold, 2)
    ]


def _side(source, api, area, heading, note, kind):
    """Read a perpendicular value only between witnessed ends of a vertical line."""
    from .paired_elevation import _original
    from .recognition import region, tess_words

    columns = _marks(source, area, True, 125)
    rows = _marks(source, area, False, 80)
    if len(columns) != 1 or not 2 <= len(rows) <= 4:
        return
    x = columns[0]
    y, z = rows[-2:]
    if not 32 < z - y < 120 or x < 24:
        return
    box = (x - 23, y + 2, x - 3, z - 3)
    reads = []
    for edge in (3600, 4560):
        from PIL import Image

        im = region(source, box, edge).transpose(Image.Transpose.ROTATE_270)
        dx, dy = 11000 / im.width, 11000 / im.height
        words = _local(
            tess_words(api, ImageOps.expand(im, 11, 255), (-dx, -dy, 1000 + dx, 1000 + dy), 7)
        )
        if (
            len(words) != 1
            or not re.fullmatch(r"[1-9]\d{2,4}", words[0].text)
            or words[0].confidence < 87
        ):
            return
        reads.append(_original(words[0], box))
    a, b = reads
    if (
        a.text != b.text
        or abs(a.cy - (y + z) / 2) > 6
        or max(abs(v - w) for v, w in zip(bbox(a), bbox(b))) > 2
    ):
        return
    item = dimensions._candidate(
        kind, "Detail " + kind, a, a.text, "mm", "sheet_note", "ocr", note=note, ref=heading
    )
    if item:
        item.update(
            line_bbox=[x, y, x, z],
            rotate_ccw=270,
            context="Vertical figure on the detail. Check both endpoints and any adjacent qualifications.",
        )
        return item


def _pier(source, api, box, heading, note):
    from .recognition import region, tess_words

    x, y, r, _ = box
    mid = round((x + r) / 2)
    if not 390 < r - x < 721 or y < 340:
        return
    if mid < 150 or mid > 865:
        return
    area = (mid - 100, y - 290, mid + 96, y - 215)
    reads = [
        _repair_pair(tess_words(api, region(source, area, edge), area), mid)
        for edge in (3600, 4560)
    ]
    if not all(reads):
        return
    (title, values), (other, second) = reads
    if abs(title.cx - other.cx) > 2:
        return
    level = round(values[0].cy)
    band = (mid - 145, level - 16, mid + 129, level + 21)
    ticks = _marks(source, band, True, 98)
    rows = [p for p in _marks(source, band, False, 98) if 3 < p - level < 12]
    if len(ticks) != 3 or len(rows) != 1 or abs(ticks[1] - mid) > 8:
        return
    for a, b, v, repeated in zip(ticks, ticks[1:], values, second):
        if (
            v.text != repeated.text
            or abs(v.cx - (a + b) / 2) > 6
            or abs(v.cx - repeated.cx) > 3
            or min(v.confidence, repeated.confidence) < 85
        ):
            return
    for a, b, v in zip(ticks, ticks[1:], values):
        item = dimensions._candidate(
            "unassigned", "Pier detail", v, v.text, "mm", "sheet_note", "ocr", note=note, ref=title
        )
        if item:
            item.update(
                line_bbox=[a, rows[0], b, rows[0]],
                context="Offset beside pier centreline. Confirm the feature and both limits.",
            )
            yield item
    area = (x + 9, level + 81, x + 58, level + 176)
    if area[-1] < y and (item := _side(source, api, area, heading, note, "height")):
        yield item


def _recheck(source, api, words, repeat):
    """A weak end figure needs two further consistent reads, with its own box."""
    from .recognition import region, tess_words
    from .title_block import Word

    first = list(_figures(words))
    if len(first) > 12:
        return
    for w in first:
        if w.confidence >= 63:
            continue
        matches = [v for v in _figures(repeat) if abs(v.cx - w.cx) < 4 and abs(v.cy - w.cy) < 3]
        if len(matches) != 1 or w.token != matches[0].token or matches[0].confidence < 89:
            continue
        v = matches[0]
        x, y = round(v.cx), round(v.cy)
        if x < 29 or x > 971 or y < 16:
            continue
        box = (x - 25, y - 14, x + 29, y + 5)
        reads = []
        for edge in (3600, 4560):
            crop = region(source, box, edge)
            dx, dy = 12 * 54 / crop.width, 12 * 19 / crop.height
            padded = (x - 25 - dx, y - 14 - dy, x + 29 + dx, y + 5 + dy)
            new = _local(tess_words(api, ImageOps.expand(crop, 12, 255), padded, 7))
            if (
                len(new) == 1
                and new[0].text == v.text
                and new[0].confidence >= 85
                and abs(new[0].cx - x) < 3
                and abs(new[0].cy - y) < 2
            ):
                reads.extend(new)
        if len(reads) == 2 and w in words:
            words[words.index(w)] = Word(
                v.text, v.left, v.top, v.right, v.bottom, min(el.confidence for el in reads)
            )


def _overall(source, api, scans, items, heading, note):
    """A separate overall figure can include areas outside the internal chain."""
    from .recognition import region, tess_words

    if len(items) < 3 or any(q["kind"] != "width" for q in items):
        return
    kept = [v["bbox"] for v in items]
    centre = (kept[0][0] + kept[-1][2]) / 2
    level = min(b[1] for b in kept)
    outer = [
        w
        for w in _figures(scans[0])
        if 8 < level - w.cy < 34
        and abs(w.cx - centre) < 12
        and int(w.token) > sum(int(v["value_mm"]) for v in items)
    ]
    if len(outer) != 1:
        return
    fig = outer[0]
    other = [v for v in _figures(scans[1]) if abs(fig.cx - v.cx) < 4 and abs(fig.cy - v.cy) < 3]
    if (
        len(other) != 1
        or other[0].token != fig.token
        or min(other[0].confidence, fig.confidence) < 60
    ):
        return
    x, y = round(fig.cx), round(fig.cy)
    if x < 162 or x > 844 or y < 26 or y > 890:
        return
    band = (x - 162, y - 9, x + 156, y + 19)
    ticks = _marks(source, band, True, 105)
    rows = [p for p in _marks(source, band, False, 54) if 2 < p - y < 9]
    if (
        len(ticks) != 2
        or len(rows) != 1
        or ticks[0] > kept[0][0] - 5
        or ticks[1] < kept[-1][2] + 5
        or abs(sum(ticks) / 2 - x) > 4
    ):
        return
    area = (x - 122, y - 23, x + 141, y + 10)
    for scale in (4560, 5680):
        words = _local(tess_words(api, region(source, area, scale), area))
        if len(words) != 1 or words[0].text != fig.token or words[0].confidence < 70:
            return
    item = dimensions._candidate(
        "width",
        "Outer dimension",
        fig,
        fig.token,
        "mm",
        "sheet_note",
        "ocr",
        ref=heading,
        note=note,
    )
    if item:
        item["confidence"] = min(item["confidence"], other[0].confidence)
        item["line_bbox"] = [ticks[0], rows[0], ticks[1], rows[0]]
        item["context"] = (
            "Printed outer width exceeds the sum of the inner strip widths. "
            "Check the two different limits. Do not sum the strips to infer an overall width."
        )
        yield item
        side = (ticks[0] - 48, y + 36, ticks[0] - 12, y + 98)
        if side[0] >= 1 and (depth := _side(source, api, side, heading, note, "depth")):
            yield depth


def _read_band(source, api, box, heading, note):
    from .recognition import region, tess_words

    x, y, r, _ = box
    if heading.token == "PIER":
        yield from _pier(source, api, box, heading, note)
        return
    inset = round((r - x) * 0.052)
    if heading.token == "ELEVATION":
        inset = round((r - x) * 0.105)
        area = (x + inset, y - 121, r - inset, y - 81)
    else:
        area = (x + inset, y - 160, r - inset, y - 70)
    scans = []
    for edge in (4270, 5170):
        words = tess_words(api, region(source, area, edge), area)
        if len(words) > 50 or any(
            w.token in {"VARIES", "MAX", "MIN", "APPROX", "TYP"} for w in words
        ):
            return
        scans.append(words)
    if heading.token == "CROSSSECTION":
        _recheck(source, api, *scans)
    items = list(_chain(*scans, heading, note))
    yield from items
    if heading.token == "CROSSSECTION":
        yield from _overall(source, api, scans, items, heading, note)


def _bars(words):
    """Explicit bar diameter, spacing or a qualified grouting extent."""
    for i, w in enumerate(words):
        if not re.fullmatch(r"[1-9]\d{1,2}", w.text):
            continue
        group = words[i : i + 3]
        if (
            len(group) != 3
            or group[1].text != "mm"
            or group[2].text.lower() != "diameter"
            or max(abs(v.cy - w.cy) for v in group) > 2
            or not any(
                v.token in {"BARS", "STITCHING", "MACALLOY", "STEEL"}
                and v.confidence >= 83
                and (
                    (abs(v.cy - w.cy) < 3 and 0 < v.left - group[-1].right < 15)
                    or (5 < v.cy - w.cy < 14 and abs(v.left - w.left) < 6)
                )
                for v in words
            )
        ):
            continue
        if any(
            0 < w.left - v.right < 1.65 * w.height
            and abs(v.cy - w.cy) < w.height
            and (v.token or v.text in {"±", "~", "-", "+"})
            for v in words
        ):
            continue
        yield "diameter", "Bar diameter", join(group[:2]), w.text, "mm", group[2]
    for n, w in enumerate(words):
        if (
            n > 0
            and n + 1 < len(words)
            and w.text.endswith("m")
            and (
                re.fullmatch(r"[1-9]\d?(?:\.\d+)?m", w.text)
                and words[n - 1].text.lower() == "at"
                and words[n + 1].text.lower() == "centres"
                and max(abs(v.cy - w.cy) for v in [words[n - 1], words[n + 1]]) < 2
            )
        ):
            labels = [
                v
                for v in words
                if v.token == "STITCHING"
                and v.confidence >= 82
                and 0 < v.cx - w.cx < 150
                and 8 < w.cy - v.cy < 29
            ]
            if len(labels) == 1 and any(
                v.token == "BARS"
                and v.confidence >= 82
                and abs(v.cy - labels[0].cy) < 2
                and 0 < v.left - labels[0].right < 10
                for v in words
            ):
                yield "spacing", "Stitching bar spacing", w, w.text[:-1], "m", words[n + 1]
        if n >= 4 and re.fullmatch(r"[1-9]\d{0,2}m\)", w.text):
            ref = join(words[n - 4 : n])
            if ref.text.lower() == "extent of grouting (approx." and abs(ref.cy - w.cy) < 2:
                yield "length", "Approximate grouting extent", w, w.text[:-2], "m", ref


def _grouting(source, api, image):
    from .recognition import region, tess_words

    rows = [round(1000 * y / image.height) for y in ruled_scans.rules(image, False, 0.32, 1)]
    matches = [
        a
        for a, b, c, d in zip(rows, rows[1:], rows[2:], rows[3:])
        if 561 < a < 747 and 1 <= b - a <= 4 and 8 < c - b < 25 and 1 <= d - c <= 4
    ]
    if len(matches) != 1:
        return
    y = matches[0]
    area = (120, y - 55, 882, min(y + 242, 995))
    readings = []
    for scale in (3510, 4510):
        words = tess_words(api, region(source, area, scale), area)
        if (
            len(words) > 110
            or not {"GROUTING", "CURTAIN", "DIAMETER", "BARS"} <= {w.token for w in words}
            or any(
                w.token in {"MINIMUM", "MIN", "MAX", "MAXIMUM", "NOMINAL", "VARIES", "TYPICAL"}
                for w in words
            )
        ):
            return
        readings.append(list(_bars(words)))
    for kind, title, fig, val, unit, ref in readings[0]:
        if min(fig.confidence, ref.confidence) < 82:
            continue
        if any(
            (k, v, u) == (kind, val, unit)
            and abs(w.cy - fig.cy) < 2
            and abs(w.cx - fig.cx) < 3
            and min(w.confidence, cap.confidence) >= 82
            for k, _, w, v, u, cap in readings[1]
        ):
            item = dimensions._candidate(kind, title, fig, val, unit, "value", "ocr", ref=ref)
            if item:
                item["context"] = (
                    "Printed repair detail. Verify location, quantity and whether the work was carried out."
                )
                yield item


def read(source, api):
    """Only single-image, portrait-format report illustrations are eligible."""
    from .recognition import region

    width, height = source.get_size()
    if not 1.26 < height / width < 1.78 or pdf.raw.FPDFPage_CountObjects(source) != 1:
        return
    if not next(source.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE], max_depth=1), None):
        return
    view = region(source, (0, 0, 1000, 1000), 2040)
    bands = list(_bands(view))
    if not bands:
        yield from _grouting(source, api, view)
        return
    if len(bands) > 4:
        return
    for box in bands:
        if unit := _local_note(source, api, box):
            yield from _read_band(source, api, box, *unit)
