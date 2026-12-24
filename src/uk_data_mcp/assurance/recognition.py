"""Spatial and OCR evidence, used only in the time-limited document subprocess."""

from __future__ import annotations

import base64
import io
import os
from contextlib import chdir, closing

from PIL import Image, ImageDraw, ImageFilter

from .title_block import (
    Word,
    ambiguous_ocr_number,
    anchors,
    recognise,
    scan_warnings,
    status_hits,
    status_warnings,
    words_from_glyphs,
)

# Coordinates for every format use the visible page, top left to bottom right.
CORNER = (780, 610, 1000, 1000)
FOOT = (580, 880, 1000, 1000)
DETAIL = (780, 850, 1000, 985)
LOWER = (510, 875, 1000, 955)
WIDE = (450, 740, 1000, 1000)
MAX_PIXELS = 72_000_000
MAX_OCR_PAGES = 4
MAX_PREVIEWS = 5
MAX_GLYPHS = 80000


def transform(rect, bounds, rotation):
    """Convert PDF user space to displayed page coordinates, including non-zero crop origins."""
    left, bottom, right, top = bounds
    x1, y1, x2, y2 = rect
    x0, r = (x1 - left) / (right - left), (x2 - left) / (right - left)
    t, b = (top - y2) / (top - bottom), (top - y1) / (top - bottom)
    if rotation == 90:
        x0, t, r, b = 1 - b, x0, 1 - t, r
    elif rotation == 180:
        x0, t, r, b = 1 - r, 1 - b, 1 - x0, 1 - t
    elif rotation == 270:
        x0, t, r, b = t, 1 - r, b, 1 - x0
    return (1000 * x0, 1000 * t, 1000 * r, 1000 * b)


def _glyphs(page):
    import pypdfium2 as pdf

    bounds = page.get_bbox()
    rotation = page.get_rotation()
    chars = []
    with closing(page.get_textpage()) as text:
        if text.count_chars() > MAX_GLYPHS:
            raise ValueError("Too many glyphs")
        for i in range(text.count_chars()):
            char = chr(pdf.raw.FPDFText_GetUnicode(text, i))
            if not char.isprintable() or char.isspace():
                continue
            try:
                x, y, r, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
            except pdf.PdfiumError:
                continue
            if 430 <= x < r <= 1001 and 530 <= y < b <= 1001 and b - y < 70:
                chars.append(Word(char, x, y, r, b))
                if len(chars) > 12000:
                    raise ValueError("Dense title area")
    w, h = page.get_size()
    return chars, h / w


def region(source, rect, edge=6000):
    """Render only the requested crop. Never rasterise a sheet at its native physical scale."""
    x0, t, r, b = (v / 1000 for v in rect)
    if not (0 <= x0 < r <= 1 and 0 <= t < b <= 1):
        raise ValueError("Outside page")
    if isinstance(source, Image.Image):
        w, h = source.size
        patch = source.crop((round(x0 * w), round(t * h), round(r * w), round(b * h))).convert("L")
        scale = edge / max(w, h)
        return patch.resize((max(1, int(scale * w * (r - x0))), max(1, int(scale * h * (b - t)))))
    w, h = source.get_size()
    if not (1 < w < 100000 and 1 < h < 100000) or not 0.12 < w / h < 9:
        raise ValueError("Unsupported page")
    if edge**2 * (r - x0) * (b - t) > 5_000_000:
        raise ValueError("Crop too large")
    with closing(
        source.render(
            scale=edge / max(w, h),
            crop=(x0 * w, (1 - b) * h, (1 - r) * w, t * h),
            grayscale=True,
            may_draw_forms=False,
            draw_annots=True,
        )
    ) as bmp:
        return bmp.to_pil().copy()


def tess_words(api, img, rect, mode=11):
    x0, t, r, b = rect
    sx, sy = (r - x0) / img.width, (b - t) / img.height
    api.SetPageSegMode(mode)
    api.SetImage(img)
    api.SetSourceResolution(250)
    api.Recognize()
    result = []
    for line in api.GetTSVText(0).splitlines():
        cols = line.split("\t")
        if len(cols) != 12 or cols[0] != "5" or not (0 < len(cols[-1]) <= 100):
            continue
        x, y, w, h = map(int, cols[6:10])
        if w > 0 and h > 0:
            result.append(
                Word(
                    cols[-1],
                    x0 + x * sx,
                    t + y * sy,
                    x0 + (x + w) * sx,
                    t + (y + h) * sy,
                    round(float(cols[10])),
                )
            )
        if len(result) >= 1000:
            raise ValueError("Dense OCR area")
    return result


