"""Bounded rendering of a flat RGB illustration made of short horizontal strips."""

from __future__ import annotations

import io
import zlib
from collections import Counter
from contextlib import closing

from .assurance._pdf_worker import RasterLimit
from .bridge_check import raster


def _stream(data, w, h, compressed):
    """Require exact RGB rows, including the predictor byte on every filtered row."""
    if not compressed:
        return len(data) == 3 * w * h
    stride = w * 3 + 1
    decoder = zlib.decompressobj()
    try:
        rows = decoder.decompress(data, stride * h + 1)
    except zlib.error:
        return False
    return (
        decoder.eof
        and not decoder.unconsumed_tail
        and not decoder.unused_data
        and len(rows) == stride * h
        and all(n <= 4 for n in rows[::stride])
    )


def _spec(data):
    """Bound the inline data and reject masks, forms and unexpected rendering options."""
    import pypdf

    with pypdf.PdfReader(io.BytesIO(data), strict=True) as src:
        if src.is_encrypted or len(src.pages) != 1:
            return
        page = src.pages[0]
        if page.rotation or set(page) - {
            "/Type",
            "/MediaBox",
            "/Resources",
            "/Contents",
            "/CropBox",
            "/Parent",
        }:
            return
        res = page["/Resources"]
        if set(res) - {"/Font", "/XObject", "/ProcSet", "/ExtGState"}:
            return
        if "/ExtGState" in res and any(
            set(state.get_object()) - {"/Type", "/OPM"} for state in res["/ExtGState"].values()
        ):
            return
        tiles = res["/XObject"] if "/XObject" in res else {}
        if len(tiles) > 8:
            return
        for obj in tiles.values():
            tile = obj.get_object()
            if set(tile) - {
                "/Type",
                "/Subtype",
                "/Width",
                "/Height",
                "/ColorSpace",
                "/BitsPerComponent",
                "/Filter",
                "/DecodeParms",
            } or not (
                tile.get("/Subtype") == "/Image"
                and tile.get("/ColorSpace") == "/DeviceRGB"
                and tile.get("/BitsPerComponent") == 8
                and tile.get("/Filter") == "/FlateDecode"
                and tile.get("/DecodeParms")
                == {"/Predictor": 15, "/Colors": 3, "/Columns": tile.get("/Width")}
            ):
                return
        stream = page.get_contents()
        if stream is None or len(stream.get_data()) > 512_000:
            return
        expected = Counter()
        strips = larger = pixels = 0
        for i, (args, op) in enumerate(stream.operations):
            if i >= 15_000:
                return
            if op == b"Do":
                if len(args) != 1 or args[0] not in tiles:
                    return
                tile = tiles[args[0]]
                w, h = tile["/Width"], tile["/Height"]
                larger += 1
                compressed = True
                if larger > 8 or not 1 <= w <= 2400 or not 2 <= h <= 512:
                    return
            elif op == b"INLINE IMAGE":
                band = args["settings"]
                strips += 1
                w, h = band["/W"], band["/H"]
                compressed = "/F" in band
                if not (
                    1 <= w <= 256
                    and h == 1
                    and strips <= 2048
                    and band.get("/CS") == "/RGB"
                    and band.get("/BPC") == 8
                ):
                    return
                if compressed:
                    if set(band) - {"/W", "/H", "/CS", "/BPC", "/DP", "/F"} or not (
                        band["/F"] == "/Fl"
                        and band.get("/DP") == {"/Columns": w, "/Colors": 3, "/Predictor": 15}
                    ):
                        return
                elif set(band) - {"/W", "/H", "/CS", "/BPC"}:
                    return
            else:
                continue
            if not isinstance(w, int) or not isinstance(h, int):
                return
            pixels += w * h
            if pixels > 6_000_000 or strips + larger > 2048:
                return
            expected[w, h, compressed] += 1
        if strips >= 181:
            return expected


def _matches(page, expected):
    """Check the plotted objects and exact byte counts independently with PDFium."""
    import pypdfium2 as pdf

    wide, high = page.get_size()
    if not (
        1 < min(wide, high) <= max(wide, high) < 100000
        and 0.25 < wide / high < 4
        and 181 <= pdf.raw.FPDFPage_CountObjects(page) <= 2500
    ):
        return False
    seen = Counter()
    size = 0
    for image in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        w, h = image.get_px_size()
        filters = image.get_filters()
        key = (w, h, bool(filters))
        seen[key] += 1
        if seen[key] > expected[key] or filters not in ([], ["FlateDecode"]):
            return False
        length = pdf.raw.FPDFImageObj_GetImageDataRaw(image, None, 0)
        size += length
        if not 0 < length <= 512_000 or size > 1_500_000 or image.container is not None:
            return False
        sx, a, b, sy, _, _ = image.get_matrix().get()
        x, y, r, z = image.get_bounds()
        meta = image.get_metadata()
        if not (
            a == b == 0
            and min(sx, sy) > 0
            and 0 <= x < r <= wide + 0.01
            and 0 <= y < z <= high + 0.01
            and meta.colorspace == pdf.raw.FPDF_COLORSPACE_DEVICERGB
            and meta.bits_per_pixel == 24
        ):
            return False
        raw = bytes(image.get_data())
        if len(raw) != length or not _stream(raw, *key):
            return False
    return seen == expected


def render(data, issues):
    import pypdf
    import pypdfium2 as pdf

    try:
        return raster.render(data, issues)
    except RasterLimit as exc:
        if str(exc) != "Raster budget" or not data.startswith(b"%PDF-"):
            raise
        try:
            if raster._preflight(data) == ("ordinary", None) and (expected := _spec(data)):
                with pdf.PdfDocument(data) as src:
                    if len(src) == 1 and pdf.raw.FPDF_GetSecurityHandlerRevision(src) == -1:
                        with closing(src[0]) as page:
                            if _matches(page, expected):
                                issues.append("check_cad_strips")
                                return raster.render_checked_page(page)
        except (pypdf.errors.PyPdfError, ValueError, TypeError, KeyError, IndexError):
            pass
        raise
