"""Locate print on small bridge drawings inside reports for the archive check.

Read the rendered page, including its masks, overlays and annotations. A title,
repeated file reference or local caption is a visual lead only. The reader never
uses scale, assumes units for a dimension chain, or changes assurance fields.
"""

from __future__ import annotations

import io
import math
import re
from contextlib import closing

from PIL import Image, ImageFilter, ImageOps

from .assurance import recognition as ocr
from .assurance.ruled_scans import bands, profile
from .assurance.title_block import bbox, join, lines
from .bridge_check.linework import punctuation

_REFERENCE = re.compile(r"(?<![\w./-])\d{1,5}/[A-Z]{2,6}(?:/\d{2,7}){2,5}(?![\w./-])", re.ASCII)
_BRIDGES = {"BRIDGE", "OVERBRIDGE", "UNDERBRIDGE", "FOOTBRIDGE", "VIADUCT"}
_DECIMAL = re.compile(r"(?:0|[1-9][0-9]?)\.[0-9]{1,2}m")
_PLOTTED_CODE = re.compile(r"[A-Z]{2,6}/[A-Z]{1,4}/[0-9]{2,6}/[A-Z]{2,6}/[0-9]{3,6}")


def _colour_strips(data, page):
    """Some textless CAD plots encode a logo as hundreds of tiny RGB rows.

    Require a flat plot with no fonts, forms, annotations, shading or external
    images. Check every inline row before allowing just the title crops.
    Never relax the render limits for the main reader or a full-sheet search.
    """
    import pypdf
    import pypdfium2 as pdf

    w, h = page.get_size()
    if not (1.2 <= w / h <= 1.65 and 91 <= pdf.raw.FPDFPage_CountObjects(page) <= 30_000):
        return False
    with pypdf.PdfReader(io.BytesIO(data), strict=True) as parsed:
        if len(parsed.pages) != 1:
            return False
        sheet = parsed.pages[0]
        if (
            set(sheet)
            - {"/Type", "/Contents", "/Resources", "/MediaBox", "/CropBox", "/Rotate", "/Parent"}
            or "/Resources" not in sheet
            or set(sheet["/Resources"]) - {"/ExtGState", "/ProcSet"}
        ):
            return False
        resources = sheet["/Resources"]
        states = resources["/ExtGState"] if "/ExtGState" in resources else {}
        if len(states) > 4 or any(set(v.get_object()) - {"/Type", "/OPM"} for v in states.values()):
            return False
        stream = sheet.get_contents()
        if stream is None or len(stream.get_data()) > 4 * 1024**2:
            return False
        expected = stream.get_data().count(b"BI\n")
        if not 91 <= expected <= 512:
            return False
    total = count = 0
    for obj in page.get_objects():
        if obj.type == pdf.raw.FPDF_PAGEOBJ_PATH:
            continue
        if obj.type != pdf.raw.FPDF_PAGEOBJ_IMAGE or obj.container is not None:
            return False
        count += 1
        w, h = obj.get_px_size()
        total += w * 3
        if count > expected or h != 1 or not 1 <= w <= 128 or total > 64 * 1024:
            return False
        info = obj.get_metadata()
        if (
            info.colorspace != pdf.raw.FPDF_COLORSPACE_DEVICERGB
            or info.bits_per_pixel != 24
            or obj.get_filters()
            or len(obj.get_data()) != w * 3
        ):
            return False
    return count == expected


def _plot_cell(words):
    codes = [w for w in words if _PLOTTED_CODE.fullmatch(w.text)]
    if len(codes) != 1 or codes[0].confidence < 80:
        return None
    value = codes[0]
    if any(
        w is not value
        and abs(w.cy - value.cy) < value.height * 0.45
        and max(w.left - value.right, value.left - w.right) < value.height
        for w in words
    ):
        return None
    headings = [
        (a, b)
        for a, b in zip(words, words[1:], strict=False)
        if a.text.lower() == "drawing"
        and b.text.lower() == "number"
        and min(a.confidence, b.confidence) >= 75
        and abs(a.cy - b.cy) < 2
        and 0 <= b.left - a.right < 6
        and 0 < value.top - max(a.bottom, b.bottom) < 12
        and -1 < value.left - a.left < 15
    ]
    return value if len(headings) == 1 else None


def _plot_revision(words, code):
    headings = [w for w in words if w.text.lower() == "rev" and w.left > code.right]
    if len(headings) != 1 or headings[0].confidence < 88:
        return
    label = headings[0]
    values = [w for w in words if abs(w.cx - label.cx) < 8 and abs(w.cy - code.cy) < 5]
    if len(values) == 1:
        v = values[0]
        if (
            re.fullmatch(r"[0-9]{1,2}", v.text)
            and v.confidence >= 85
            and abs(v.cx - label.cx) < 3
            and 0 < v.top - label.bottom < 10
            and abs(v.cy - code.cy) < 2
        ):
            return v


