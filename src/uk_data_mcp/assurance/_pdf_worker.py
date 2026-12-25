"""Short-lived document reader. Bounded local bytes only, no shared recognition state."""

from __future__ import annotations

import base64
import io
import json
import logging
import sys
from contextlib import closing

MAX_PAGES = 12
MAX_CHARS = 160_000
MAX_PATH_STEPS = 150_000


def _limits():
    # The parent also enforces a wall-clock timeout on every platform.
    try:
        import resource

        for key, limit in ((resource.RLIMIT_AS, 512 * 1024**2), (resource.RLIMIT_CPU, 15)):
            _, hard = resource.getrlimit(key)
            cap = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
            resource.setrlimit(key, (cap, hard))
    except (ImportError, AttributeError, ValueError, OSError):
        pass


def _tiff(data, reader, show):
    from PIL import Image

    from .recognition import MAX_PIXELS

    with Image.open(io.BytesIO(data), formats=("TIFF",)) as image:
        if getattr(image, "is_animated", False):
            return {"problem": "tiff_single_page_required"}
        w, h = image.size
        if (
            w * h > MAX_PIXELS
            or max(w, h) > 24000
            or not 0.2 <= w / h <= 5
            or image.mode not in ("1", "L", "RGB")
        ):
            return {"problem": "tiff_raster_limit"}
        # A TIFF is image evidence only. Never interpret metadata as trusted fields.
        image.load()
        record = reader.examine(image, allow_ocr=True, show=show)
    return {"pages": [""], "regions": [record], "format": "TIFF", "problem": "image_only"}


def _strict(data):
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted:
        return {"problem": "encrypted_pdf"}
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        return {"problem": "page_limit_or_empty"}
    pages = []
    dense = []
    size = 0
    for page in reader.pages:
        try:
            # Outlined lettering and CAD linework can generate millions of
            # operands with no additional text. Keep the strict document
            # checks, skip the costly second traversal and withhold *all*
            # form fields from such pages. Only boxed review leads remain.
            content = page.get_contents()
            if content is not None:
                stream = content.get_data()
                too_many_paths = stream.count(b" l") + stream.count(b" m") > MAX_PATH_STEPS
                del stream, content
                if too_many_paths:
                    dense.append(len(pages))
                    pages.append(None)
                    continue
            text = page.extract_text()
        except Exception:
            pages.append(None)
            continue
        size += len(text)
        if size > MAX_CHARS:
            return {"problem": "text_limit"}
        pages.append(text)
    return {"pages": pages, "dense": dense}


class RasterLimit(ValueError):
    pass


def _large_image(page):
    """Check raster dimensions before allocating an OCR crop or a preview."""
    import pypdfium2 as pdf

    from .recognition import MAX_PIXELS

    pixels = 0
    area = 0
    wide, high = page.get_size()
    for i, image in enumerate(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE])):
        w, h = image.get_px_size()
        pixels += w * h
        left, bottom, right, top = image.get_bounds()
        area = max(area, abs((right - left) * (top - bottom)))
        if i >= 90 or max(w, h) > 24000 or pixels > MAX_PIXELS:
            raise RasterLimit("Raster budget")
    return pixels >= 320 * 200, area >= 0.80 * wide * high


def read_one(encoded, reader, show):
    import pypdf
    import pypdfium2 as pdf

    data = base64.b64decode(encoded, validate=True)
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return _tiff(data, reader, show)
    if not data.startswith(b"%PDF-"):
        return {"problem": "invalid_pdf"}
    try:
        result = _strict(data)
    except pypdf.errors.PdfReadError as exc:
        # Some CAD exports repeat a dictionary key. A second reader can offer
        # review-only observations on this narrow failure. No trusted text or edits.
        if "Multiple definitions in dictionary" not in str(exc):
            raise
        result = {"problem": "strict_pdf_rejected"}
    if "problem" in result and result["problem"] != "strict_pdf_rejected":
        return result
    with pdf.PdfDocument(data) as document:
        if pdf.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
            return {"problem": "encrypted_pdf"}
        if not 1 <= len(document) <= MAX_PAGES:
            return {"problem": "page_limit_or_empty"}
        pages = result.setdefault("pages", [None] * len(document))
        if len(document) != len(pages):
            return {"problem": "pdf_page_count_mismatch"}
        regions = []
        limited = result.pop("dense", [])
        for i, content in enumerate(pages):
            try:
                with closing(document[i]) as page:
                    possible_scan = len((content or "").strip()) < 150
                    if i in limited:
                        with closing(page.get_textpage()) as layer:
                            possible_scan = layer.count_chars() < 150
                    image, full_scan = _large_image(page)
                    empty = not (content or "").strip()
                    # A handful of selectable characters can sit on top of an
                    # otherwise outlined CAD sheet. Don't OCR plain text forms.
                    outlined = (
                        possible_scan
                        and next(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_PATH]), None)
                        is not None
                    )
                    has_content = (
                        image or outlined or (empty and next(page.get_objects(), None) is not None)
                    )
                    info = reader.examine(
                        page,
                        allow_ocr=has_content and (possible_scan or full_scan),
                        mixed_image=image and not (possible_scan or full_scan),
                        show=show,
                    )
                    if full_scan and not empty:
                        # Selectable text over a raster can be an unverified or
                        # misaligned OCR layer. Keep it out of register proposals.
                        info["issues"].append("verify_image_text")
                    if i in limited:
                        info["issues"].append("check_cad_text_limit")
                    regions.append(info)
            except RasterLimit:
                regions.append({"issues": ["pdf_raster_limit"]})
            except Exception:
                regions.append({"issues": ["title_area_unreadable"]})
        result.update(regions=regions, format="PDF")
    return result


def main():
    _limits()
    logging.disable(logging.CRITICAL)
    import pypdf
    import pypdfium2 as pdf
    from PIL import __version__ as pillow_version

    from .recognition import Reader

    reader = Reader()
    results = []
    request = json.load(sys.stdin.buffer)
    for item in request["files"]:
        try:
            result = read_one(item, reader, request["show"])
            if result.get("format") == "TIFF":
                result["parser"] = f"Pillow {pillow_version}"
            results.append(result)
        except Exception:
            results.append({"problem": "unreadable_document"})
    parser = f"pypdf {pypdf.__version__} / pypdfium2 {pdf.PYPDFIUM_INFO}"
    sys.stdout.buffer.write(json.dumps({"parser": parser, "documents": results}).encode("ascii"))


if __name__ == "__main__":
    main()
