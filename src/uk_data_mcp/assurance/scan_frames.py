"""Inspect printed figures on a sheet with a separately recognised issue panel."""

from __future__ import annotations

import re
from contextlib import nullcontext

from PIL import Image, ImageOps

from ..bridge_check import issue_cells, linework, raster
from . import ruled_scans
from .dimensions import MAX_PER_PAGE


def _eligible(page):
    """Keep forms, portrait scans, long scan strips and small pages on the usual path.

    This runs after the worker's stream and decoded image checks. Do not
    rasterise text-only or over-budget pages via the title reader.
    """
    import pypdfium2 as pdf

    w, h = page.get_size()
    if not (590 <= h < w < 100000 and 1.2 < w / h < 1.85):
        return False
    n = pdf.raw.FPDFPage_CountObjects(page)
    # PDFium renders the display orientation. Its page size already
    # includes /Rotate, including CAD pages stored sideways.
    if not 1 <= n <= 135_000:
        return False
    if n > 1000:
        return True
    im = next(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]), None)
    if im is None:
        return False
    wide, high = im.get_px_size()
    return (n == 1 and 1600 <= wide <= 3000 and high >= 1100) or (
        4 <= n <= 90 and wide >= 1000 and (high >= 1000 or wide >= 5000)
    )


def _hit(key, title):
    issue = key == "revision"
    return {
        "method": "ocr",
        "key": key,
        "value": title[key],
        "label": "Revision (ruled cell)" if issue else "Drawing number (ruled cell)",
        "confidence": None,
        "bbox": title["revision_bbox" if issue else "bbox"],
        "review_required": True,
    }


def _figure(item):
    """Carry through the note and positions. Never infer an asset or kind from a line."""
    inline = item["unit_basis"] == "printed_suffix"
    raw = item["printed"]
    if inline and not raw.endswith("m"):
        return
    if not inline and (item.get("unit_note") or {}).get("unit") != "mm":
        return
    return {
        "kind": "unassigned",
        "method": "ocr",
        "label": "Printed figure on leader"
        if item["line_type"] == "leader"
        else "Printed figure between arrows",
        "raw": raw,
        "unit": "mm",
        "printed_unit": "m" if inline and not raw.endswith("mm") else "mm",
        "unit_basis": "value" if inline else "sheet_note",
        **({"unit_note": item["unit_note"]} if not inline else {}),
        "review_required": True,
        **{
            k: item[k]
            for k in ("bbox", "line_bbox", "value_mm", "confidence", "line_type", "rotate_ccw")
        },
    }


def _caption(image, rect, engine, *, threshold):
    """Require full words at the same position at two scales. Never complete a word."""
    from .recognition import PAGE, tess_words

    x, y, r, b = rect
    if not (0 <= x < r <= image.width and 0 <= y < b <= image.height):
        return
    patch = ImageOps.expand(image.crop(rect), 8, 255)
    reads = []
    for factor in (1, 1.24):
        size = tuple(round(d * factor) for d in patch.size)
        words = tess_words(engine, patch.resize(size, Image.Resampling.LANCZOS), PAGE, 7)
        if not 1 <= len(words) <= 8 or min(w.confidence for w in words) < threshold:
            return
        reads.append(" ".join(w.text for w in words))
    if reads[0] == reads[1]:
        return reads[0]


def _detail_caption(image, item, engine):
    """Keep the measurement basis visible, including non-orthogonal deck widths."""
    from .recognition import _turned_box

    turn = item["rotate_ccw"]
    if item["unit_basis"] != "sheet_note":
        return
    leader = item["line_type"] == "leader"
    if (leader and turn != 270) or (not leader and turn):
        return
    if not leader and item["line_bbox"][2] - item["line_bbox"][0] < 135:
        return
    view = image.transpose(Image.Transpose.ROTATE_270) if turn else image

    def px(box):
        box = _turned_box(box, 90) if turn else box
        return [round(v * d / 1000) for v, d in zip(box, view.size * 2, strict=True)]

    x, t, end, b = px(item["bbox"])
    left, top, right, bottom = px(item["line_bbox"])
    cx, height = (x + end) // 2, b - t
    if not 10 <= height <= 48:
        return
    radius = round(height * (1.85 if leader else 9.4))
    if not leader and (abs((left + right) / 2 - cx) > height or right - left < 2 * radius):
        return
    y = (top + bottom) // 2
    box = (cx - radius, y + 3, cx + radius, y + round(height * 1.41))
    caption = _caption(view, box, engine, threshold=90)
    if not caption:
        return
    phrase = caption.upper()
    if leader and phrase in {"SLAB", "SURFACING"}:
        kind, label = "thickness", caption + " thickness"
    elif not leader and re.fullmatch(r"BETWEEN ABUTMENTS? FACES", phrase):
        kind, label = "span", "Span between abutment faces"
    elif not leader and re.fullmatch(r"OVERALL DECK (?:WIDTH|ALONG LINE OF PIERS)", phrase):
        kind, label = "width", "Deck width"
    else:
        return
    item.update(
        kind=kind,
        label=label,
        label_bbox=linework.page_box(view.size, box, turn),
        context=f"Printed caption “{caption}”. Check the endpoints on the original.",
    )


