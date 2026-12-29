"""Short-lived document reader. Bounded local bytes only, no shared recognition state."""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import sys
import time
from contextlib import closing

MAX_PAGES = 12
MAX_CHARS = 160_000
MAX_PATH_STEPS = 150_000
# A small bitmap does not bound the work of painting a huge CAD display
# list. Never send the most complex pages to the rasteriser, even for a
# preview. PDFium can still provide their native text and coordinates.
MAX_RENDER_STEPS = 450_000
MAX_FAX_BYTES = 32 * 1024**2
MAX_FAX_PREVIEW = 26_000_000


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


def _tiff(data, reader, show, selection=None):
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
        if selection is not None:
            from .focus import inspect_page

            return inspect_page(image, reader, selection, show, 1)
        record = reader.examine(image, allow_ocr=True, show=show)
    return {"pages": [""], "regions": [record], "format": "TIFF", "problem": "image_only"}


def _packed_fax(page, content):
    """Identify one full-sheet CCITT Group 4 bitmap without expanding it.

    A high-resolution one-bit archive scan can fit in fewer decoded
    bytes than a standard greyscale page. Do not extend the normal pixel
    allowance to arbitrary images, masks, tiles or overlaid marks.
    """
    from .recognition import MAX_PIXELS

    if (
        page.rotation
        or page.get("/UserUnit", 1) != 1
        or any(k in page for k in ("/Annots", "/Group", "/AA"))
        or len(content.get_data()) > 512
        or not (resources := page.get("/Resources"))
        or not set(resources.get_object()) <= {"/XObject", "/ProcSet"}
    ):
        return
    objects = resources.get_object().get("/XObject")
    if not objects or len(objects.get_object()) != 1:
        return
    name = next(iter(objects.get_object()))
    image = objects.get_object()[name]
    if (
        image.get("/Subtype") != "/Image"
        or image.get("/Filter") != "/CCITTFaxDecode"
        or image.get("/BitsPerComponent") != 1
        or image.get("/ColorSpace") != "/DeviceGray"
        or image.get("/Decode", [0, 1]) not in ([0, 1], [1, 0])
        or any(
            k in image
            for k in ("/Mask", "/SMask", "/ImageMask", "/OC", "/Alternates", "/F", "/FFilter")
        )
    ):
        return
    w, h = image.get("/Width"), image.get("/Height")
    if not (
        isinstance(w, int)
        and isinstance(h, int)
        and 1 <= min(w, h) <= max(w, h) <= 24000
        and w * h > MAX_PIXELS
        and ((w + 31) // 32) * 4 * h <= MAX_FAX_BYTES
    ):
        return
    params = image.get("/DecodeParms")
    if not params:
        return
    params = params.get_object()
    if (
        params.get("/K") != -1
        or params.get("/Columns") != w
        or params.get("/Rows") != h
        or not set(params) <= {"/K", "/Columns", "/Rows", "/BlackIs1"}
    ):
        return
    if any(
        op not in {b"q", b"Q", b"cm", b"Do", b"BDC", b"EMC"}
        or (op == b"BDC" and (not args or args[0] == "/OC"))
        for args, op in content.operations
    ):
        return
    if [args for args, op in content.operations if op == b"Do"] == [[name]]:
        return int(w), int(h)


def _fax_preview(page, size):
    """Cross-check geometry in PDFium and render only once into a bounded bitmap."""
    import pypdfium2 as pdf

    objects = list(page.get_objects(max_depth=1))
    if len(objects) != 1 or objects[0].type != pdf.raw.FPDF_PAGEOBJ_IMAGE:
        raise RasterLimit("Not a single bitmap")
    image = objects[0]
    width, height = page.get_size()
    left, bottom, right, top = page.get_bbox()
    expected = (right - left, 0, 0, top - bottom, left, bottom)
    if (
        image.get_px_size() != size
        or image.get_filters() != ["CCITTFaxDecode"]
        or image.get_metadata().bits_per_pixel != 1
        or page.get_rotation()
        or not 1 < min(width, height) <= max(width, height) < 100000
        or not 0.25 < width / height < 4
        or not all(
            abs(x - y) < 0.1 for x, y in zip(image.get_matrix().get(), expected, strict=True)
        )
    ):
        raise RasterLimit("Unverified fax geometry")
    scale = min(6000 / max(width, height), math.sqrt((MAX_FAX_PREVIEW - 20000) / (width * height)))
    with closing(
        page.render(scale=scale, grayscale=True, may_draw_forms=False, draw_annots=False)
    ) as view:
        if view.width * view.height > MAX_FAX_PREVIEW:
            raise RasterLimit("Preview too large")
        return view.to_pil().copy()


def _plain_view(reader, page):
    """Ignore only non-painting links wholly outside the visible sheet."""
    try:
        if "/OCProperties" in reader.root_object:
            return False
        if "/Annots" not in page:
            return True
        entries = page["/Annots"]
        if len(entries) > 24:
            return False
        x, y, r, b = page.cropbox
        for entry in entries:
            mark = entry.get_object()
            if mark.get("/Subtype") != "/Link" or "/AP" in mark:
                return False
            left_edge, t, u, v = mark["/Rect"]
            if not (
                max(left_edge, u) <= x or min(left_edge, u) >= r or max(t, v) <= y or min(t, v) >= b
            ):
                return False
        return True
    except Exception:
        return False


def _strict(data):
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted:
        return {"problem": "encrypted_pdf"}
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        return {"problem": "page_limit_or_empty"}
    pages = []
    dense = []
    no_render = []
    outlined_pages = []
    gantry = None
    fax = {}
    searchable = {}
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
                lines = stream.count(b" l") + stream.count(b" m")
                # CAD exporters often draw circles with several cubic
                # segments. Include those before invoking the text parser,
                # which would otherwise expand all their operands. Exclude
                # the common 'cm' (matrix) and 'cs' (colour) operators.
                curves = stream.count(b" c") - stream.count(b" cm") - stream.count(b" cs")
                steps = lines + curves
                if steps > MAX_RENDER_STEPS:
                    no_render.append(len(pages))
                # A direct outline is not evidence of visibility in a
                # layered document or behind an annotation.
                if steps > 10000 and _plain_view(reader, page):
                    outlined_pages.append(len(pages))
                if len(stream) <= 512 and not fax:
                    try:
                        if dimensions := _packed_fax(page, content):
                            fax[len(pages)] = dimensions
                    except Exception:
                        # Failure to qualify leaves all the original limits in place.
                        pass
                elif (
                    len(reader.pages) == 1
                    and b"/JBIG2Decode" in data
                    and b"BI" in stream
                    and steps < 4000
                ):
                    from . import searchable_scan

                    try:
                        if scan := searchable_scan.profile(page, content):
                            searchable[len(pages)] = scan
                    except Exception:
                        # Unsupported overlays stay on the normal limited path.
                        pass
                del stream, content
                if len(pages) in searchable:
                    # Never read the invisible layer as form text, even if
                    # rendering or the second geometry check subsequently fails.
                    pages.append("")
                    continue
                if steps > MAX_PATH_STEPS:
                    dense.append(len(pages))
                    pages.append(None)
                    continue
            try:
                text = page.extract_text()
            except pypdf.errors.LimitReachedError:
                # Keep form fields blank and report the parser limit even
                # when another reader can display the title block.
                dense.append(len(pages))
                pages.append(None)
                continue
        except Exception:
            pages.append(None)
            continue
        size += len(text)
        if size > MAX_CHARS:
            return {"problem": "text_limit"}
        if (
            len(reader.pages) == 1
            and all(s in text.upper() for s in ("GANTRY", "FRONT", "ELEVATION", "REAR"))
            and _plain_view(reader, page)
        ):
            try:
                from . import gantry_panels

                gantry = gantry_panels.profile_page(page)
            except Exception:
                # Other formats keep all the original pixel and preview limits.
                pass
        pages.append(text)
    return {
        "pages": pages,
        "dense": dense,
        "no_render": no_render,
        **({"outlined_pages": outlined_pages} if outlined_pages else {}),
        **({"gantry": gantry} if gantry else {}),
        "fax": fax,
        **({"searchable": searchable} if searchable else {}),
    }


class RasterLimit(ValueError):
    pass


def _inset_bounds(x, y, r, b, wide, high, pixels):
    return (
        pixels >= 800_000
        and 0 < x < r < 1000
        and 0 < y < b < 1000
        and (r - x) * (b - y) >= 380_000
        and r - x > 575
        and b - y > 480
        and r > 670
        and b > 660
        and (r - x) * wide > (b - y) * high
    )


def _strip_frame(parts, wide, high):
    """Treat one stack of contiguous, same-resolution strips as an inset.

    Compute bounds only. Keep rendering in PDFium, with the original page
    clip and transforms. Never concatenate pixel buffers from the input.
    """
    if not 2 <= len(parts) <= 12:
        return
    parts = sorted(parts, key=lambda p: p[1])
    left, top, right, end, width, height = parts[0]
    density = (end - top) / height
    pixels = width * height
    for x, y, r, b, w, h in parts[1:]:
        if (
            abs(x - left) > 1
            or abs(r - right) > 1
            or w != width
            or abs(y - end) > 1
            or abs((b - y) / h - density) > density * 0.02
        ):
            return
        end = b
        pixels += w * h
    if _inset_bounds(left, top, right, end, wide, high, pixels):
        return tuple(round(n) for n in (left, top, right, end))


def _single_strip_scan(tiles):
    """Recognise a single, low-resolution scanned sheet in many narrow bands.

    This exception to the object count applies only to uniform rows in page
    space. Do not extend the raster allowance or assemble decoded images.
    """
    if not 91 <= len(tiles) <= 180:
        return False
    tiles = sorted(tiles, key=lambda t: t[1])
    left, top, right, end, width, height = tiles[0]
    if not (
        abs(left) <= 1
        and abs(top) <= 1
        and abs(right - 1000) <= 1
        and 500 <= width <= 6200
        and 1 <= height <= 120
        and 2 <= end - top <= 16
    ):
        return False
    scale = (end - top) / height
    for n, (x, y, r, b, w, h) in enumerate(tiles[1:], 1):
        if (
            abs(x - left) > 0.2
            or abs(r - right) > 0.2
            or abs(y - end) > 0.25
            or w != width
            or not 1 <= h <= height
            or (n < len(tiles) - 1 and h != height)
            or abs((b - y) - scale * h) > 0.25
        ):
            return False
        end = b
    return abs(end - 1000) <= 1


def _large_image(page):
    """Check raster dimensions before allocating an OCR crop or a preview."""
    import pypdfium2 as pdf

    from .recognition import MAX_PIXELS

    pixels = 0
    largest = 0
    inset = None
    strips = []
    panels = []
    bands = []
    wide, high = page.get_size()
    for i, image in enumerate(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE])):
        w, h = image.get_px_size()
        pixels += w * h
        # Images in a PDF Form XObject have form-local coordinates. Walk
        # each enclosing transform before applying page crop and rotation.
        # Limits continue to use the original decoded pixel dimensions.
        rect = image.get_bounds()
        container = getattr(image, "container", None)
        depth = 0
        while container is not None:
            depth += 1
            if depth > 12:
                raise RasterLimit("Form depth")
            rect = container.get_matrix().on_rect(*rect)
            container = container.container
        left, bottom, right, top = rect
        area = abs((right - left) * (top - bottom))
        largest = max(largest, area)
        if i >= 180 or max(w, h) > 24000 or pixels > MAX_PIXELS:
            raise RasterLimit("Raster budget")
        if not depth and 1 <= h <= 120 and 500 <= w <= 6200:
            # Scanners store strips before applying the page rotation.
            from .recognition import transform

            bands.append((*transform(rect, page.get_bbox(), 0), w, h))
        if i >= 90 and (pixels > 16_000_000 or len(bands) != i + 1):
            raise RasterLimit("Raster budget")
        if w * h >= 60_000:
            from .recognition import transform

            x, y, r, b = transform((left, bottom, right, top), page.get_bbox(), page.get_rotation())
            # Some scanners encode one sheet in overlapping horizontal
            # strips. Measure the union of rows, not the sum of areas.
            if x <= 45 and r >= 955 and b - y < 250:
                strips.append((max(0, y), min(1000, b)))
            if r - x > 575 and 0 < x < r < 1000 and 0 < y < b < 1000:
                panels.append((x, y, r, b, w, h))
            if _inset_bounds(x, y, r, b, wide, high, w * h):
                inset = tuple(round(n) for n in (x, y, r, b))
    if len(bands) > 90:
        if not _single_strip_scan(bands):
            raise RasterLimit("Raster budget")
        return True, True, None
    covered = end = 0
    for start, stop in sorted(strips):
        covered += max(0, stop - max(end, start))
        end = max(stop, end)
    full = largest >= 0.80 * wide * high or covered >= 850
    if not full and not inset:
        inset = _strip_frame(panels, wide, high)
    return pixels >= 320 * 200, full, None if full else inset