def component_pass(api, im, words):
    """Re-segment a multi-cell number below the detected label, before the revision column."""
    ids, revs, _ = anchors(words)
    x0, t, r, b = CORNER
    for label in ids:
        if label.token in ("DRAWING", "DRAWI"):
            continue
        right = [w for w in revs if abs(w.cy - label.cy) < 6 and w.left > label.right]
        if not right:
            continue
        end = min(w.left for w in right)
        nearby = [
            w for w in words if label.left - 4 < w.cx < end and label.cy < w.cy < label.cy + 36
        ]
        if sum(w.token in {"LOCATION", "ROLE", "TYPE", "ORIGINATOR", "VOLUME"} for w in nearby) < 2:
            continue
        rect = (
            max(x0, label.left - 2),
            max(t, label.top - 1),
            min(r, end - 2),
            min(b, label.top + 30),
        )
        x, y, u, v = rect
        if u - x < 30 or v - y < 12:
            continue
        patch = im.crop(
            (
                round((x - x0) * im.width / (r - x0)),
                round((y - t) * im.height / (b - t)),
                round((u - x0) * im.width / (r - x0)),
                round((v - t) * im.height / (b - t)),
            )
        )
        return tess_words(api, patch.resize((2 * patch.width, 2 * patch.height)), rect, 6)
    return []


def _turned_box(box, turn):
    """Return a box on the supplied sheet, before our reading rotation."""
    x, y, r, b = box
    if turn == 90:
        return [1000 - b, x, 1000 - y, r]
    if turn == 270:
        return [y, 1000 - r, b, 1000 - x]
    raise ValueError("Unsupported reading rotation")


def _sideways(source, api):
    """Read sideways landscape scans stored on portrait pages. Keep page coordinates."""
    width, height = source.size if isinstance(source, Image.Image) else source.get_size()
    if height < 1.13 * width:
        return [], []
    rect = (680, 790, 1000, 1000)
    for angle, rotation in ((90, Image.Transpose.ROTATE_90), (270, Image.Transpose.ROTATE_270)):
        patch = region(source, _turned_box(rect, angle), 6000)
        if patch.getextrema()[0] >= 244:
            continue
        upright = patch.transpose(rotation).filter(ImageFilter.GaussianBlur(1.05))
        words = tess_words(api, upright, rect)
        readings = recognise(words, "ocr")
        # No guessing orientation from a stray revision or note alone.
        if any(h["key"] == "drawing_id" and h["confidence"] >= 80 for h in readings):
            for item in readings:
                item["bbox"] = _turned_box(item["bbox"], angle)
                item["rotate_ccw"] = angle
            return readings, [*scan_warnings(words), "check_orientation"]
    return [], []


def scan(source, api):
    im = region(source, CORNER)
    words = tess_words(api, im, CORNER) if im.getextrema()[0] < 244 else []
    hits = recognise(words, "ocr", component_pass(api, im, words))
    warnings = scan_warnings(words)

    def has(name):
        return any(v["key"] == name for v in hits)

    def inspect(rect, edge):
        patch = region(source, rect, edge)
        if patch.getextrema()[0] >= 244:
            return []
        extra = tess_words(api, patch, rect)
        warnings.extend(scan_warnings(extra))
        for item in recognise(extra, "ocr"):
            if not any((x["key"], x["value"]) == (item["key"], item["value"]) for x in hits):
                hits.append(item)
        return extra

    if not has("drawing_id"):
        # First try small labels at higher resolution, then a wide footer.
        # A wide template starting outside this crop must not contribute a
        # truncated revision. A complete drawing heading is required.
        fine = inspect(DETAIL, 8500)
        if not has("drawing_id"):
            wide = inspect(WIDE, 5200)
            if not has("drawing_id"):
                # Re-read compact divided blocks within a tighter crop.
                labels = anchors(words)[0] + anchors(fine)[0] + anchors(wide)[0]
                headings = [
                    w for w in labels if w.top > 865 and w.token not in ("DRAWING", "DRAWI")
                ]
                if headings and any(
                    w.token in {"ORIGINATOR", "VOLUME", "LOCATION"} for w in words + wide + fine
                ):
                    name = min(headings, key=lambda w: w.left)
                    if name.left < 740:
                        inspect(LOWER, 9500)
                    else:
                        x = max(0, round(name.left) - 8)
                        y = max(0, round(name.cy) - 8)
                        inspect((x, y, min(1000, x + 170), min(1000, y + 49)), 8400)
    if not hits:
        rotated, flagged = _sideways(source, api)
        if rotated:
            hits = rotated
            warnings.extend(flagged)
    if has("drawing_id") and not has("document_type") and "check_orientation" not in warnings:
        # Older record stamps are often to the left of the drawing number.
        foot = tess_words(api, region(source, FOOT), FOOT)
        hits.extend(status_hits(foot, anchors(foot)[2], "ocr"))
        warnings.extend(status_warnings(foot))
    if any(item["key"] == "drawing_id" and ambiguous_ocr_number(item["value"]) for item in hits):
        warnings.append("check_ocr_number")
        hits = [item for item in hits if item["key"] != "drawing_id"]
    if "check_ocr_revision" in warnings:
        hits = [item for item in hits if item["key"] != "revision"]
    return hits, sorted(set(warnings))


