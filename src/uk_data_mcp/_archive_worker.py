"""One optional archive pass. Return literal review leads only."""

from __future__ import annotations

import ctypes
import json
import logging
import math
import re
import sys
import time
from contextlib import closing

from .assurance import _pdf_worker as limits
from .assurance.drawing import MAX_PDF
from .bridge_check import raster

# The PDF text order can be "Drawing No. Plotted: <date> <number>".
# Locate a candidate against the label geometrically, never by file order.
_LABEL = "This Drawing is saved on ProjectWise as Drawing No."
_NUMBER = re.compile(r"(?<![\w./-])[A-Z0-9]{2,15}(?:-[A-Z0-9]{1,8}){3,8}-\d{4,8}(?![\w./-])")


def _locate(page, layer, text):
    import pypdfium2 as pdf

    from .assurance.recognition import transform

    bounds = page.get_bbox()
    with closing(layer.search(text, match_case=True)) as search:
        for _ in range(8):
            hit = search.get_next()
            if not hit:
                return
            start, count = hit
            if count != len(text) or layer.get_text_range(start, count) != text:
                continue
            boxes = [layer.get_charbox(i) for i in range(start, start + count)]
            x, y, r, top = zip(*boxes, strict=True)
            box = transform((min(x), min(y), max(r), max(top)), bounds, 0)
            a, b, c, d = box
            if not (0 <= a < c <= 1000 and 940 <= b < d <= 1000 and 1 <= d - b <= 16):
                continue
            # Decline invisible OCR layers and light or translucent text.
            # A later object can still cover a glyph. Inspect the printed footer.
            for i, char in enumerate(text, start):
                if char == " ":
                    continue
                item = layer.get_textobj(i)
                if not item or pdf.raw.FPDFTextObj_GetTextRenderMode(item) != 0:
                    break
                rgb = [ctypes.c_uint() for _ in range(4)]
                if not pdf.raw.FPDFText_GetFillColor(layer, i, *rgb):
                    break
                if rgb[3].value != 255 or max(v.value for v in rgb[:3]) > 130:
                    break
            else:
                yield box


def _footer(page, layer):
    if page.get_rotation() or not 1 <= layer.count_chars() <= limits.MAX_CHARS:
        return
    left, bottom, r, top = page.get_bbox()
    text = layer.get_text_bounded(left, bottom, r, bottom + 0.06 * (top - bottom))
    if len(text) > 4096 or text.count(_LABEL) != 1:
        return
    # Some exporters concatenate the number with the label's final stop.
    # Insert a boundary after this exact label only. The positions of the
    # unchanged, printed glyphs below still have to agree.
    numbers = _NUMBER.findall(text.replace(_LABEL, _LABEL + " "))
    if len(numbers) != 1 or not any("A" <= v <= "Z" for v in numbers[0]):
        return
    value = numbers[0]
    labels = list(_locate(page, layer, _LABEL))
    numbers = list(_locate(page, layer, value))
    if len(labels) != 1 or len(numbers) != 1:
        return
    _, t, end, z = labels[0]
    x, y, right, b = numbers[0]
    h = z - t
    if not (0 <= x - end <= h and abs(y + b - t - z) <= h * 0.6 and 0.5 * h < b - y < 1.5 * h):
        return
    return {
        "page": 1,
        "source_text": value,
        "bbox": [math.floor(x), math.floor(y), math.ceil(right), math.ceil(b)],
        "method": "pdf_footer",
    }


def _text_checks(page, layer, issues, reader, result):
    """Check printed text and small notices without allocating an unchecked raster."""
    import pypdfium2 as pdf

    from . import _archive_wording, _report_insets

    count = layer.count_chars()
    objects = pdf.raw.FPDFPage_CountObjects(page)
    if not count:
        return
    if result is not None:
        if found := _archive_wording.locate(page, layer, issues):
            result["wording"] = found
            if "check_render_limit" not in issues:
                try:
                    limits._large_image(page)
                except limits.RasterLimit:
                    issues.extend(("check_render_limit", "archive_image_skipped"))
            issues.append("no_full_scan")
            return
    if "check_render_limit" in issues:
        return
    if objects > 60_000 and count >= 150:
        issues.append("no_full_scan")
        return
    try:
        full = limits._large_image(page)[1]
    except limits.RasterLimit:
        # Text was already checked. Preserve the failure of the image search,
        # including when only an invisible OCR layer was present.
        issues.extend(("check_render_limit", "archive_image_skipped"))
        return
    if full:
        return
    if reader is not None and result is not None:
        if 150 <= count <= 18_000 and 1 <= objects <= 60_000:
            if found := _archive_wording.notice(page, reader, issues):
                result["wording"] = found
                issues.append("no_full_scan")
                return
        if objects <= 12_000:
            _report_insets.inspect(page, layer, reader, result)
    if count >= 150 or (result and (result.get("inset") or result.get("number"))):
        issues.append("no_full_scan")