def _bounded_copy(data, reader, show, selection=None):
    """Allow only independently checked single-sheet stencils and CAD line masks.

    Recheck the original stream and both parsers. The original image pixels
    never go through the general page renderer or the manual selection path.
    """
    from ..bridge_check import raster

    flags = []
    try:
        image = raster.render(data, flags)
    except Exception:
        return
    with image:
        if flags not in (["check_reduced_mask"], ["check_cad_strips"]):
            return
        if selection is not None:
            from .focus import inspect_page

            info = inspect_page(image, reader, selection, show, 1)
        else:
            info = reader.examine(image, allow_ocr=True, show=show, checked_scan=True)
        info.setdefault("issues", []).extend(flags)
        return info


def read_one(encoded, reader, show, selection=None):
    import pypdf
    import pypdfium2 as pdf

    if reader.out_of_time():
        return {"problem": "document_time_limit"}
    data = base64.b64decode(encoded, validate=True)
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return _tiff(data, reader, show, selection)
    if not data.startswith(b"%PDF-"):
        return {"problem": "invalid_pdf"}
    view_conflict = False
    try:
        result = _strict(data)
    except pypdf.errors.PdfReadError as exc:
        # Reject repeated keys unless strict inspection proves they are
        # restricted to the two known opening panes. No trusted form text.
        if "Multiple definitions in dictionary" not in str(exc):
            raise
        result = {"problem": "strict_pdf_rejected"}
        if str(exc).endswith("for key /PageMode"):
            from ..bridge_check import raster

            # Permit the two recognised opening panes only in the root
            # catalogue. Do not use the modified bytes as document text.
            flags = []
            try:
                raster._preflight(data, flags)
            except (pypdf.errors.PdfReadError, RasterLimit):
                return result
            else:
                if flags == ["check_pdf_view"]:
                    result = {"pages": [""], "problem": "check_pdf_view"}
                    view_conflict = True
    if "problem" in result and not view_conflict:
        return result
    with pdf.PdfDocument(data) as document:
        if pdf.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
            return {"problem": "encrypted_pdf"}
        if not 1 <= len(document) <= MAX_PAGES:
            return {"problem": "page_limit_or_empty"}
        pages = result.setdefault("pages", [None] * len(document))
        if len(document) != len(pages):
            return {"problem": "pdf_page_count_mismatch"}
        no_render = result.pop("no_render", [])
        gantry = result.pop("gantry", None)
        outlined_pages = result.pop("outlined_pages", [])
        fax = result.pop("fax", {})
        searchable = result.pop("searchable", {})
        if selection is not None:
            from .focus import inspect_page

            index = selection["page"] - 1
            if not 0 <= index < len(pages):
                return {"problem": "unknown_page"}
            if index in no_render:
                return {"problem": "check_render_limit"}
            with closing(document[index]) as page:
                if view_conflict:
                    _large_image(page)
                    info = inspect_page(page, reader, selection, show, len(pages))
                    info.setdefault("issues", []).append("check_pdf_view")
                    return info
                if index in fax:
                    with _fax_preview(page, fax[index]) as im:
                        info = inspect_page(im, reader, selection, show, len(pages))
                        info.setdefault("issues", []).append("check_reduced_scan")
                        return info
                if index in searchable:
                    from . import searchable_scan

                    with searchable_scan.preview(page, searchable[index]) as im:
                        info = inspect_page(im, reader, selection, show, len(pages))
                        info.setdefault("issues", []).extend(
                            ["check_reduced_scan", "verify_image_text"]
                        )
                        return info
                try:
                    _large_image(page)
                except RasterLimit:
                    if len(pages) == 1 and not (pages[0] or "").strip():
                        if copy := _bounded_copy(data, reader, show, selection):
                            return copy
                    raise
                return inspect_page(page, reader, selection, show, len(pages))
        regions = []
        limited = result.pop("dense", [])
        for i, content in enumerate(pages):
            try:
                if reader.out_of_time():
                    # Unexamined text cannot contribute a proposal. Preserve
                    # completed pages and the position of each omitted page.
                    pages[i] = None
                    regions.append({"issues": ["document_time_limit"]})
                    continue
                with closing(document[i]) as page:
                    if i in no_render:
                        info = reader.examine(
                            page,
                            allow_ocr=False,
                            show=False,
                            text_only=True,
                            dense_lines=True,
                            trace_letters=i in outlined_pages and not view_conflict,
                        )
                        info["issues"].extend(["check_cad_text_limit", "check_render_limit"])
                        regions.append(info)
                        continue
                    possible_scan = len((content or "").strip()) < 150
                    if i in limited or view_conflict:
                        with closing(page.get_textpage()) as layer:
                            possible_scan = layer.count_chars() < 150
                    try:
                        if gantry and not possible_scan and i not in limited and not view_conflict:
                            # Do not send a complete multi-panel sheet through
                            # the page rasteriser. Text and panel review only.
                            info = reader.examine(
                                page, allow_ocr=False, text_only=True, show=False, gantry=gantry
                            )
                            info["issues"].extend(["check_panel_view", "check_render_limit"])
                            regions.append(info)
                            continue
                        if i in fax:
                            with _fax_preview(page, fax[i]) as im:
                                info = reader.examine(im, allow_ocr=True, show=show)
                                info["issues"].append("check_reduced_scan")
                                regions.append(info)
                                pages[i] = ""
                            continue
                        if i in searchable:
                            from . import searchable_scan

                            with searchable_scan.preview(page, searchable[i]) as im:
                                info = reader.examine(
                                    im, allow_ocr=True, show=show, searchable=True
                                )
                                info["issues"].extend(["check_reduced_scan", "verify_image_text"])
                                regions.append(info)
                            continue
                        image, full_scan, inset = _large_image(page)
                    except RasterLimit:
                        if i in searchable:
                            regions.append({"issues": ["pdf_raster_limit", "verify_image_text"]})
                            continue
                        if len(pages) == 1 and possible_scan and not (content or "").strip():
                            if copy := _bounded_copy(data, reader, show):
                                if i in limited:
                                    copy["issues"].append("check_cad_text_limit")
                                regions.append(copy)
                                continue
                        # Native title text may still be useful for manual review.
                        info = {"issues": ["pdf_raster_limit"]}
                        if not possible_scan:
                            try:
                                text = reader.examine(
                                    page, allow_ocr=False, show=False, text_only=True
                                )
                            except Exception:
                                info["issues"].append("title_area_unreadable")
                            else:
                                text["issues"].append("pdf_raster_limit")
                                info = text
                        if i in limited:
                            info["issues"].append("check_cad_text_limit")
                        regions.append(info)
                        continue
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
                        inset=inset,
                        trace_letters=i in outlined_pages and not view_conflict and not full_scan,
                        show=show,
                    )
                    if full_scan and not empty and "verify_image_text" not in info["issues"]:
                        # Selectable text over a raster can be an unverified or
                        # misaligned OCR layer. Keep it out of register proposals.
                        info["issues"].append("verify_image_text")
                    if i in limited:
                        info["issues"].append("check_cad_text_limit")
                    regions.append(info)
            except Exception:
                regions.append({"issues": ["title_area_unreadable"]})
        result.update(regions=regions, format="PDF")
    return result


def main():
    # Include import time in the wall budget. The POSIX CPU limit counts
    # from process start, including startup and parsing, across all files.
    started = (time.monotonic(), 0.0)
    _limits()
    logging.disable(logging.CRITICAL)
    import pypdf
    import pypdfium2 as pdf
    from PIL import __version__ as pillow_version

    from .recognition import Reader

    reader = Reader(started=started)
    results = []
    request = json.load(sys.stdin.buffer)
    if "selection" in request:
        try:
            result = read_one(request["files"][0], reader, request["show"], request["selection"])
        except Exception:
            result = {"problem": "unreadable_document"}
        sys.stdout.buffer.write(json.dumps(result).encode("ascii"))
        return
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
