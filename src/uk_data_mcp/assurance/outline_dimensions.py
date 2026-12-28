"""Bounded checks on sideways, outline-only detail drawings.

Only outlined detail sheets with a ruled issue panel, a repeated general
unit and a path sequence of a shaft followed by two opposing triangles
are eligible. Never scale the line or infer the item from its length.
"""

from __future__ import annotations

import re
from ctypes import byref, c_float, c_int

import pypdfium2 as pdf
from PIL import ImageOps

from .dimension_lines import _match, _shape
from .title_block import Word, bbox, hit, join

raw = pdf.raw
_SERIAL = re.compile(r"(?:\d{5,8}/\d{2,4}/\d{2,4}|\d{5,8}-[A-Za-z]{2,4}-\d{2,4})")


def _rotate(rect, bounds, rotation):
    from .recognition import transform

    x, y, r, b = transform(rect, bounds, rotation)
    return y, 1000 - r, b, 1000 - x


def _shaft(obj, n, bounds, rotation):
    fill, stroke = c_int(), c_int()
    if not raw.FPDFPath_GetDrawMode(obj, byref(fill), byref(stroke)):
        return
    if fill.value or not stroke.value:
        return
    points = []
    matrix = obj.get_matrix()
    for i in (n - 2, n - 1):
        p = raw.FPDFPath_GetPathSegment(obj, i)
        if not p or raw.FPDFPathSegment_GetType(p) != (
            raw.FPDF_SEGMENT_LINETO if i % 2 else raw.FPDF_SEGMENT_MOVETO
        ):
            return
        a, b = c_float(), c_float()
        if not raw.FPDFPathSegment_GetPoint(p, byref(a), byref(b)):
            return
        x, y = matrix.on_point(a.value, b.value)
        u, v, _, _ = _rotate((x, y, x, y), bounds, rotation)
        if not (0 <= u <= 1000 and 0 <= v <= 1000):
            return
        points.append((u, v))
    return points


def _lines(page):
    """Only direct, consecutive page objects with coincident line and arrow bases."""
    frame, rot = page.get_bbox(), page.get_rotation()
    w, h = page.get_size()
    previous = []
    tried = 0
    for i in range(min(raw.FPDFPage_CountObjects(page), 30000)):
        ptr = raw.FPDFPage_GetObject(page, i)
        if not ptr or raw.FPDFPageObj_GetType(ptr) != raw.FPDF_PAGEOBJ_PATH:
            previous.clear()
            continue
        previous = [*previous[-2:], (ptr, raw.FPDFPath_CountSegments(ptr))]
        if len(previous) != 3 or previous[0][1] not in {2, 4, 6, 8, 10}:
            continue
        if previous[1][1] != 3 or previous[2][1] != 3:
            continue
        tried += 1
        if tried > 420:
            return
        paths = [pdf.PdfObject(pt, page=page, pdf=page.pdf) for pt, _ in previous]
        shaft = _shaft(paths[0], previous[0][1], frame, rot)
        if not shaft or abs(shaft[0][1] - shaft[1][1]) > 0.17:
            continue
        heads = [_shape(p, 3, frame, rot, _rotate) for p in paths[1:]]
        result = _match([shaft], heads, w / h)
        if not result:
            continue
        a, b, y, _ = result
        size = min(x for x, _ in shaft) - a
        if 1.75 < size < 6 and 6 * size < b - a < 400 and 38 < y < 954 and 18 < a and b < 982:
            yield a, b, y, size


def _headers(page, api):
    from .recognition import _upright, tess_words

    box = (797, 895, 998, 995)
    words = tess_words(api, _upright(page, box, 4600, 90), box)
    group = []
    for key in ("STATUS", "DRAWING", "NUMBER", "REV"):
        items = [w for w in words if w.token == key and w.cy > 925 and w.confidence >= 80]
        if len(items) != 1:
            return
        group.append(items[0])
    state, drawing, number, rev = group
    if not (
        state.cx < drawing.cx < number.cx < rev.cx
        and 80 < rev.cx - drawing.cx < 110
        and 11 < number.cx - drawing.cx < 20
        and 14 < drawing.cx - state.cx < 25
        and rev.cx < 983
        and max(abs(t.cy - state.cy) for t in group) < 1.6
    ):
        return
    y = round(state.cy)
    if y + 20 >= 1000:
        return
    return (
        (round(drawing.cx) - 3, y + 4, round(rev.cx) - 8, y + 19),
        (round(rev.cx) - 2, y + 4, round(rev.cx) + 10, y + 19),
    )


