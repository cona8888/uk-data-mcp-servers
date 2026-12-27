"""Conservative render checks for the optional, single-sheet bridge reader."""

from __future__ import annotations

import io
import math
import re
from contextlib import closing

from ..assurance import _pdf_worker as pdf_worker
from ..assurance._pdf_worker import RasterLimit


def _small_strips(page):
    """Some CAD sheets draw hatching as thousands of repeated 1-bit masks.

    The exceptional objects must each be a single, unfiltered scan line.
    Keep tighter limits on everything else, including the total pixel budget.
    """
    import pypdfium2 as pdf

    count = other = pixels = 0
    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        count += 1
        w, h = obj.get_px_size()
        pixels += w * h
        if (
            count > 8192
            or pixels > 2_000_000
            or max(w, h) > 2048
            or min(w, h) <= 0
            or getattr(obj, "container", None) is not None
        ):
            return False
        if h == 1 and w <= 512 and not obj.get_filters() and obj.get_metadata().bits_per_pixel == 1:
            continue
        other += 1
        if other > 16 or w * h > 450_000:
            return False
    return 90 < count <= 8192


def _fax_mask(page):
    """Recognise a lone G4 stencil against paper. No arbitrary masks or overprints."""
    if (
        page.rotation
        or page.get("/UserUnit", 1) != 1
        or any(k in page for k in ("/Annots", "/Group", "/AA"))
    ):
        return
    resources = page["/Resources"]
    if set(resources) - {"/ProcSet", "/ExtGState", "/XObject"} or len(resources["/XObject"]) != 1:
        return
    states = resources["/ExtGState"] if "/ExtGState" in resources else {}
    for state in states.values():
        if set(state.get_object()) - {"/BG", "/Name", "/OPM", "/SM", "/TR", "/Type", "/UCR"}:
            return
    name = next(iter(resources["/XObject"]))
    image = resources["/XObject"][name]
    params = image.get("/DecodeParms")
    if not params or set(image) - {
        "/Subtype",
        "/Width",
        "/Height",
        "/ImageMask",
        "/Filter",
        "/BitsPerComponent",
        "/DecodeParms",
        "/Decode",
        "/Type",
        "/Length",
    }:
        return
    w, h = image.get("/Width"), image.get("/Height")
    params = params.get_object()
    if not (
        image.get("/Subtype") == "/Image"
        and image.get("/Filter") == "/CCITTFaxDecode"
        and image.get("/ImageMask")
        and image.get("/BitsPerComponent") == 1
        and image.get("/Decode", [0, 1]) in ([0, 1], [1, 0])
        and isinstance(w, int)
        and isinstance(h, int)
        and 1 <= min(w, h) <= max(w, h) <= 24000
        and ((w + 31) // 32) * 4 * h <= pdf_worker.MAX_FAX_BYTES
        and params.get("/K") == -1
        and params.get("/Columns") == w
        and params.get("/Rows", h) == h
        and not set(params) - {"/K", "/Columns", "/Rows", "/BlackIs1"}
    ):
        return
    content = page.get_contents()
    if content is None or len(content.get_data()) > 512:
        return
    ops = content.operations
    if any(
        op not in {b"q", b"Q", b"cm", b"gs", b"i", b"g", b"re", b"f", b"f*", b"Do"} for _, op in ops
    ):
        return
    if [args for args, op in ops if op == b"Do"] != [[name]]:
        return
    return int(w), int(h)


def _mask_matches(page, expected):
    import pypdfium2 as pdf

    if pdf.raw.FPDFPage_CountObjects(page) not in (1, 2) or page.get_rotation():
        return False
    objects = list(page.get_objects(max_depth=1))
    if len(objects) == 2 and objects[0].type != pdf.raw.FPDF_PAGEOBJ_PATH:
        return False
    if not objects or objects[-1].type != pdf.raw.FPDF_PAGEOBJ_IMAGE:
        return False
    image = objects[-1]
    w, h = page.get_size()
    a, b, r, z = page.get_bbox()
    x, y, right, top = image.get_bounds()
    sx, v, u, sy, _, _ = image.get_matrix().get()
    return (
        image.get_px_size() == expected
        and image.get_filters() == ["CCITTFaxDecode"]
        and image.get_metadata().bits_per_pixel == 1
        and v == u == 0
        and sx > 0
        and sy > 0
        and a - 0.1 <= x < right <= r + 0.1
        and b - 0.1 <= y < top <= z + 0.1
        and (right - x) * (top - y) > 0.70 * w * h
        and 0.97 < (sx / sy) / (expected[0] / expected[1]) < 1.03
    )


def _strict(data, *, catalog_modes=None):
    import pypdf

    with pypdf.PdfReader(io.BytesIO(data), strict=True) as pdf:
        if pdf.is_encrypted or len(pdf.pages) != 1:
            raise RasterLimit("Single unencrypted sheet required")
        if catalog_modes:
            root = pdf.root_object
            if root.get("/Type") != "/Catalog" or any(
                root.get(key) != value for key, value in catalog_modes.items()
            ):
                raise RasterLimit("Unexpected viewer preference")
        page = pdf.pages[0]
        content = page.get_contents()
        stream = content.get_data() if content is not None else b""
        if (
            len(stream) > 24 * 1024**2
            or stream.count(b" l") + stream.count(b" m") > pdf_worker.MAX_RENDER_STEPS
        ):
            raise RasterLimit("Dense drawing")
        if 0 < len(stream) <= 512 and "/Resources" in page:
            if size := pdf_worker._packed_fax(page, content):
                return "fax", size
            if "/XObject" in page["/Resources"] and (size := _fax_mask(page)):
                return "mask", size
    return "ordinary", None


def _preflight(data, issues=None):
    """Some CAD exporters set both the layers pane and bookmarks on opening.

    A repeated /PageMode is a viewer preference. Resolve ONLY that conflict
    for strict inspection, preserving offsets and checking both names live
    directly in the catalog. PDFium always opens the original, untouched file.
    """
    import pypdf

    try:
        return _strict(data)
    except pypdf.errors.PdfReadError as exc:
        message = str(exc)
        if "Multiple definitions in dictionary" not in message or not message.endswith(
            "for key /PageMode"
        ):
            raise
        modes = re.findall(
            rb"/PageMode[\x00\t\n\f\r ]+(/UseOC|/UseOutlines)(?=[\x00\t\n\f\r />])", data
        )
        if (
            len(modes) != 2
            or len(set(modes)) != 2
            or data.count(b"/PageMode") != 2
            or b"/PrevMode" in data
        ):
            raise
        shape, size = _strict(
            data.replace(b"/PageMode", b"/PrevMode", 1),
            catalog_modes={"/PrevMode": modes[0].decode(), "/PageMode": modes[1].decode()},
        )
        if shape != "ordinary":
            raise RasterLimit("Repeated preference on packed scan")
        if issues is not None:
            issues.append("check_pdf_view")
        return shape, size


def _pdf(data, issues):
    import pypdfium2 as pdf

    shape, size = _preflight(data, issues)
    with pdf.PdfDocument(data) as document:
        if len(document) != 1 or pdf.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
            raise RasterLimit("Page count")
        with closing(document[0]) as page:
            w, h = page.get_size()
            if (
                not 1 < min(w, h) <= max(w, h) < 100000
                or not 0.25 < w / h < 4
                or not 0 < pdf.raw.FPDFPage_CountObjects(page) <= 135_000
            ):
                raise RasterLimit("Sheet geometry")
            if shape == "fax":
                issues.append("check_reduced_scan")
                return pdf_worker._fax_preview(page, size)
            if shape == "mask":
                if not _mask_matches(page, size):
                    raise RasterLimit("Image mask")
                issues.append("check_reduced_mask")
            else:
                try:
                    pdf_worker._large_image(page)
                except RasterLimit:
                    if not _small_strips(page):
                        raise
                    issues.append("check_cad_strips")
            return render_checked_page(page, ordinary=shape == "ordinary")


def render_checked_page(page, *, ordinary=True):
    """Only after checking the stream, geometry, object and decoded image budgets."""
    import pypdfium2 as pdf

    w, h = page.get_size()
    edge = 6000
    if ordinary and pdf.raw.FPDFPage_CountObjects(page) == 1:
        images = list(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]))
        if len(images) == 1 and max(images[0].get_px_size()) <= 3000:
            edge = 3600
    scale = min(edge / max(w, h), math.sqrt((pdf_worker.MAX_FAX_PREVIEW - 20000) / (w * h)))
    with closing(
        page.render(scale=scale, grayscale=True, may_draw_forms=False, draw_annots=True)
    ) as bmp:
        if bmp.width * bmp.height > pdf_worker.MAX_FAX_PREVIEW:
            raise RasterLimit("Raster budget")
        return bmp.to_pil().copy()


def render(data, issues):
    if data.startswith(b"%PDF-"):
        return _pdf(data, issues)
    from PIL import Image

    from ..assurance.recognition import MAX_PIXELS

    with Image.open(io.BytesIO(data), formats=("TIFF",)) as im:
        w, h = im.size
        if (
            im.mode not in ("1", "L", "RGB")
            or im.is_animated
            or max(w, h) > 24000
            or w * h > MAX_PIXELS
            or not 0.25 < w / h < 4
        ):
            raise RasterLimit("TIFF limit")
        scale = min(1, 6000 / max(w, h), math.sqrt(pdf_worker.MAX_FAX_PREVIEW / (w * h)))
        if scale < 1:
            issues.append("check_reduced_scan")
            im.thumbnail((int(w * scale), int(h * scale)), Image.Resampling.BOX)
        return im.convert("L")