def preview(source, rect, turn=0):
    """A small lossless visual reference from a single value, with the value outlined."""
    x0, t, r, b = rect
    if r <= x0 or b <= t:
        return None
    crop = (max(0, x0 - 9), max(0, t - max(12, b - t)), min(1000, r + 9), min(1000, b + 6))
    img = region(source, crop)
    img.thumbnail((150, 760) if turn else (760, 150))
    img = img.convert("RGB")
    x, y, u, v = crop
    sx, sy = img.width / (u - x), img.height / (v - y)
    ImageDraw.Draw(img).rectangle(
        ((x0 - x) * sx - 2, (t - y) * sy - 2, (r - x) * sx + 2, (b - y) * sy + 2),
        outline="#00736b",
        width=2,
    )
    if turn:
        img = img.transpose(Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    if buf.tell() > 44000:
        # Keep a dense background legible at reduced resolution.
        img.thumbnail((474, 96))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
    if buf.tell() <= 44000:
        return base64.b64encode(buf.getvalue()).decode("ascii")


class Reader:
    """One short-lived instance per bundle. Never reuse an OCR engine between requests."""

    def __init__(self):
        self.api = None
        self.remaining = MAX_OCR_PAGES
        self.previews = MAX_PREVIEWS
        self.version = None

    def engine(self):
        if self.api is None:
            os.environ["OMP_THREAD_LIMIT"] = "1"
            import tessdata
            import tesserocr

            # A relative model path supports Unicode Windows user directories.
            # This single-threaded worker restores its cwd before reading a sheet.
            with chdir(tessdata.data_path()):
                self.api = tesserocr.PyTessBaseAPI(path="./", lang="eng", psm=11)
            self.version = tesserocr.tesseract_version().splitlines()[0]
        return self.api

    def examine(self, source, *, allow_ocr, show):
        hits = []
        issues = []
        ocr = None
        raster = isinstance(source, Image.Image)
        if not raster:
            glyphs, aspect = _glyphs(source)
            words = words_from_glyphs(glyphs, aspect)
            hits = recognise(words, "layout")
            # A narrow gap between two columns can merge a location and a type.
            # Retry only a labelled component table and require a complete code.
            if not any(h["key"] == "drawing_id" for h in hits) and any(
                w.token == "ORIGINATOR" for w in words
            ):
                tighter = words_from_glyphs(glyphs, aspect, spacing=0.08)
                hits.extend(
                    h
                    for h in recognise(tighter, "layout")
                    if h["label"] == "Drawing number (components)"
                )
            issues.extend(status_warnings(words))
        if not hits and allow_ocr:
            if self.remaining <= 0:
                issues.append("ocr_page_limit")
            else:
                self.remaining -= 1
                try:
                    api = self.engine()
                    ocr = self.version
                except (ImportError, OSError, RuntimeError, ValueError):
                    issues.append("ocr_unavailable")
                else:
                    try:
                        hits, warnings = scan(source, api)
                        issues.extend(v for v in warnings if v not in issues)
                        if not hits:
                            issues.append("ocr_no_title_block")
                    except Exception:
                        issues.append("ocr_unreadable")
        if hits:
            issues.append("verify_title_block")
        if show:
            for result in hits:
                if self.previews <= 0:
                    break
                try:
                    view = preview(source, result["bbox"], result.get("rotate_ccw", 0))
                except Exception:
                    continue
                if view:
                    result["preview_png"] = view
                    self.previews -= 1
        return {"hits": hits, "issues": issues, "ocr": ocr}