def _plot_pair(page, api):
    """Require the literal code under both headings at two raster scales."""
    cells = []
    revisions = []
    for rect in ((12, 12, 200, 75), (815, 899, 997, 961)):
        for edge in (4800, 6000):
            with ocr.region(page, rect, edge) as tile:
                words = ocr.tess_words(api, tile, rect)
            code = _plot_cell(words)
            if not code or (cells and code.text != cells[0].text):
                return
            x, y, r, b = rect
            if not (
                x + 2 < code.left < code.right < r - 2 and y + 2 < code.top < code.bottom < b - 2
            ):
                return
            if edge == 6000 and max(abs(code.cx - cells[-1].cx), abs(code.cy - cells[-1].cy)) > 2:
                return
            cells.append(code)
            if x > 500:
                revisions.append(_plot_revision(words, code))
    result = {
        "number": {
            "method": "repeated_number",
            "page": 1,
            "source_text": cells[0].text,
            "bbox": bbox(cells[0]),
            "repeat_bbox": bbox(cells[2]),
        }
    }
    a, b = revisions
    if a and b and a.text == b.text and max(abs(a.cx - b.cx), abs(a.cy - b.cy)) < 2:
        result["revision_lead"] = {
            "method": "cell_ocr",
            "page": 1,
            "source_text": a.text,
            "bbox": bbox(a),
        }
    return result


def inspect_plotted_title(data, page, reader, result):
    """Only handle colour plots that the ordinary image budget declined."""
    import pypdfium2 as pdf

    from .assurance import _pdf_worker as limits

    if not reader or not 91 <= pdf.raw.FPDFPage_CountObjects(page) <= 30_000:
        return False
    try:
        limits._large_image(page)
        return False
    except limits.RasterLimit:
        if not _colour_strips(data, page):
            return False
    result["issues"].extend(("check_cad_strips", "plot_titles_only", "no_full_scan"))
    try:
        result.update(_plot_pair(page, reader.engine()) or {})
    except (ImportError, OSError, RuntimeError):
        result["issues"].append("ocr_unavailable")
    except ocr._TimeLimit:
        result["issues"].append("ocr_time_limit")
    except ocr._DenseArea:
        result["issues"].append("inset_search_limit")
    return True


def _codes(text):
    values = _REFERENCE.findall(text)
    if len(values) == 2 and values[0] == values[1]:
        return values[0]


def _reference(page, api, code):
    # Two identical text strings are insufficient. Check both visible locations,
    # including the complete heading above the number on the first one.
    upper = (750, 10, 998, 109)
    lower = (751, 900, 997, 990)
    locations = []
    for rect in (upper, lower):
        with ocr.region(page, rect, 4500) as tile:
            words = ocr.tess_words(api, tile, rect, 11)
        hits = [w for w in words if w.text == code and w.confidence >= 80]
        if len(hits) != 1 or any(w.text != code and _REFERENCE.fullmatch(w.text) for w in words):
            return
        if rect == upper:
            labels = [
                (w, v)
                for row in lines(words)
                for w, v in zip(row, row[1:], strict=False)
                if w.text.lower() == "drawing"
                and v.text.lower() == "number"
                and min(w.confidence, v.confidence) >= 85
                and 0 < v.left - w.right < 8
                and 0 < hits[0].top - max(v.bottom, w.bottom) < 32
                and 0 <= hits[0].left - w.left < 92
            ]
            if len(labels) != 1:
                return
        locations.append(bbox(hits[0]))
    return {
        "page": 1,
        "method": "repeated_number",
        "source_text": code,
        "bbox": locations[0],
        "repeat_bbox": locations[1],
    }


def _frame(page):
    """Identify one unrotated, uncropped report image in a supported size range."""
    import pypdfium2 as pdf

    if page.get_rotation():
        return
    frames = []
    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        box = ocr.transform(obj.get_bounds(), page.get_bbox(), 0)
        x, y, r, b = box
        w, h = obj.get_px_size()
        if (r - x) * (b - y) < 300_000:
            continue
        sx, skew, tilt, sy, *_ = obj.get_matrix().get()
        if (
            obj.container is not None
            or skew
            or tilt
            or sx <= 0
            or sy <= 0
            or not 0 < x < r < 1000
            or not 0 < y < b < 1000
            or not 440 <= min(w, h) <= max(w, h) <= 2200
            or w * h > 3_200_000
            or not 1.14 <= max(w, h) / min(w, h) <= 1.85
            or not 0.97 <= (sx / sy) / (w / h) <= 1.03
        ):
            return
        frames.append((box, obj.get_bounds(), (w, h)))
    if len(frames) == 1:
        return frames[0]


