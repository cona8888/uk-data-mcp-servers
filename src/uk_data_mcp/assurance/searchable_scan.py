"""Bounded previews of one-bit sheets with an invisible search layer.

Some scanners generate a single lossless generic bitmap, invisible text,
short rules and one-pixel stencils. Check both PDF readers before painting
the page. Neither the hidden text nor its metadata is drawing evidence.
"""

from __future__ import annotations

import math
import struct
from contextlib import closing

from ._pdf_worker import MAX_FAX_BYTES, MAX_FAX_PREVIEW, RasterLimit

_FIELDS = {"/Type", "/Subtype", "/Width", "/Height", "/Filter", "/BitsPerComponent", "/ColorSpace"}
_OPS = frozenset(b"q Q cm Do re n W* BDC EMC BT ET Tf Tr Tm Tc Tj TJ Td m l w S".split()) | {
    b"INLINE IMAGE"
}


def _single_region(data, w, h):
    """Only a page-information segment followed by one full-size generic region.

    Reject global dictionaries, stripes, references, unknown lengths, offsets
    and extra segments. Leave decompression to the isolated PDF renderer.
    """
    if (
        not isinstance(w, int)
        or not isinstance(h, int)
        or not 4000 <= min(w, h) <= max(w, h) <= 24000
        or ((w + 31) // 32) * 4 * h > MAX_FAX_BYTES
        or not 70 <= len(data) <= 3 * 1024**2
    ):
        return False
    size = struct.pack(">II", w, h)
    return (
        data[:11] == struct.pack(">IBBBI", 0, 48, 0, 1, 19)
        and data[11:19] == size
        and data[27:30] == b"\x40\0\0"
        and data[30:41] == struct.pack(">IBBBI", 1, 38, 0, 1, len(data) - 41)
        and data[41:49] == size
        and data[49:59] == b"\0" * 8 + b"\x02\0"
        and data[-2:] == b"\xff\xac"
    )


def profile(page, content):
    """Approve a narrow layout without decoding the image in Python."""
    if (
        page.rotation
        or page.get("/UserUnit", 1) != 1
        or any(k in page for k in ("/Annots", "/Group", "/AA"))
        or not set(page["/Resources"]) <= {"/Font", "/XObject", "/ProcSet"}
        or len(content.get_data()) > 100_000
    ):
        return
    objs = page["/Resources"]["/XObject"]
    if len(objs) != 1:
        return
    name = next(iter(objs))
    im = objs[name]
    if (
        set(im) != _FIELDS
        or im["/Type"] != "/XObject"
        or im["/Subtype"] != "/Image"
        or im["/Filter"] not in ("/JBIG2Decode", ["/JBIG2Decode"])
        or im["/BitsPerComponent"] != 1
        or im["/ColorSpace"] != "/DeviceGray"
        or not _single_region(im._data, im["/Width"], im["/Height"])
    ):
        return
    operations = content.operations
    if len(operations) > 6000 or [args for args, op in operations if op == b"Do"] != [[name]]:
        return
    masks = 0
    for args, op in operations:
        if op not in _OPS or (op == b"Tr" and args != [3]) or (op == b"BDC" and args[0] == "/OC"):
            return
        if op == b"INLINE IMAGE":
            if (
                args["settings"] != {"/W": 1, "/H": 1, "/IM": True, "/BPC": 1}
                or args["data"] != b"\0"
            ):
                return
            masks += 1
    if 0 < masks < 90:
        return int(im["/Width"]), int(im["/Height"]), masks, im._data


def _matches(page, expected):
    import pypdfium2 as pdf

    raw = pdf.raw
    w, h, masks, data = expected
    if page.get_rotation() or not 2 < raw.FPDFPage_CountObjects(page) <= 1500:
        return False
    objects = iter(page.get_objects(max_depth=1))
    image = next(objects)
    if (
        image.type != raw.FPDF_PAGEOBJ_IMAGE
        or image.get_px_size() != (w, h)
        or image.get_filters() != ["JBIG2Decode"]
        or image.get_metadata().bits_per_pixel != 1
        or bytes(image.get_data()) != data
    ):
        return False
    left, bottom, right, top = page.get_bbox()
    a, b, c, e, x, y = image.get_matrix().get()
    if not (
        100 < min(right - left, top - bottom) <= max(right - left, top - bottom) < 100000
        and 1.05 <= (right - left) / (top - bottom) <= 1.85
        and b == c == 0
        and a > 0
        and e > 0
        and 0.99 <= (a / e) / (w / h) <= 1.01
        and -0.1 <= left - x <= 0.01 * a
        and -0.1 <= bottom - y <= 0.01 * e
        and -0.1 <= x + a - right <= 0.01 * a
        and -0.1 <= y + e - top <= 0.01 * e
    ):
        return False
    text = 0
    for obj in objects:
        if obj.type == raw.FPDF_PAGEOBJ_TEXT:
            if raw.FPDFTextObj_GetTextRenderMode(obj) != 3:
                return False
            text += 1
        elif obj.type == raw.FPDF_PAGEOBJ_IMAGE:
            if (
                obj.get_px_size() != (1, 1)
                or obj.get_filters()
                or obj.get_metadata().bits_per_pixel != 1
                or bytes(obj.get_data()) != b"\0"
            ):
                return False
            masks -= 1
        elif obj.type != raw.FPDF_PAGEOBJ_PATH:
            return False
    return bool(text and masks == 0)


def preview(page, expected):
    try:
        if not _matches(page, expected):
            raise RasterLimit("Unverified scan geometry")
    except Exception as exc:
        raise RasterLimit("Unverified searchable scan") from exc
    w, h = page.get_size()
    scale = min(6000 / max(w, h), math.sqrt((MAX_FAX_PREVIEW - 20000) / (w * h)))
    with closing(
        page.render(scale=scale, grayscale=True, may_draw_forms=False, draw_annots=False)
    ) as bmp:
        if bmp.width * bmp.height > MAX_FAX_PREVIEW:
            raise RasterLimit("Preview too large")
        return bmp.to_pil().copy()