def _pdf(data, issues, *, reader=None, result=None):
    import pypdfium2 as pdf

    # Text only. Avoid rasterising dense CAD sheets for file references.
    try:
        kind, _ = raster._preflight(data, issues)
    except limits.RasterLimit as exc:
        # A path-heavy page can be eligible for text review in the main
        # reader, yet ineligible to render. Require its strict text checks.
        if str(exc) != "Dense drawing":
            raise
        checked = limits._strict(data)
        if len(checked.get("pages", [])) != 1 or checked.get("dense") != [0]:
            raise
        issues.append("check_render_limit")
        kind = "text"
    with pdf.PdfDocument(data) as document:
        if len(document) != 1 or pdf.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
            raise limits.RasterLimit("Page count")
        with closing(document[0]) as page:
            w, h = page.get_size()
            if not 1 < min(w, h) <= max(w, h) < 100000 or not 0.25 < w / h < 4:
                raise limits.RasterLimit("Geometry")
            with closing(page.get_textpage()) as layer:
                hit = _footer(page, layer)
                if hit or kind not in {"text", "ordinary"}:
                    return hit
                if kind == "ordinary" and result is not None and not layer.count_chars():
                    from . import _report_insets

                    if _report_insets.inspect_plotted_title(data, page, reader, result):
                        return
                _text_checks(page, layer, issues, reader, result)


def _stamp(image, api):
    from PIL import Image

    from . import _short_stamp
    from .assurance import microfilm, recognition

    if not 1.05 <= image.width / image.height <= 1.85 or image.width < 3100:
        return
    hit = microfilm.stamp(image, api)
    if not hit and image.width > 5000:
        if recognition._time_left(api.started) < 3:
            raise recognition._TimeLimit("Incomplete stamp search")
        # Thinner frame strokes can disappear during the baseline search.
        # A second resampling changes the pixel grid without changing the
        # aspect ratio or relaxing any frame, wording or vote requirements.
        with image.resize(
            (5000, round(5000 * image.height / image.width)), Image.Resampling.LANCZOS
        ) as reduced:
            hit = microfilm.stamp(reduced, api)
    if not hit:
        if recognition._time_left(api.started) < 1.5:
            raise recognition._TimeLimit("Incomplete rectangular stamp search")
        hit = _short_stamp.find(image, api)
    if hit:
        return {
            "page": 1,
            "source_text": hit["source_text"],
            "bbox": hit["bbox"],
            "method": "framed_ocr",
        }


def run(data, started):
    from .assurance import recognition as ocr

    issues = []
    result = {"footer": None, "stamp": None, "issues": issues}
    reader = ocr.Reader(started=started)
    try:
        if data.startswith(b"%PDF-"):
            result["footer"] = _pdf(data, issues, reader=reader, result=result)
            if reader.version:
                result["engine"] = reader.version
            if result["footer"] or "check_render_limit" in issues or "no_full_scan" in issues:
                if not result["stamp"]:
                    issues.append("stamp_not_checked")
                return result
        else:
            issues.append("no_pdf_footer")
        try:
            api = reader.engine()
        except (RuntimeError, ImportError, OSError):
            issues.append("ocr_unavailable")
            return result
        result["engine"] = reader.version
        with raster.render(data, issues) as image:
            result["stamp"] = _stamp(image, api)
    except ocr._TimeLimit:
        issues.append("ocr_time_limit")
    except ocr._DenseArea:
        issues.append("stamp_search_limit")
    except limits.RasterLimit:
        return {"problem": "check_render_limit"}
    return result


def main():
    started = (time.monotonic(), 0.0)
    limits._limits()
    logging.disable(logging.CRITICAL)
    try:
        data = sys.stdin.buffer.read(MAX_PDF + 1)
        if not 0 < len(data) <= MAX_PDF:
            raise ValueError
        result = run(data, started)
    except Exception:
        result = {"problem": "unreadable_document"}
    sys.stdout.buffer.write(json.dumps(result, allow_nan=False).encode("ascii"))


if __name__ == "__main__":
    main()