def _value(page, api, rect, pattern):
    from .recognition import _upright, tess_words

    reads = []
    for size in (8100, 6800, 9200, 7100, 10400, 11300):
        view = _upright(page, rect, size, 90)
        bounds = view.point(lambda i: 255 if i < 145 else 0).getbbox()
        if not bounds:
            return
        img = ImageOps.expand(view.crop(bounds), 10, 255)
        values = tess_words(api, img, rect, 7)
        if not 1 <= len(values) <= 2:
            continue
        if len(values) == 2 and not -2 < values[1].left - values[0].right < 2.2:
            continue
        value = join(values, "")
        if pattern.fullmatch(value.text):
            reads.append(value)
    if (
        len(reads) >= 3
        and len({v.text for v in reads}) == 1
        and sum(v.confidence >= 80 for v in reads) >= 2
    ):
        return Word(reads[0].text, *rect, max(v.confidence for v in reads))


def _title(page, api):
    from .recognition import _turned_box

    headers = _headers(page, api)
    if not headers:
        return []
    result = []
    for key, rect, pattern, name in [
        ("drawing_id", headers[0], _SERIAL, "Drawing number"),
        ("revision", headers[1], re.compile("[A-HJ-NP-Z]"), "Revision"),
    ]:
        found = _value(page, api, rect, pattern)
        if not found:
            break
        result.append(
            dict(
                hit(key, found, name + " (sideways detail)", "ocr"),
                bbox=_turned_box(bbox(found), 90),
                rotate_ccw=90,
            )
        )
    return result


def _unit(page, api):
    """Require a complete repeat, including IN, on one or two short lines."""
    from .recognition import _turned_box, _upright, tess_words

    box = (810, 28, 995, 248)
    words = tess_words(api, _upright(page, box, 6050, 90), box)
    for term in [w for w in words if w.token == "DIMENSIONS"][:6]:
        if not 3 <= term.height < 16:
            continue
        h = term.height
        group = [
            w for w in words if term.cx - 7 * h < w.cx < 995 and abs(w.cy - term.cy) < h * 0.54
        ]
        group.sort(key=lambda v: v.cx)
        pos = group.index(term)
        if pos == 0 or [v.token for v in group[pos - 1 : pos + 3]] != [
            "ALL",
            "DIMENSIONS",
            "ARE",
            "IN",
        ]:
            continue
        unit = next(
            (
                w
                for w in words
                if w.token == "MILLIMETRES"
                and -0.5 * h < w.cy - term.cy < 2.2 * h
                and abs(w.cx - term.cx) < 12 * h
            ),
            None,
        )
        if not unit:
            continue
        seq = [*group[pos - 1 : pos + 3], unit]
        suffix = [
            w
            for w in words
            if w.token == "UNO"
            and abs(w.cy - unit.cy) < h * 0.5
            and 0 < w.left - unit.right < h * 0.8
        ]
        if suffix:
            seq.extend(suffix[:1])
        bounds = bbox(join(seq))
        a, t, b, bot = bounds
        rect = (a - 2, t - 2, b + 2, bot + 2)
        verified = []
        for size in (5200, 6800, 7200, 9000):
            values = tess_words(api, _upright(page, rect, size, 90), rect, 6)
            clean = [v.token for v in values if v.token]
            if clean == [w.token for w in seq]:
                verified.append([w.confidence for w in values if w.token])
        if len(verified) >= 2 and min(max(v) for v in zip(*verified, strict=True)) >= 65:
            return {
                "method": "ocr",
                "confidence": max(min(v) for v in verified),
                "unit": "mm",
                "raw": join(seq).text,
                "bbox": _turned_box(bounds, 90),
            }