def _section_caption(image, engine, left, right, y):
    """Read a centred section heading on the same drawing panel as an arrow chain."""
    cx, start = round((left + right) * image.width / 2000), round(y * image.height / 1000)
    base = start + 180
    if cx < 270 or cx > image.width - 270 or base >= image.height:
        return
    strip = image.crop(
        (cx - 270, base, cx + 270, min(image.height, start + round(0.4 * image.height)))
    )
    candidates = []
    mask = linework.ink(strip)
    for a, b in ruled_scans.bands(ruled_scans.profile(mask), 3, 1):
        if not 24 < b - a < 64:
            continue
        cols = ruled_scans.bands(ruled_scans.profile(mask.crop((0, a, mask.width, b)), True), 6, 12)
        if not cols or len(cols) > 4:
            continue
        x, z = cols[0][0], cols[-1][1]
        if not (4 < x < z < strip.width - 4 and abs((x + z) / 2 - 270) < 1.7 * (b - a)):
            continue
        if 6 * (b - a) < z - x < 12 * (b - a):
            candidates.append((cx - 270 + x - 3, base + a - 3, cx - 270 + z + 3, base + b + 3))
    if len(candidates) != 1:
        return
    box = candidates[0]
    text = _caption(image, box, engine, threshold=86)
    if text and re.fullmatch(r"SECTION ([A-Z])-\1", text):
        return text, linework.page_box(image.size, box)


def _section_widths(image, engine, figures):
    """Mark *individual* transverse segments, never a whole deck or a clearance.

    Require at least three contiguous, independently read metre figures, a
    centred section caption and no competing dimensions between the two.
    A profile span or an isolated longitudinal section will not qualify.
    """
    if image.width < 4000:
        return
    rows = {}
    for fig in figures:
        if (
            not fig["rotate_ccw"]
            and fig["printed_unit"] == "m"
            and fig["line_type"] == "opposing_arrows"
            and fig["kind"] == "unassigned"
        ):
            rows.setdefault(fig["line_bbox"][1], []).append(fig)
    for y, row in rows.items():
        if not 3 <= len(row) <= 10:
            continue
        row.sort(key=lambda v: v["line_bbox"][0])
        spans = [fig["line_bbox"][::2] for fig in row]
        left, right = spans[0][0], spans[-1][1]
        if (
            not 140 < right - left < 530
            or any(abs(a[1] - b[0]) > 2 for a, b in zip(spans, spans[1:]))
            or any(int(v["value_mm"]) > 30000 for v in row)
        ):
            continue
        match = _section_caption(image, engine, left, right, y)
        if not match:
            continue
        text, box = match
        if any(left < v["bbox"][0] < right and y < v["bbox"][1] < box[1] for v in figures):
            continue
        for fig in row:
            fig.update(
                kind="width",
                label="Section segment width",
                label_bbox=box,
                context=f"{text}. Check the segment and direction. No overall width inferred.",
            )


def inspect(page, api, hits, figures, warnings, *, checked_scan=False):
    """Append only completed independent readings, including on a soft OCR timeout."""
    if checked_scan:
        if not 1.2 < page.width / page.height < 1.85:
            return
        working = nullcontext(page)
    else:
        if not _eligible(page):
            return
        working = raster.render_checked_page(page)
    with working as image:
        title = issue_cells.inspect(image, api, allow_missing_issue=True)
        if not title:
            return
        hits.extend(_hit(key, title) for key in ("drawing_id", "revision") if title.get(key))
        if not title.get("revision"):
            warnings.append("check_missing_issue")
        warnings.append("check_frame_ocr")
        for item in linework.callouts(image, api, 0, warnings, evidence=True):
            if len(figures) == MAX_PER_PAGE:
                warnings.append("check_dimension_limit")
                return
            if result := _figure(item):
                figures.append(result)
        for item in figures[:MAX_PER_PAGE]:
            _detail_caption(image, item, api)
        _section_widths(image, api, figures)
