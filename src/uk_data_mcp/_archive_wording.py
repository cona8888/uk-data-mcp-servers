"""Locate record wording on mixed text and image drawings for visual review.

A native label in a title or status panel can look just like a stamp. Return
its location as a text lead, separate from OCR of a standalone framed stamp.
Never read raw pixels out of an embedded object. Use the displayed page.
"""

from __future__ import annotations

import ctypes
import math
import re

from .assurance import recognition as ocr
from .assurance import title_block as tb

_PHRASE = re.compile(r"(?<!\w)AS[ ‐‑–-](?:BUILT|CONSTRUCTED)(?!\w)", re.I | re.ASCII)


def _visible(page, layer, match):
    """Check the PDF paint instructions. A later overprint can still obscure a label."""
    import pypdfium2 as pdf

    boxes = []
    for i in range(*match.span()):
        if match.string[i] == " ":
            continue
        obj = layer.get_textobj(i)
        if not obj or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) != 0:
            return
        colour = [ctypes.c_uint() for _ in range(4)]
        if not pdf.raw.FPDFText_GetFillColor(layer, i, *colour):
            return
        r, g, b, a = (c.value for c in colour)
        if a != 255 or (r + g + b) / 3 > 150:
            return
        angle = pdf.raw.FPDFText_GetCharAngle(layer, i)
        if (
            not math.isfinite(angle)
            or abs(math.remainder(math.degrees(angle) + page.get_rotation(), 360)) > 2
        ):
            return
        boxes.append(layer.get_charbox(i))
    x, y, u, z = zip(*boxes, strict=True)
    values = ocr.transform((min(x), min(y), max(u), max(z)), page.get_bbox(), page.get_rotation())
    w = tb.Word(match[0], *values)
    if 0 < w.left < w.right < 1000 and 0 < w.top < w.bottom < 1000 and 4 <= w.height <= 44:
        return w


def locate(page, layer, issues):
    """Require visible glyphs at the same place as a contextual reading."""
    import pypdfium2 as pdf

    count = layer.count_chars()
    if not 8 <= count <= 18_000:
        return
    raw = "".join(chr(pdf.raw.FPDFText_GetUnicode(layer, i)) for i in range(count))
    matches = list(_PHRASE.finditer(raw))
    if not 1 <= len(matches) <= 16:
        return
    painted = [value for m in matches if (value := _visible(page, layer, m))]
    if not painted:
        return
    chars, ratio = ocr._glyphs(page)
    words = tb.words_from_glyphs(chars, ratio)
    warnings = tb.status_warnings(words)
    hits = ocr._safe_stamps(tb.status_hits(words, tb.anchors(words)[2], "layout"), warnings)
    choices = []
    for word in painted:
        nearby = [
            v
            for v in hits
            if v.get("label") in ("As-built stamp", "Qualified as-built mark")
            and v["bbox"][0] <= word.cx <= v["bbox"][2]
            and v["bbox"][1] <= word.cy <= v["bbox"][3]
            and re.sub("[^A-Z]", "", v["source_text"].upper()) == word.token
        ]
        if len(nearby) != 1:
            continue
        qualified = bool(nearby[0].get("record_note"))
        if word.height < 6.5 and not qualified:
            continue
        choices.append((word, qualified))
    if len(choices) == 1:
        selected, qualified = choices[0]
        if qualified:
            issues.append("check_record_basis")
        issues.extend(warnings)
        return {
            "page": 1,
            "source_text": selected.text,
            "bbox": tb.bbox(selected),
            "method": "pdf_wording",
        }


def _notice(page, rect, api):
    """A small pasted image may combine a large heading with a survey disclaimer."""
    x, y, r, b = rect
    w, h = r - x, b - y
    seen = []
    for edge, pad in ((4150, 0.06), (5500, 0.10)):
        heading = x + w * pad, y + h * 0.05, r - w * pad, y + h * 0.33
        with ocr.region(page, heading, edge) as region:
            line = ocr.tess_words(api, region, heading, 7)
        if [word.text for word in line] != ["AS", "BUILT"] or min(v.confidence for v in line) < 86:
            return
        a, m = line
        if not (
            a.right < m.left
            and abs(a.cy - m.cy) < 0.05 * h
            and 0.55 < a.height / max(m.height, 1) < 1.6
        ):
            return
        title = tb.join(line, " ")
        if not (
            x + 0.08 * w <= title.left < title.right <= r - 0.08 * w
            and 0.11 * h < title.height < 0.28 * h
        ):
            return
        seen.append(title)
    first, second = seen
    if abs(first.cx - second.cx) + abs(first.cy - second.cy) > 3:
        return
    with ocr.region(page, rect, 5250) as image:
        words = ocr.tess_words(api, image, rect, 6)
    body = [v.token for v in words if v.top > first.bottom and v.confidence >= 70]
    if len(body) < 12 or not {"DRAWING", "SITE", "SURVEY", "CONTRACTOR", "NOT"} <= set(body):
        return
    return {
        "page": 1,
        "method": "notice_ocr",
        "source_text": "AS BUILT",
        "bbox": tb.bbox(first),
        "note_bbox": list(rect),
    }


def notice(page, reader, issues):
    """Run only on an eligible page after the complete raster budget check."""
    import pypdfium2 as pdf

    areas = []
    for item in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        if item.container is not None or min(item.get_px_size()) < 480:
            continue
        rect = tuple(
            round(v) for v in ocr.transform(item.get_bounds(), page.get_bbox(), page.get_rotation())
        )
        x, y, r, b = rect
        if 0 < x < r < 1000 and 0 < y < b < 1000 and 75 < r - x < 175 and 58 < b - y < 145:
            areas.append(rect)
    if len(areas) != 1:
        return
    try:
        hit = _notice(page, areas[0], reader.engine())
    except (ImportError, RuntimeError, OSError):
        issues.append("ocr_unavailable")
        return
    if hit:
        issues.append("check_record_basis")
        return hit
