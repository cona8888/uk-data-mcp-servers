"""Read a bounded pair of elevations from separate JPEG drawing panels.

Some CAD exports place a front elevation, a rear elevation and a plan as
distinct images. A complete page can exceed the worker's rendering limit.
Check both parsers, the matrix, encoded bytes and the JPEG header. Decode
one greyscale half-resolution panel at a time, never a full page. Require
matching captions, an unambiguous general unit note and opposed arrowheads.
"""

from __future__ import annotations

import io
import math
import re
import zlib

from PIL import Image, ImageFilter, ImageOps

from . import dimensions as dim
from .ruled_scans import bands, profile
from .title_block import Word, join


def profile_page(page):
    """Metadata only. Keep decoding outside the strict text reader."""
    refs = page["/Resources"]["/XObject"]
    if not 2 <= len(refs) <= 4 or int(page.get("/Rotate", 0)) % 360 != 270:
        return
    expected = {}
    for obj in refs.values():
        item = obj.get_object()
        if (
            set(item)
            != {
                "/BitsPerComponent",
                "/ColorSpace",
                "/Filter",
                "/Height",
                "/Subtype",
                "/Type",
                "/Width",
            }
            or item["/Type"] != "/XObject"
            or item["/Subtype"] != "/Image"
            or item["/BitsPerComponent"] != 8
            or item["/ColorSpace"] != "/DeviceRGB"
            or list(item["/Filter"]) != ["/FlateDecode", "/DCTDecode"]
        ):
            return
        size = item["/Width"], item["/Height"]
        if not 1200 <= min(size) <= 6000 or max(size) > 14000 or math.prod(size) > 36_000_000:
            return
        if not 1000 <= len(item._data) <= 2_000_000 or size in expected:
            return
        expected[size] = item._data
    if sum(math.prod(s) for s in expected) > 100_000_000:
        return
    return expected