def _render(page, bounds, size):
    # Keep the original sampling grid where possible. Smoothing can erase the dot
    # in a six-pixel-high decimal. Never read an unmasked embedded image object.
    x, y, r, b = bounds
    left, bottom, right, top = page.get_bbox()
    w, h = size
    scale = min(w / (r - x), h / (b - y))
    if scale * max(page.get_size()) > 4600:
        return
    with closing(
        page.render(
            scale=scale,
            grayscale=True,
            no_smoothimage=True,
            draw_annots=True,
            may_draw_forms=False,
            crop=(x - left, y - bottom, right - r, top - b),
        )
    ) as bmp:
        if abs(bmp.width - w) <= 4 and abs(bmp.height - h) <= 4:
            return bmp.to_pil().copy()


def _map(area, size, box, clockwise=False):
    """Map an OCR box on the patch back to the displayed page in thousandths."""
    x, y, r, b = area
    w, h = size
    a, t, u, z = box
    if clockwise:
        a, t, u, z = t, h - u, z, h - a
    if not (0 <= a < u <= w and 0 <= t < z <= h):
        raise ValueError("Outside report image")
    return [
        math.floor(x + a * (r - x) / w),
        math.floor(y + t * (b - y) / h),
        math.ceil(x + u * (r - x) / w),
        math.ceil(y + z * (b - y) / h),
    ]


def _names(words):
    for row in lines(words):
        for i, word in enumerate(row):
            if word.text.rstrip(".") not in _BRIDGES or word.confidence < 76:
                continue
            run = [word]
            for other in reversed(row[:i]):
                if not (
                    re.fullmatch("[A-Z]{3,22}", other.text)
                    and other.confidence >= 86
                    and 0 < run[0].left - other.right <= 1.7 * word.height
                    and abs(other.cy - word.cy) < 0.42 * word.height
                ):
                    break
                run.insert(0, other)
            if 2 <= len(run) <= 5:
                yield join(run)


def _caption(image, api, area):
    w, h = image.size
    if w > 1450:
        return
    rect = tuple(round(v * n) for v, n in zip((0.14, 0.89, 0.90, 0.998), (w, h) * 2, strict=True))
    patch = image.crop(rect)
    candidates = []
    for factor in (4, 5):
        size = tuple(a * factor for a in patch.size)
        with patch.resize(size, Image.Resampling.LANCZOS) as tile:
            found = list(_names(ocr.tess_words(api, tile, rect, 11)))
        if len(found) != 1:
            return
        candidates.append(found[0])
    a, b = candidates
    if (
        a.text.rstrip(".") == b.text.rstrip(".")
        and max(a.confidence, b.confidence) >= 88
        and max(abs(a.cx - b.cx), abs(a.cy - b.cy)) < 3
    ):
        return {
            "method": "caption_ocr",
            "page": 1,
            "source_text": a.text.rstrip("."),
            "bbox": _map(area, image.size, (a.left, a.top, a.right, a.bottom)),
        }


def _strips(view):
    """Look just above short straight rules for multiple groups of small glyphs."""
    w, h = view.size
    mask = view.point(lambda v: 255 if v < 169 else 0)
    data = mask.tobytes()
    for index, match in enumerate(re.finditer(rb"\xff{92,}", data)):
        if index >= 4000:
            raise ocr._DenseArea("Too many strokes")
        y, a = divmod(match.start(), w)
        r = a + match.end() - match.start()
        if not (11 <= y < h - 2 and 1 < a < r < w - 2 and r - a <= 240):
            continue
        if sum(data[match.start() - w + 4 : match.end() - w - 4]) > (r - a) * 80:
            continue
        strip = view.crop((a + 9, y - 9, r - 9, y)).point(lambda v: 255 if v < 155 else 0)
        cols = profile(strip, True)
        if (
            9 <= len(bands(cols, 16)) <= 55
            and len(bands(cols, 16, 2)) >= 3
            and 20 <= max(profile(strip)) < 200
        ):
            yield a, y, r


