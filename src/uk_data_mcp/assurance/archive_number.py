"""Find an isolated drawing number under its own heading on a ruled archive sheet.

These sheets often have a number with slash separators, but no issue
column. A suffix remains part of the identifier. Do not infer a revision,
a date, units or construction status from this arrangement.
"""

from __future__ import annotations

import re

from PIL import Image, ImageFilter, ImageOps

from . import ruled_scans as rules
from .drawing import drawing_identifier

_CORNER = (720, 735, 1000, 1000)
_SERIAL = re.compile(r"(?:[0-9]{3,6}/[0-9]{1,3}[A-Z]?|[A-Z]{1,4}/[A-Z][0-9]{2,5}/[0-9]{1,3})")


def _cells(image):
    """Use the rules above and below the cell, including on inset scans."""
    horizontal = rules.rules(image, fraction=0.42, gap=4)
    for t, b in list(zip(horizontal, horizontal[1:]))[::-1][:6]:
        if not 68 <= b - t <= 202:
            continue
        columns = rules.rules(image.crop((0, t + 5, image.width, b - 5)), True, 0.71, gap=4)
        if len(columns) > 20:
            continue
        for x, z in zip(columns, columns[1:]):
            if not (
                x > image.width * 0.25
                and 1.55 * (b - t) < z - x < 4.25 * (b - t)
                and 225 < z - x < 473
            ):
                continue
            cell = image.crop((x + 9, t + 9, z - 9, b - 9))
            ink = cell.point(lambda n: 255 if n < 156 else 0)
            rows = [(a, r) for a, r in rules.bands(rules.profile(ink), 9, 1) if r - a >= 6]
            if len(rows) != 2:
                continue
            (a, r), (u, v) = rows
            if not (
                7 <= r - a < 23 and 1.24 * (r - a) < v - u < 3.5 * (r - a) and 13 <= v - u <= 45
            ):
                continue
            glyphs = rules.bands(rules.profile(ink.crop((0, u, ink.width, v)), True), 32)
            if not 4 <= len(glyphs) <= 15:
                continue
            if abs(glyphs[0][0] + glyphs[-1][1] - cell.width) > 0.22 * cell.width:
                continue
            yield x + 9, t + 9, cell, rows, glyphs


def _reads(cell, rect, api, sizes, mode=7):
    from .recognition import PAGE, tess_words

    x, t, b, z = rect
    part = cell.crop((x, t - 2, b, z + 2))
    for sx, sy, pad in sizes:
        patch = part.resize(
            (round(part.width * sx), round(part.height * sy)), Image.Resampling.LANCZOS
        )
        words = tess_words(api, ImageOps.expand(patch, pad, 255), PAGE, mode)
        if words:
            value = "".join(w.text for w in words)
            if value.isascii():
                yield value.upper(), min(w.confidence for w in words)


def _serial(readings, tail):
    """The last group must agree separately. Repeated OCR can misread B as 8."""
    valid = [(s, q) for s, q in readings if _SERIAL.fullmatch(s)]
    if len(valid) < 2 or len({s for s, _ in valid}) != 1:
        return
    value = valid[0][0]
    # The last connected group may contain two touching characters.
    endings = {s for s, q in tail if q >= 72 and re.fullmatch(r"[A-Z0-9]{1,2}", s)}
    if len(endings) != 1 or not value.endswith(next(iter(endings))):
        return
    if sum(q >= 66 for _, q in valid) < 2 or max(q for _, q in valid) < 78:
        return
    if not drawing_identifier(value):
        return
    return value


def _bridge_caption(source, api, number):
    """The bridge caption must independently identify the same asset number."""
    from .recognition import region, tess_words
    from .title_block import lines

    bounds = (280, 777, 838, 890)
    words = tess_words(api, region(source, bounds, 4050), bounds)
    ids = [
        c.text
        for line in lines(words)
        for a, b, c in zip(line, line[1:], line[2:])
        if a.token == "BRIDGE"
        and b.token in {"NO", "NUMBER"}
        and c.text.isdigit()
        and min(a.confidence, b.confidence, c.confidence) >= 75
    ]
    return ids == [number]