def _reduced(data, size):
    """The half-resolution JPEG decoder must honour the allocation budget."""
    from .recognition import MAX_PIXELS

    decoder = zlib.decompressobj()
    buf = decoder.decompress(data, 4_000_001)
    if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or len(buf) > 4_000_000:
        return
    with Image.open(io.BytesIO(buf), formats=["JPEG"]) as im:
        if im.mode != "RGB" or im.size != size or im.info.get("progression"):
            return
        im.draft("L", tuple(n // 2 for n in size))
        if (
            im.mode != "L"
            or im.size != tuple((n + 1) // 2 for n in size)
            or im.width * im.height > min(MAX_PIXELS, 9_100_000)
        ):
            return
        return im.transpose(Image.Transpose.ROTATE_90)


def _panels(page, expected):
    import pypdfium2 as pdf

    from .recognition import transform

    raw = pdf.raw
    if page.get_rotation() != 270 or not 2 <= raw.FPDFPage_CountObjects(page) <= 8500:
        return
    panels = []
    sizes = set()
    for image in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
        size = image.get_px_size()
        if (
            size not in expected
            or size in sizes
            or image.container is not None
            or raw.FPDFPageObj_HasTransparency(image)
            or image.get_filters() != ["FlateDecode", "DCTDecode"]
        ):
            return
        clip = raw.FPDFPageObj_GetClipPath(image)
        if clip and raw.FPDFClipPath_CountPaths(clip) > 0:
            return
        a, b, c, d, _, _ = image.get_matrix().get()
        if not (0 < a and 0 < d and b == c == 0 and 0.99 < a * size[1] / (d * size[0]) < 1.01):
            return
        if bytes(image.get_data()) != expected[size]:
            return
        sizes.add(size)
        box = transform(image.get_bounds(), page.get_bbox(), 270)
        x, t, r, z = box
        if not (0 < x < r < 850 and 0 < t < z < 980 and r - x > 210 and z - t > 140):
            return
        for (lft, y, u, v), _ in panels:
            if min(u, r) - max(lft, x) > 1 and min(z, v) - max(y, t) > 1:
                return
        panels.append((box, size))
    if sizes == set(expected):
        return panels


def _captions(words):
    found = {}
    labels = []
    for row in dim._segments(words):
        title = join(row)
        if not (120 < title.cx < 760 and 160 < title.cy < 850):
            continue
        m = re.fullmatch(r"(FRONT|REAR) ELEVATION OF TYPICAL( TRUSS)?", title.text, re.I)
        if m:
            name = m[1].upper()
            if name in found:
                return
            found[name] = (title, bool(m[2]))
        if re.fullmatch(r"(CANTILEVER|SUPER-SPAN) GANTRY", title.text, re.I):
            labels.append(title)
    if set(found) != {"FRONT", "REAR"} or len(labels) != 2:
        return
    (front, truss), (rear, other) = found["FRONT"], found["REAR"]
    if truss != other or rear.cy - front.cy < 180:
        return
    for caption in (front, rear):
        near = [v for v in labels if abs(v.cx - caption.cx) < 42 and 6 < v.cy - caption.cy < 25]
        if len(near) != 1 or ("CANTILEVER" in near[0].text.upper()) != truss:
            return
    return front, rear, truss


def _tip(ink, x, y, direction, h):
    """Check the broadening wedge against the thinner shaft on each side."""
    if min(x, ink.width - x, y, ink.height - y) < 10:
        return False

    def density(i):
        col = x + i * direction
        return sum(ink.getpixel((col, j)) > 0 for j in range(y - 8, y + 11))

    if not 2.11 * h < min(x, ink.width - x) or not 14 <= h <= 34:
        return False
    first = [density(i) for i in range(min(9, h // 2))]
    peak = [density(i) for i in range(round(h * 0.56), round(h * 1.03))]
    shaft = [density(i) for i in range(round(h * 1.78), round(h * 2.05))]
    return (
        max(first) >= h * 0.53
        and max(peak) >= h * 0.32
        and max(peak) < h * 0.74
        and min(shaft) >= 1
        and max(shaft) <= h * 0.23
        and max(peak) >= max(shaft) + 3
    )


def _digits(core, api, count):
    """Two preparations, including two consistent high-confidence reads."""
    from .recognition import PAGE, tess_words

    readings = set()
    outcomes = []
    for trial in (
        core,
        core.filter(ImageFilter.MedianFilter(3)),
        core.filter(ImageFilter.GaussianBlur(1)).point(lambda v: 0 if v < 200 else 255),
    ):
        box = trial.point(lambda v: 255 if v < 160 else 0).getbbox()
        if not box:
            return
        image = trial.crop(box)
        valid = []
        for h, scale in ((33, 0.91), (46, 0.91), (40, 1.06), (51, 1.17)):
            w = round(image.width * h * scale / image.height)
            if not 25 <= w <= 350:
                return
            img = image.resize((w, h), Image.Resampling.LANCZOS)
            words = tess_words(api, ImageOps.expand(img, 14, 255), PAGE, 7)
            if len(words) != 1:
                continue
            word = words[0]
            if (
                len(word.text) != count
                or word.confidence < 79
                or not re.fullmatch(r"[1-9]\d+", word.text)
            ):
                continue
            readings.add(word.text)
            valid.append(word.confidence)
        if len(readings) > 1:
            return
        if valid:
            outcomes.append(valid)
    if len(outcomes) < 2 or sum(s >= 87 for group in outcomes for s in group) < 2:
        return
    return next(iter(readings)), min(min(v) for v in outcomes)


def _figures(image, box, api, *, vertical):
    from .recognition import _turned_box

    if vertical:
        image = image.transpose(Image.Transpose.ROTATE_270)
        box = _turned_box(box, 90)
    x, t, r, b = box
    sx = (r - x) / image.width
    sy = (b - t) / image.height
    ink = image.point(lambda v: 255 if v < 140 else 0)
    lines = bands(profile(ink), 25 if vertical else 45)
    if len(lines) > 80:
        return
    tries = 0
    for y, z in lines:
        if z - y > 5 or y < 57 or y > ink.height - 15:
            continue
        runs = bands(profile(ink.crop((0, y, ink.width, z)), True), 123, 1)
        for start, stop in runs:
            length = (stop - start) * sx
            if not (80 < length < 190 if vertical else 130 < length < 790):
                continue
            cx = (start + stop) // 2
            crop = image.crop((cx - 130, y - 53, cx + 130, y - 4))
            bounds = crop.point(lambda v: 255 if v < 146 else 0).getbbox()
            if not bounds:
                continue
            a, top, end, floor = bounds
            h = floor - top
            if not (
                14 <= h <= 34
                and abs(a + end - 260) < 0.67 * h
                and 1.7 * h < end - a < 4.45 * h
                and top >= 5
                and floor < 47
                and 0.10 * h <= 53 - floor <= 0.85 * h
            ):
                continue
            if not (_tip(ink, start, y, 1, h) and _tip(ink, stop - 1, y, -1, h)):
                continue
            tries += 1
            if tries > 5:
                return
            value = _digits(
                crop.crop((a - 5, top - 5, end + 5, floor + 3)), api, 4 if vertical else 5
            )
            if not value:
                continue
            figure = (
                x + (cx - 130 + a) * sx,
                t + (y - 53 + top) * sy,
                x + (cx - 130 + end) * sx,
                t + (y - 53 + floor) * sy,
            )
            line = (x + start * sx, t + y * sy, x + stop * sx, t + y * sy)
            if vertical:
                figure = _turned_box(figure, 270)
                line = _turned_box(line, 270)
            yield Word(value[0], *figure, value[1]), [round(v) for v in line]


def _reading(value, kind, label, caption, note):
    fig, line = value
    entry = dim._candidate(
        kind, label, fig, fig.text, "mm", "sheet_note", "ocr", note=note, ref=caption
    )
    if entry:
        entry["line_bbox"] = line
        entry["context"] = (
            "Read from a reduced gantry panel. Verify the endpoints, scale note and current clearance on the original."
        )
        if kind == "clearance":
            entry["rotate_ccw"] = 270
    return entry


def read(page, expected, words, engine):
    """Use text only for the unit note and the caption for each panel."""
    if not expected or not 15 <= len(words) <= 1900 or not (captions := _captions(words)):
        return []
    front, rear, truss = captions
    notes = dim.unit_notes(words, "layout")
    if len(notes) != 1 or notes[0]["unit"] != "mm":
        return []
    if not (panels := _panels(page, expected)):
        return []
    upper = [
        entry
        for entry in panels
        if entry[0][1] < front.cy - 120 < entry[0][3] and entry[0][2] - entry[0][0] > 420
    ]
    lower = [entry for entry in panels if front.cy < entry[0][1] < rear.cy - 145 < entry[0][3]]
    if len(upper) != 1 or not 1 <= len(lower) <= 2:
        return []
    api = engine()
    note = notes[0]
    results = []
    for top, region in [(True, upper), (False, lower)]:
        across = []
        height = []
        for box, size in region:
            image = _reduced(expected[size], size)
            if image is None:
                return []
            with image:
                for value in _figures(image, box, api, vertical=False):
                    fig, line = value
                    if not 8 < fig.cy - box[1] < 72:
                        continue
                    if (line[2] - line[0] > 410) != (not top and not truss):
                        continue
                    across.append(value)
                if not top:
                    for value in _figures(image, box, api, vertical=True):
                        fig, line = value
                        if line[3] < rear.cy and line[1] > front.cy + 45:
                            height.append(value)
        if len(across) != 1:
            continue
        if top:
            results.append(_reading(across[0], "width", "Front elevation sign width", front, note))
        else:
            kind, label = ("length", "Cantilever length") if truss else ("span", "Gantry span")
            results.append(_reading(across[0], kind, label, rear, note))
            _, rule = across[0]
            if len(height) == 1:
                _, down = height[0]
                if rule[0] < down[0] < rule[2] and 8 < down[1] - rule[1] < 150:
                    results.append(
                        _reading(
                            height[0],
                            "clearance",
                            "Vertical clearance in rear elevation",
                            rear,
                            note,
                        )
                    )
    return list(filter(None, results))