def _read(view, api, line, height, factor, sharpen):
    a, y, r = line
    rect = (a + 9, y - height, r - 9, y)
    tile = view.crop(rect)
    tile = tile.resize((tile.width * factor, tile.height * factor), Image.Resampling.LANCZOS)
    tile = ImageOps.autocontrast(tile, cutoff=(0.5, 0.1))
    if sharpen:
        tile = tile.filter(ImageFilter.UnsharpMask(2, 125, 2))
    pad = 18 / factor
    pos = (rect[0] - pad, rect[1] - pad, rect[2] + pad, rect[3] + pad)
    words = ocr.tess_words(api, ImageOps.expand(tile, 18, 255), pos, 7)
    if len(words) < 2:
        return
    value, label = words[:2]
    if (
        _DECIMAL.fullmatch(value.text)
        and value.confidence >= 88
        and float(value.text[:-1]) > 0
        and label.text.lower() == "wide"
        and label.confidence >= 80
        and 0 < label.left - value.right <= value.height
        and abs(value.cy - label.cy) <= 0.3 * value.height
        and rect[0] + 1 < value.left < value.right < label.right < rect[2] - 1
        and rect[1] < value.top < value.bottom <= y
        and rect[1] <= label.top < label.bottom <= y
        and min(value.height, label.height) >= 4
    ):
        return value, label


def _dot(view, box, text):
    # Require a separate, low ink cluster at the exact decimal position on
    # two enlargements. Never repair a missing point or infer a unit.
    crop = view.crop(box)
    for scale in (5, 7):
        size = tuple(n * scale for n in crop.size)
        tile = crop.resize(size, Image.Resampling.LANCZOS)
        bounds = tile.point(lambda v: 255 if v < 153 else 0).getbbox()
        if not bounds:
            return False
        tile = tile.crop(bounds)
        if not any(
            punctuation(tile.point(lambda v: 0 if v < level else 255), (0, 0, *tile.size), text)
            for level in (140, 155)
        ):
            return False
    return True


def _width(image, view, api, area, clockwise, rule):
    votes = []
    for params in ((11, 5, False), (10, 6, True), (11, 7, True)):
        if not (pair := _read(view, api, rule, *params)):
            return
        votes.append(pair)
    value, label = votes[0]
    box = tuple(round(c) for c in (value.left, value.top, value.right, value.bottom))
    if any(
        other.text != value.text
        or max(abs(a.cx - b.cx) + abs(a.cy - b.cy) for a, b in ((value, other), (label, word))) > 2
        for other, word in votes[1:]
    ) or not _dot(view, box, value.text):
        return
    return {
        "method": "caption_ocr",
        "page": 1,
        "source_text": f"{value.text} {label.text}",
        "bbox": _map(area, image.size, box, clockwise),
        "label_bbox": _map(
            area,
            image.size,
            (value.left, min(value.top, label.top), label.right, max(value.bottom, label.bottom)),
            clockwise,
        ),
        "rotate_ccw": 270 if clockwise else 0,
    }


def _scan(page, reader, result, frame):
    area, bounds, size = frame
    img = _render(page, bounds, size)
    if img is None:
        return
    with img:
        result["inset"] = {
            "bbox": [round(n) for n in area],
            "source_pixels": list(size),
            "page": 1,
        }
        if img.height > img.width:
            # The old Agency format often put a landscape sheet sideways in a
            # portrait report. Offer both orientations without choosing an issue.
            result["issues"].append("check_orientation")
            result["inset"]["corners"] = [
                {"page": 1, "rotate_ccw": 270, "bbox": _map(area, (100, 100), (77, 0, 99, 29))},
                {"page": 1, "rotate_ccw": 90, "bbox": _map(area, (100, 100), (1, 71, 23, 100))},
            ]
            return
        api = reader.engine()
        if name := _caption(img, api, area):
            result["caption"] = name
        for clockwise in (False, True):
            with img.transpose(Image.Transpose.ROTATE_270) if clockwise else img.copy() as view:
                for i, rule in enumerate(_strips(view)):
                    if i >= 8:
                        result["issues"].append("inset_search_limit")
                        break
                    if value := _width(img, view, api, area, clockwise, rule):
                        result.setdefault("printed_leads", []).append(value)
        if not (result.get("printed_leads") or result.get("caption")):
            from . import _short_stamp

            if frame_box := _short_stamp.embedded(img, api):
                result["stamp"] = {
                    "method": "inset_ocr",
                    "page": 1,
                    "source_text": "AS BUILT",
                    "bbox": _map(area, img.size, frame_box),
                }


def inspect(page, layer, reader, result):
    """Called in the bounded worker after validating the PDF and image budget."""
    if not 1 <= layer.count_chars() <= 6000:
        return
    text = layer.get_text_bounded()
    try:
        from . import _survey_figures

        _survey_figures.inspect(page, reader, result, _render)
        if "inset" in result or not re.search(r"\b(?:bridge|structure|drawing)s?\b", text, re.I):
            return
        if code := _codes(text):
            if reading := _reference(page, reader.engine(), code):
                result["number"] = reading
                return
        if frame := _frame(page):
            _scan(page, reader, result, frame)
    except (ImportError, RuntimeError, OSError):
        result["issues"].append("ocr_unavailable")
    except ocr._DenseArea:
        result["issues"].append("inset_search_limit")