def _duplicate_header(source, api, code):
    """Check the full folio number above the border on a separately labelled row."""
    from .recognition import PAGE, region, tess_words
    from .title_block import join

    bounds = (555, 10, 739, 95)
    confirmed = 0
    labelled = False
    for edge in (5180, 4920, 3980):
        sheet = region(source, bounds, edge)
        heading = tess_words(api, sheet, bounds)
        labelled |= any(
            w.token in {"DRG", "DWG", "DRAWING"}
            and w.cy < 47
            and any(
                n.token in {"NO", "NUMBER", "NZ", "NE"}
                and n.confidence >= 50
                and abs(w.cy - n.cy) < 5
                and 0 < n.left - w.right < 37
                for n in heading
            )
            for w in heading
        )
        ink = sheet.point(lambda v: 255 if v < 160 else 0)
        rows = [(a, b) for a, b in rules.bands(rules.profile(ink), 4, 6) if b - a > edge * 0.004]
        if len(rows) != 2:
            continue
        t, b = rows[1]
        strip = ink.crop((0, t, sheet.width, b))
        runs = rules.bands(rules.profile(strip, True), 10, round(edge * 0.005))
        spans = [(x, z) for x, z in runs if z - x > 0.025 * edge]
        if len(spans) != 1:
            continue
        x, z = spans[0]
        if min(x, sheet.width - z, sheet.height - b) < 10:
            continue
        patch = sheet.crop((x - 8, t - 5, z + 5, b + 5))
        matches = False
        for scale in (1, 1.25, 0.9):
            line = patch.resize((patch.width, round(scale * patch.height)))
            ws = tess_words(api, ImageOps.expand(line, 14, 255), PAGE, 7)
            if not ws:
                continue
            result = join(ws, "")
            value = result.text.upper().rstrip(".,")
            if value == code:
                matches |= result.confidence >= 52
            elif _SERIAL.fullmatch(value) and result.confidence >= 50:
                return False
        confirmed += int(matches)
        if labelled and confirmed >= 2:
            return True
    return False


def _bridge_duplicate(source, api, cell, rows, glyphs):
    """Check the code twice and the bridge number a third time for a filled-in prefix.

    A degraded B can look like 8. Never translate either glyph or infer
    letters from the caption. The complete printed and handwritten codes
    must match and the caption must independently confirm the numeric part.
    """
    from .recognition import PAGE, tess_words
    from .title_block import join

    u, v = rows[1]
    first, last = glyphs[0][0], glyphs[-1][1]
    body = cell.crop((first - 1, u - 1, last + 1, v + 1))
    patch = body.resize((body.width * 3, body.height * 3), Image.Resampling.LANCZOS)
    patch = patch.filter(ImageFilter.MaxFilter(3))
    ws = tess_words(api, ImageOps.expand(patch, 16, 255), PAGE, 7)
    if not ws or join(ws, "").confidence < 60:
        return
    value = join(ws, "").text.upper()
    code = re.fullmatch(r"[A-Z]{2,4}/B([0-9]{2,5})/([0-9])", value)
    if not code or len(value) != len(glyphs):
        return
    tail = _reads(
        cell, (glyphs[-1][0] - 1, u, last + 1, v), api, ((1.9, 2.4, 12), (2.5, 3.2, 12)), 10
    )
    if [s for s, q in tail if q >= 72] != [code[2], code[2]]:
        return
    if _bridge_caption(source, api, code[1]) and _duplicate_header(source, api, value):
        return value


def read(source, api, issues):
    from .recognition import region

    width, height = source.size if isinstance(source, Image.Image) else source.get_size()
    if not 1.24 < width / height < 1.82:
        return
    image = region(source, _CORNER, 4500)
    cells = list(_cells(image))
    if len(cells) != 1:
        return
    x, y, cell, rows, glyphs = cells[0]
    (a, r), (u, v) = rows
    heading = list(
        _reads(
            cell,
            (0, a, cell.width, r),
            api,
            ((1, 1, 20), (1.05, 1.33, 20), (1.35, 2.4, 20), (1.75, 2.6, 20), (1.05, 1.05, 12)),
        )
    )
    good = [q for s, q in heading if s == "DRAWINGNUMBER"]
    clear = len(good) >= 2 and max(good) >= 65
    if not clear and not any(
        re.fullmatch(r"[A-Z]{2}AWI[A-Z]{2,3}[A-Z]UM[A-Z]ER", s) for s, _ in heading
    ):
        return
    first = glyphs[0][0]
    last, end = glyphs[-1]
    sizes = ((2, 2, 12), (1.9, 2.4, 12), (2.5, 3.2, 12))
    body = list(_reads(cell, (first - 1, u, end + 1, v), api, sizes))
    body.extend(_reads(cell, (0, u, cell.width, v), api, ((1.05, 1.05, 12), (1.45, 1.45, 12))))
    tail = list(_reads(cell, (last - 1, u, end + 1, v), api, sizes, 10))
    code = _serial(body, tail) if clear else None
    if not code and not clear:
        code = _bridge_duplicate(source, api, cell, rows, glyphs)
        if code:
            issues.append("check_archive_number")
        else:
            return
    if not code:
        issues.append("check_archive_number")
        return
    rect = rules.Panel(image, _CORNER, None).box((x + first, y + u, x + end, y + v))
    issues.append("check_missing_issue")
    return {
        "key": "drawing_id",
        "value": code,
        "method": "ocr",
        "confidence": None,
        "label": "Drawing number (separate cell)",
        "bbox": list(map(round, rect)),
        "review_required": True,
    }