def _bounds(mask):
    """Isolate the central row. Reject boxes that may crop off the first or last digit."""
    w, h = mask.size
    bounds = mask.getbbox()
    if (
        bounds
        and 0 < bounds[1]
        and bounds[3] < h
        and abs(bounds[0] + bounds[2] - w) < 0.18 * w
        and bounds[2] - bounds[0] < w * 0.94
    ):
        return bounds
    # Look up from the known shaft. An item of linework touching the
    # top or either end must be separated by a clear strip of paper.
    low = round(w * 0.32)
    high = w - low
    rows = mask.crop((low, 0, high, h)).resize((1, h), resample=4).tobytes()
    bot = next((i + 1 for i in range(h - 1, -1, -1) if rows[i]), 0)
    t = next((i + 1 for i in range(bot - 1, -1, -1) if not rows[i]), 0)
    if not t or bot - t < h * 0.33:
        return
    cols = mask.crop((0, t, w, bot)).resize((w, 1), resample=4).tobytes()
    gap = max(2, round(0.65 * (bot - t)))
    limit = b"\x00" * gap
    x = cols.rfind(limit, 0, w // 2)
    r = cols.find(limit, w // 2)
    left = x + gap if x >= 0 else 0
    right = r if r >= 0 else w
    if left >= right:
        return
    section = mask.crop((left, t, right, bot)).getbbox()
    if not section:
        return
    return (left + section[0], t, left + section[2], bot)


def _figure(page, api, rule, note):
    from ..bridge_check.linework import punctuation
    from .recognition import _turned_box, _upright, tess_words

    a, b, y, size = rule
    mid = (a + b) / 2
    half = min((b - a) / 2 - 1.3 * size, 4.5 * size)
    rect = (mid - half, y - 3.2 * size, mid + half, y - 0.43 * size)
    reads = []
    boxes = []
    for edge in (8200, 10500, 12400):
        image = _upright(page, rect, edge, 90)
        mark = image.point(lambda v: 255 if v < 155 else 0)
        bounds = _bounds(mark)
        if not bounds:
            return
        w, h = image.size
        x, t, r, bot = bounds
        if abs((x + r) - w) > w * 0.18 or r - x > w * 0.94 or t < 1 or bot >= h:
            return
        if not 0.33 * h < bot - t < 0.84 * h:
            return
        img = ImageOps.expand(image.crop(bounds), 10, 255)
        pieces = tess_words(api, img, (0, 0, *img.size), 7)
        if not pieces:
            return
        caption = join(pieces)
        m = re.fullmatch(r"([1-9]\d{1,4})( NOM[.]?)?", caption.text)
        if not m:
            return
        if not m[2] and not punctuation(image, bounds, m[1]):
            return
        if m[2]:
            digits = pieces[0]
            if not punctuation(
                img,
                tuple(round(v) for v in (digits.left, digits.top, digits.right, digits.bottom)),
                m[1],
            ):
                return
        reads.append((m[1], bool(m[2]), caption))
        boxes.append(
            [
                round(z + v / extent * (e - z))
                for (z, e), v, extent in zip(
                    [(rect[0], rect[2]), (rect[1], rect[3])] * 2, bounds, [w, h, w, h], strict=True
                )
            ]
        )
    if (
        len({v[:2] for v in reads}) != 1
        or min(v[2].confidence for v in reads) < 70
        or sum(v[2].confidence >= 85 for v in reads) < 2
    ):
        return
    val, nominal, caption = reads[0]
    return {
        "kind": "unassigned",
        "method": "ocr",
        "label": ("Nominal spacing" if nominal else "Figure between arrows"),
        "raw": caption.text,
        "unit": "mm",
        "value_mm": val,
        "unit_basis": "sheet_note",
        "printed_unit": "mm",
        "unit_note": note,
        "review_required": True,
        "line_bbox": _turned_box([round(a), round(y) - 1, round(b), round(y) + 1], 90),
        "rotate_ccw": 90,
        "line_type": "opposing_arrows",
        "bbox": _turned_box(boxes[1], 90),
        "confidence": min(v[2].confidence for v in reads),
        "context": "Check the original detail, qualifications and any changes on site.",
    }


def inspect(page, api, hits, figures, notes):
    from .dimensions import MAX_PER_PAGE

    w, h = page.get_size()
    if not 1.27 < h / w < 1.65 or not 1200 <= raw.FPDFPage_CountObjects(page) <= 30000:
        return
    rules = list(_lines(page))
    if not 3 <= len(rules) <= 70:
        return
    title = _title(page, api)
    if not title:
        return
    hits.extend(title)
    notes.append("check_frame_ocr")
    unit = _unit(page, api)
    if not unit:
        return
    for rule in sorted(rules, key=lambda line: line[0] - line[1]):
        if len(figures) >= MAX_PER_PAGE:
            notes.append("check_dimension_limit")
            return
        fig = _figure(page, api, rule, unit)
        if fig and not any(
            max(abs(a - b) for a, b in zip(v["bbox"], fig["bbox"])) < 3 for v in figures
        ):
            figures.append(fig)
