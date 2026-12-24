"""Spatial and OCR evidence, used only in the time-limited document subprocess."""

from __future__ import annotations

import base64
import io
import math
import os
import re
from contextlib import chdir, closing

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import dimensions as dim
from .title_block import (
    Word,
    ambiguous_ocr_number,
    anchors,
    conflicts_with_history,
    drawing_number,
    recognise,
    reliable,
    revision,
    scan_warnings,
    status_hits,
    status_warnings,
    uncertain_stamp,
    words_from_glyphs,
)
from .title_block import hit as title_hit

# Coordinates for every format use the visible page, top left to bottom right.
CORNER = (780, 610, 1000, 1000)
FOOT = (580, 822, 1000, 1000)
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
            if -1 <= x < r <= 1001 and -1 <= y < b <= 1001 and b - y < 70:
                chars.append(Word(char, x, y, r, b))
    w, h = page.get_size()
    return chars, h / w


def region(source, rect, edge=6000):
    """Render only the requested crop. Never rasterise a sheet at its native physical scale."""
    x0, t, r, b = (v / 1000 for v in rect)
    if not (0 <= x0 < r <= 1 and 0 <= t < b <= 1):
        raise ValueError("Outside page")
    if edge**2 * (r - x0) * (b - t) > 5_000_000:
        raise ValueError("Crop too large")
    if isinstance(source, Image.Image):
        w, h = source.size
        patch = source.crop((round(x0 * w), round(t * h), round(r * w), round(b * h))).convert("L")
        scale = edge / max(w, h)
        return patch.resize((max(1, int(scale * w * (r - x0))), max(1, int(scale * h * (b - t)))))
    w, h = source.get_size()
    if not (1 < w < 100000 and 1 < h < 100000) or not 0.12 < w / h < 9:
        raise ValueError("Unsupported page")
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


def enhance(img):
    """Flatten a varying paper background, stretching faint ink without binary thresholding."""
    paper = img.copy()
    paper.thumbnail((65, 65))
    paper = paper.filter(ImageFilter.MaxFilter(5)).resize(img.size, Image.Resampling.BILINEAR)
    grey = ImageChops.subtract(img, paper, offset=255)
    # A very small fraction of dust must not consume the entire contrast range.
    counts = grey.histogram()
    ink = 0
    for level, freq in enumerate(counts):
        ink += freq
        if ink > grey.width * grey.height * 0.001:
            break
    lo = min(level, 239)
    return grey.point([max(0, round(255 * (i - lo) / (255 - lo))) for i in range(256)])


def deskew(img):
    """Find a near-horizontal ruling using projection sharpness in a small copy."""
    small = ImageOps.invert(img)
    small.thumbnail((640, 360))
    if min(small.size) < 35:
        return 0

    def score(angle):
        sample = small.rotate(angle, resample=Image.Resampling.BILINEAR)
        rows = sample.resize((1, sample.height), Image.Resampling.BOX).tobytes()
        return sum(v * v for v in rows[3:-3])

    initial = score(0)
    if not initial:
        return 0
    strongest = max(range(-6, 7), key=lambda x: score(x / 2)) / 2
    if not strongest or score(strongest) < initial * 1.09:
        return 0
    return max([strongest + i / 10 for i in (-2, -1, 0, 1, 2)], key=score)


def restore_box(box, rect, size, angle):
    """Enclose all corners on the unmodified image, even for a non-square crop."""
    x, y, r, b = box
    left, t, u, v = rect
    sx, sy = (u - left) / size[0], (v - t) / size[1]
    cx, cy = (u + left) / 2, (t + v) / 2
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    pts = [
        (cx + (a - cx) * ca - (z - cy) * sa * sx / sy, cy + (z - cy) * ca + (a - cx) * sa * sy / sx)
        for a in (x, r)
        for z in (y, b)
    ]
    xs, ys = zip(*pts)
    return [
        max(0, math.floor(min(xs))),
        max(0, math.floor(min(ys))),
        min(1000, math.ceil(max(xs))),
        min(1000, math.ceil(max(ys))),
    ]


def _footer_pair(words, stamps):
    """A degraded, stamped title cell may retain the large codes but lose the fine headings.

    Restrict this fallback to one isolated, structured number aligned with one
    revision beneath an explicit stamp. Require confirmation on a second pass.
    """
    if not stamps:
        return []
    codes = [
        w
        for w in words
        if w.left > 715
        and 845 < w.cy < 984
        and reliable(w, 80)
        and drawing_number(w.text)
        and re.fullmatch(r"[A-Z0-9_]{2,16}(?:-[A-Z0-9_]{1,18}){0,6}-\d{3,7}", w.text)
        and not ambiguous_ocr_number(w.text)
    ]
    if len(codes) != 1:
        return []
    code = codes[0]
    # A split prefix can leave a convincing but incomplete serial on two
    # different passes. Require clear space to the left of the number.
    if any(
        w is not code
        and w.token
        and -2 <= code.left - w.right < max(3, code.height * 0.85)
        and abs(w.cy - code.cy) <= 0.65 * max(code.height, w.height)
        for w in words
    ):
        return []
    short = code.text.count("-") == 1
    if short and not (
        re.fullmatch(r"[A-Z]{2,8}-\d{3,7}", code.text)
        and any(
            w.token == "NUMBER"
            and reliable(w, 65)
            and code.left <= w.left <= code.right
            and 0 < code.cy - w.cy < 24
            for w in words
        )
    ):
        return []
    stamps = [
        v
        for v in stamps
        if 6 < code.cy - v["bbox"][3] < (145 if short else 65)
        and code.left - 5 <= v["bbox"][0] <= code.right + (4 if short else 40)
    ]
    if not stamps:
        return []
    result = [title_hit("drawing_id", code, "Stamped title cell", "ocr")]
    values = [
        w
        for w in words
        if w.left > code.right
        and w.left > 905
        and abs(w.cy - code.cy) < 0.55 * max(w.height, code.height)
        and reliable(w, 80)
        and revision(w.text)
        and re.fullmatch(r"[A-Z]|\d\d|[A-Z]\d\d", w.text)
    ]
    if len(values) == 1:
        result.append(title_hit("revision", values[0], "Stamped title cell", "ocr"))
    return result


def _safe_stamps(reads, issues):
    """If any crop contains choices, keep only a distinct record mark."""
    if "check_status_options" not in issues:
        return reads
    return [h for h in reads if h["key"] != "document_type" or h.get("separate_mark")]


def _divided_pair(words):
    """A compact seven-part code and issue may survive where tiny headers do not.

    Require a visible divider, an aligned issue, and independent repeat
    readings. Never split off the trailing component as a revision.
    """
    codes = [
        w
        for w in words
        if w.left > 620
        and 845 < w.cy < 985
        and reliable(w, 85)
        and re.fullmatch(r"[A-Z0-9]{3,10}-(?:[A-Z0-9_]{1,14}-){5}\d{4,7}", w.text)
        and not ambiguous_ocr_number(w.text)
    ]
    if len(codes) != 1:
        return []
    code = codes[0]
    if any(
        w.token
        and abs(w.cy - code.cy) < 0.55 * code.height
        and -2 < code.left - w.right < max(9, 1.5 * code.height)
        for w in words
    ):
        return []
    issues = [
        w
        for w in words
        if 0 < w.left - code.right < 35
        and w.left > 865
        and reliable(w, 85)
        and abs(w.cy - code.cy) < 0.45 * code.height
        and 0.7 < w.height / code.height < 1.5
        and re.fullmatch(r"[ACFPS]\d{1,2}", w.text)
        and any(
            v.text == "|"
            and code.right <= v.cx <= w.left
            and v.top <= code.cy <= v.bottom
            and v.height > 1.2 * code.height
            for v in words
        )
    ]
    if len(issues) != 1:
        return []
    return [
        title_hit("drawing_id", code, "Divided title cell", "ocr"),
        title_hit("revision", issues[0], "Divided title cell", "ocr"),
    ]


def _in_context(reads, rect):
    """Require enough of the surrounding line to see a negation or trailing note."""
    left, top, right, bottom = rect
    result = []
    for hit in reads:
        if hit["key"] == "document_type":
            x, y, r, b = hit["bbox"]
            if (
                (left and x - left < max(19, min(38, 2.6 * (b - y))))
                or (right < 1000 and right - r < max(10, b - y))
                or (top and y - top < max(9, b - y))
                or (bottom < 1000 and bottom - b < 5)
            ):
                continue
        result.append(hit)
    return result


def rescue(source, api, hits, warnings, turn=0, initial=(), hints=None):
    """Retry missing fields on a wider or contrast-corrected footer, never overwrite a value."""
    present = {h["key"] for h in hits}
    if {"drawing_id", "revision"} <= present:
        return
    votes = {}
    observed = list(initial)
    stamped = "document_type" in present
    if stamped and initial and not turn:
        for h in _footer_pair(initial, [h for h in hits if h["key"] == "document_type"]):
            if h["key"] not in present:
                votes[h["key"]] = {h["value"]: [(CORNER, h)]}
    passes = [
        ((770, 820, 992, 979), 4100, "footer"),
        ((670, 840, 1000, 995), 7800, "footer"),
        ((590, 780, 996, 992), 4400, "footer"),
        ((430, 815, 1000, 995), 5700, "footer"),
        ((700, 820, 1000, 1000), 6600, "enhanced"),
    ]
    if stamped:
        passes.append(((750, 800, 1000, 980), 6800, "smooth"))
    if "drawing_id" not in present:
        passes.append((WIDE, 5200, "sharpen"))
    for rect, edge, treatment in passes:
        crop = region(source, _turned_box(rect, turn) if turn else rect, edge)
        if turn:
            crop = crop.transpose(
                Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270
            )
        if crop.getextrema()[0] >= 251:
            continue
        angle = 0
        if treatment != "footer":
            crop = enhance(crop)
            angle = deskew(crop) if treatment == "enhanced" else 0
            if angle:
                crop = crop.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)
            crop = crop.filter(
                ImageFilter.UnsharpMask(5, 190, 3)
                if treatment == "sharpen"
                else ImageFilter.GaussianBlur(1.1 if treatment == "smooth" else 0.8)
            )
        ws = tess_words(api, crop, rect)
        if hints is not None and not (stamped or angle or turn or hints):
            if hint := uncertain_stamp(ws):
                hints.append(hint)
        observed.extend(w for w in ws if w.top > 785 and w.confidence >= 55 and "-" in w.text)
        flags = scan_warnings(ws)
        warnings.extend(s for s in flags if s.startswith("check_status"))
        reads = _in_context(recognise(ws, "ocr"), rect)
        if "drawing_id" not in present and not any(h["key"] == "drawing_id" for h in reads):
            for item in _divided_pair(ws):
                if not any(x["key"] == item["key"] for x in reads):
                    reads.append(item)
        marks = _in_context(status_hits(ws, anchors(ws)[2], "ocr"), rect)
        contextual = marks or (
            [h for h in hits if h["key"] == "document_type"] if not (turn or angle) else []
        )
        for h in _footer_pair(ws, contextual):
            if not any(k["key"] == h["key"] for k in reads):
                reads.append(h)
        if marks and not any(r["key"] == "document_type" for r in reads):
            reads.extend(marks[:1])
        for item in reads:
            k, v = item["key"], item["value"]
            if (k in present and not item.get("separate_mark")) or item["confidence"] < 76:
                continue
            if k == "drawing_id" and (
                ambiguous_ocr_number(v)
                or not re.search(r"[-_/.]", v)
                or len(v) < 6
                or v.endswith("-")
                or re.search(r"-[A-Z]$", v)
                and v.count("-") >= 3
            ):
                continue
            if k == "revision" and ("check_ocr_revision" in flags or re.fullmatch("[A-Z]{2}", v)):
                continue
            if k == "revision" and any(old["key"] == "drawing_id" for old in hits):
                previous = {old["value"] for old in hits if old["key"] == "drawing_id"}
                if {r["value"] for r in reads if r["key"] == "drawing_id"} == previous:
                    item["matched_number"] = True
            if angle:
                item["bbox"] = restore_box(item["bbox"], rect, crop.size, angle)
                item["deskew_degrees"] = angle
            if turn:
                item["bbox"] = _turned_box(item["bbox"], turn)
                item["rotate_ccw"] = turn
            item["pass"] = treatment
            choices = votes.setdefault(k, {}).setdefault(v, [])
            if not choices or choices[-1][0] != rect:
                choices.append((rect, item))
    for key, candidates in votes.items():
        if len(candidates) != 1:
            warnings.append("check_ocr_conflict")
            continue
        items = [h for _, h in next(iter(candidates.values()))]
        best = max(items, key=lambda x: x["confidence"])
        if (
            key == "drawing_id"
            and best["label"] in {"Stamped title cell", "Divided title cell"}
            and not turn
        ):
            x, y, r, b = best["bbox"]
            if any(
                len(w.text) > len(best["value"])
                and (w.text.endswith(best["value"]) or w.text.startswith(best["value"]))
                and abs(w.cy - (y + b) / 2) <= max(5, b - y)
                and min(w.right, r) > max(w.left, x)
                for w in observed
            ):
                warnings.append("check_ocr_conflict")
                continue
        if (
            len(items) > 1
            or best.get("separate_mark")
            or (
                best.get("label") not in {"Stamped title cell", "Divided title cell"}
                and (
                    (best["confidence"] >= 90 and (key == "drawing_id" or "drawing_id" in present))
                    or (best.get("matched_number") and best["confidence"] >= 80)
                )
            )
        ):
            hits.append(best)
            present.add(key)


def scan_stamp(source, api, turn=0):
    """Search outside the number box, including stamps drawn as outlines over native text."""
    rect = (770, 543, 1000, 810)
    im = region(source, _turned_box(rect, turn) if turn else rect, 5200)
    if turn:
        im = im.transpose(Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270)
    if im.getextrema()[0] >= 250:
        return [], []
    im = ImageOps.autocontrast(im, cutoff=(0, 2)).filter(ImageFilter.GaussianBlur(0.83))
    words = tess_words(api, im, rect)
    stamps = _in_context(status_hits(words, anchors(words)[2], "ocr"), rect)
    flags = status_warnings(words)
    # Sparse-text mode can skip lettering inside a double-lined box.
    # Retry page segmentation by a revision table, but only accept a
    # two-line AS BUILT / DRAWING with a centred second line here.
    if (
        not stamps
        and not flags
        and any(w.token in {"BUILT", "AMENDMENT", "REVISION"} for w in words)
    ):
        detail = tess_words(api, im, rect, mode=3)
        flags.extend(status_warnings(detail))
        for candidate in _in_context(status_hits(detail, anchors(detail)[2], "ocr"), rect):
            left, top, right, bottom = candidate["bbox"]
            if candidate["confidence"] >= 70 and any(
                w.token in {"DRAWING", "DRAWINGS"}
                and reliable(w, 85)
                and abs(w.cx - (left + right) / 2) <= max(5, (right - left) * 0.22)
                and 0 < w.cy - bottom < 1.4 * (bottom - top)
                for w in detail
            ):
                stamps.append(candidate)
    for h in stamps:
        if turn:
            h["bbox"] = _turned_box(h["bbox"], turn)
            h["rotate_ccw"] = turn
        h["pass"] = "stamp"
    return stamps, sorted(set(flags))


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
        readings = _in_context(recognise(words, "ocr"), rect)
        # No guessing orientation from a stray revision or note alone.
        if any(h["key"] == "drawing_id" and h["confidence"] >= 80 for h in readings):
            for item in readings:
                item["bbox"] = _turned_box(item["bbox"], angle)
                item["rotate_ccw"] = angle
            return readings, [*scan_warnings(words), "check_orientation"]
    return [], []


def _rulings(image, fraction):
    rows = image.point(lambda p: 255 if p < 150 else 0).resize(
        (1, image.height), Image.Resampling.BOX
    )
    mask = bytes(int(x > 255 * fraction) for x in rows.tobytes())
    return [(m.start(), m.end()) for m in re.finditer(rb"\x01+", mask) if m.end() - m.start() <= 16]


def _framed_hint(source, api):
    """Locate damaged stamp text in wide ruled cells. Never sets document_type."""
    rect = (745, 770, 1000, 996)
    image = enhance(region(source, rect, 4000))
    width, height = image.size
    bars = _rulings(image, 0.28)
    if not 3 <= len(bars) <= 34:
        return
    attempts = 0
    for (u, top), (bottom, v) in zip(bars, bars[1:]):
        if not 24 <= bottom - top <= 100 or top > height * 0.7:
            continue
        band = image.crop((0, top, width, bottom))
        sides = _rulings(band.transpose(Image.Transpose.TRANSPOSE), 0.75)
        for (_, left), (right, _) in zip(sides, sides[1:]):
            if right - left < max(width * 0.33, 6 * band.height):
                continue
            if any(
                image.crop((left, y, right, b))
                .resize((1, 1), Image.Resampling.BOX)
                .getpixel((0, 0))
                >= 188
                for y, b in ((u, top), (bottom, v))
            ):
                continue
            if attempts >= 3:
                return
            attempts += 1
            box = (left + 2, top + 2, right - 2, bottom - 2)
            crop = ImageOps.expand(image.crop(box), border=6, fill=255)
            bounds = (
                rect[0] + (box[0] - 6) * 255 / width,
                rect[1] + (box[1] - 6) * 226 / height,
                rect[0] + (box[2] + 6) * 255 / width,
                rect[1] + (box[3] + 6) * 226 / height,
            )
            for mode in (6, 11):
                words = tess_words(api, crop, bounds, mode)
                hint = uncertain_stamp(words)
                if hint:
                    return hint


def _confirm_components(source, api, hit):
    """Verify a weak multi-cell serial. Do not correct glyphs by substitution."""
    x, y, r, b = hit["bbox"]
    rect = max(0, x - 42), max(0, y - 38), min(1000, r + 39), min(1000, b + 28)
    if (rect[2] - rect[0]) * (rect[3] - rect[1]) > 92000:
        return False
    for edge in (5100, 6900):
        img = enhance(region(source, rect, edge)).filter(ImageFilter.GaussianBlur(0.8))
        words = tess_words(api, img, rect)
        confirmed = [v for v in recognise(words, "ocr") if v["key"] == "drawing_id"]
        if not confirmed or any(
            v["value"] != hit["value"]
            or v["confidence"] < 70
            or max(abs(a - b) for a, b in zip(v["bbox"], hit["bbox"])) > 7
            for v in confirmed
        ):
            return False
    return True


def scan(source, api, hints=None):
    im = region(source, CORNER)
    words = tess_words(api, im, CORNER) if im.getextrema()[0] < 244 else []
    hits = _in_context(recognise(words, "ocr", component_pass(api, im, words)), CORNER)
    clipped = []
    if not any(h["key"] == "document_type" for h in hits):
        candidates = status_hits(words, anchors(words)[2], "ocr")
        hits.extend(_in_context(candidates, CORNER))
        clipped.extend(h for h in candidates if h not in hits)
    warnings = scan_warnings(words)
    if hints is not None and (hint := uncertain_stamp(words)):
        hints.append(hint)

    def has(name):
        return any(v["key"] == name for v in hits)

    def inspect(rect, edge):
        patch = region(source, rect, edge)
        if patch.getextrema()[0] >= 244:
            return []
        extra = tess_words(api, patch, rect)
        warnings.extend(scan_warnings(extra))
        candidates = recognise(extra, "ocr")
        valid = _in_context(candidates, rect)
        clipped.extend(h for h in candidates if h not in valid)
        for item in valid:
            if item.get("separate_mark") or not any(
                (x["key"], x["value"]) == (item["key"], item["value"]) for x in hits
            ):
                hits.append(item)
        if "check_status_options" in warnings and not any(h.get("separate_mark") for h in hits):
            hits.extend(
                h
                for h in _in_context(status_hits(extra, anchors(extra)[2], "ocr"), rect)
                if h.get("separate_mark")
            )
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
    if not has("drawing_id") and not has("revision"):
        rotated, flagged = _sideways(source, api)
        if rotated:
            hits = rotated
            warnings.extend(flagged)
    if has("drawing_id") and not has("document_type") and "check_orientation" not in warnings:
        # Older record stamps are often to the left of the drawing number.
        foot = tess_words(api, region(source, FOOT), FOOT)
        candidates = status_hits(foot, anchors(foot)[2], "ocr")
        hits.extend(_in_context(candidates, FOOT))
        clipped.extend(h for h in candidates if h not in hits)
        warnings.extend(status_warnings(foot))
    turn = next((h["rotate_ccw"] for h in hits if h.get("rotate_ccw")), 0)
    rescue(source, api, hits, warnings, turn, words, hints)
    if clipped and not turn and not has("document_type") and "check_status_options" not in warnings:
        _confirm_stamps(source, api, clipped, hits, warnings, turn)
    if not has("document_type") and "check_status_options" not in warnings:
        stamps, flags = scan_stamp(source, api, turn)
        hits.extend(stamps)
        warnings.extend(flags)
    hits = _safe_stamps(hits, warnings)
    weak = [
        h
        for h in hits
        if h["key"] == "drawing_id"
        and h["label"] == "Drawing number (components)"
        and h["confidence"] < 75
    ]
    if weak and (turn or len(weak) != 1 or not _confirm_components(source, api, weak[0])):
        warnings.append("check_ocr_number")
        hits = [h for h in hits if h["key"] != "drawing_id"]
    if hints is not None and not (
        hints or turn or has("document_type") or "check_status_options" in warnings
    ):
        if hint := _framed_hint(source, api):
            hints.append(hint)
    if any(item["key"] == "drawing_id" and ambiguous_ocr_number(item["value"]) for item in hits):
        warnings.append("check_ocr_number")
        hits = [item for item in hits if item["key"] != "drawing_id"]
    if "check_ocr_revision" in warnings:
        hits = [item for item in hits if item["key"] != "revision"]
    return hits, sorted(set(warnings))


def _upright(source, rect, edge, turn):
    if not turn:
        return region(source, rect, edge)
    return region(source, _turned_box(rect, turn), edge).transpose(
        Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270
    )


def _figure_words(source, api, x, y, edge, turn):
    rect = (max(0, x - 32), max(0, y - 14), min(1000, x + 32), min(1000, y + 1))
    img = _upright(source, rect, edge, turn)
    if img.getextrema()[0] >= 240:
        return []
    return tess_words(api, img, rect, 6)


def _check_figure(source, api, x, y, turn, note, rule):
    """Require two consistent, isolated OCR readings at different scales."""
    a = dim.centre_word(_figure_words(source, api, x, y, 7000, turn), x, y)
    if a:
        b = dim.centre_word(_figure_words(source, api, x, y, 8600, turn), x, y)
        if b and a.text == b.text:
            return dim.callout(min((a, b), key=lambda h: h.confidence), note, rule, "ocr")


def _read_labels(source, api, words, note, turn):
    """Recheck marginal digits against a closer crop, requiring the same value AND unit."""
    retries = 0
    for item in dim.labelled(words, "ocr", note, threshold=65):
        if item["confidence"] >= 85 or (
            item["unit_basis"] == "table_heading" and item["confidence"] >= 78
        ):
            yield item
            continue
        if retries >= 4:
            continue
        retries += 1
        x, y, r, b = item["bbox"]
        u, t, _, v = item["label_bbox"]
        bounds = (
            max(0, u - 47),
            max(0, min(t, y) - 20),
            min(1000, r + 70),
            min(1000, max(b, v) + 20),
        )
        patch = enhance(_upright(source, bounds, 4600, turn))
        closer = tess_words(api, patch, bounds)
        choices = [
            other
            for other in dim.labelled(
                closer, "ocr", note, threshold=78 if item["confidence"] >= 78 else 85
            )
            if other["kind"] == item["kind"]
            and other["printed_unit"] == item["printed_unit"]
            and other["unit_basis"] == item["unit_basis"]
            and other["value_mm"] == item["value_mm"]
            and max(abs(a - b) for a, b in zip(other["bbox"], item["bbox"])) < 12
            and abs(sum(other["bbox"][1::2]) - sum(item["bbox"][1::2])) < 9
        ]
        if len(choices) == 1:
            yield {**choices[0], "pass": "detail"}


def _detail_tables(source, api, words, readings, turn):
    """Recover faint schedules from an overview label. Require two agreeing readings."""
    anchors = []
    for w in words:
        if w.token not in {"WIDTH", "OVERALL"} or not 4 < w.height < 22:
            continue
        if w.token == "OVERALL":
            if not any(
                other.token == "LENGTH"
                and 0 <= other.left - w.right < w.height
                and abs(other.cy - w.cy) < w.height * 0.55
                for other in words
            ):
                continue
        elif not any(
            other.token in {"MM", "CM"}
            and 0 <= other.left - w.right < 4 * w.height
            and abs(other.cy - w.cy) < w.height * 0.6
            for other in words
        ):
            continue
        if any(
            h["kind"] == ("width" if w.token == "WIDTH" else "length")
            and abs(h["label_bbox"][0] - w.left) < 6
            and abs(h["label_bbox"][1] - w.top) < 6
            for h in readings
        ):
            continue
        if any(abs(v.left - w.left) < 9 and abs(v.cy - w.cy) < 30 for v in anchors):
            continue
        anchors.append(w)
        if len(anchors) == 3:
            break
    for w in anchors:
        x, y = round(w.left), round(w.cy)
        rect = (max(0, x - 30), max(0, y - 25), min(1000, x + 190), min(1000, y + 45))

        def read(edge):
            crop = _upright(source, rect, edge, turn)
            detail = tess_words(api, enhance(crop), rect)
            return [
                h
                for h in dim.labelled(detail, "ocr", threshold=82)
                if h["kind"] in {"length", "width", "height"}
                and abs(h["label_bbox"][0] - w.left) < 9
                and y - 12 <= h["label_bbox"][1] < rect[3] - 7
                and h["bbox"][2] < rect[2] - 3
            ]

        first = read(3800)
        if not first:
            continue
        second = read(4600)
        for h in first:
            if any(
                (k["kind"], k["printed_unit"], k["unit_basis"], k["value_mm"])
                == (h["kind"], h["printed_unit"], h["unit_basis"], h["value_mm"])
                and max(abs(u - v) for u, v in zip(k["bbox"], h["bbox"])) <= 5
                for k in second
            ) or any(
                v.text == h["raw"]
                and reliable(v, 78)
                and abs(v.left - h["bbox"][0]) < 5
                and abs(v.top - h["bbox"][1]) < 5
                for v in words
            ):
                yield {**h, "pass": "table"}


def _overview_stamp(source, api, words, hits, issues, turn):
    """Confirm isolated display lettering away from the conventional title area."""
    if not words or any(h["key"] == "document_type" for h in hits):
        return
    flags = status_warnings(words)
    issues.extend(v for v in flags if v not in issues)
    if "check_status_options" in issues:
        return
    candidates = status_hits(words, anchors(words)[2], "ocr")
    _confirm_stamps(source, api, candidates, hits, issues, turn)


def _confirm_stamps(source, api, candidates, hits, issues, turn):
    """Require the same lettering and position inside a wider crop."""
    for item in candidates[:2]:
        x, y, r, b = item["bbox"]
        if item["confidence"] < 85 or b - y < 10:
            continue
        rect = (max(0, x - 100), max(0, y - 60), min(1000, r + 100), min(1000, b + 60))
        if (rect[2] - rect[0]) * (rect[3] - rect[1]) > 250_000:
            continue
        crop = _upright(source, rect, 4200, turn)
        detail = tess_words(api, enhance(crop), rect)
        flags = status_warnings(detail)
        issues.extend(v for v in flags if v not in issues)
        valid = _in_context(status_hits(detail, anchors(detail)[2], "ocr"), rect)
        for h in _safe_stamps(valid, issues):
            if h["confidence"] < 85 or max(abs(a - b) for a, b in zip(item["bbox"], h["bbox"])) > 7:
                continue
            if turn:
                h.update(bbox=_turned_box(h["bbox"], turn), rotate_ccw=turn)
            hits.append({**h, "pass": "stamp"})
            return


def _dimensions(source, words, api, issues, turn=0, hits=None):
    """Keep visual annotations independent of the fields used to compare records."""
    if turn:
        # A sideways image may carry a text layer in the original orientation.
        # Never mix that layer with the transformed crops.
        words = []
    native = dim.unit_notes(words, "layout")
    notes = list(native)
    scan_words = []
    rules = []
    if api is not None:
        overview = _upright(source, (0, 0, 1000, 1000), 2100, turn)
        rules = dim.rules(overview)
        # Find printed labels, including those outside the title block, at a bounded scale.
        # Dense map symbols are not useful input to whole-page label OCR.
        corrected = enhance(overview)
        ink = sum(corrected.histogram()[:210]) / (overview.width * overview.height)
        if overview.getextrema()[0] < 250 and ink < 0.21 and len(words) < 300:
            try:
                scan_words = tess_words(api, corrected, (0, 0, 1000, 1000))
                notes.extend(dim.unit_notes(scan_words, "ocr"))
                if hits is not None:
                    _overview_stamp(source, api, scan_words, hits, issues, turn)
            except ValueError:
                issues.append("ocr_detail_limit")
        if not native and (rules or len(scan_words) < 200):
            for rect in ((760, 16, 997, 218), (15, 16, 260, 218)):
                img = _upright(source, rect, 7100, turn)
                if img.getextrema()[0] < 244:
                    try:
                        notes.extend(dim.unit_notes(tess_words(api, img, rect), "ocr"))
                    except ValueError:
                        issues.append("ocr_detail_limit")
                        # A further unit note may disagree with the first one.
                        notes.clear()
                        break
    note = notes[0] if notes else None
    if len({n["unit"] for n in notes}) > 1:
        note = None
        issues.append("check_dimension_units")
    results = list(dim.labelled(words, "layout", note))
    if source is not None and any(
        dim.VALUE.fullmatch(w.text) and w.text.lower().endswith("m") for w in words
    ):
        if api is None:
            overview = region(source, (0, 0, 1000, 1000), 2100)
        results.extend(dim.inline_figures(words, overview))
    if scan_words:
        results.extend(_read_labels(source, api, scan_words, note, turn))
        results.extend(_detail_tables(source, api, scan_words, results, turn))
    if note and note["unit"] == "mm":
        if api is None:
            rules = dim.rules(region(source, (0, 0, 1000, 1000), 2100))
        for x, y, rule in rules[:12]:
            reading = None
            fig = dim.centre_word(words, x, y)
            if fig:
                reading = dim.callout(fig, note, rule, "layout")
            elif api is not None:
                reading = _check_figure(source, api, x, y, turn, note, rule)
            if reading:
                results.append(reading)
        if (
            api is not None
            and not turn
            and note["method"] == "ocr"
            and len(results) < dim.MAX_PER_PAGE
        ):
            # Vertical callouts on upright scans read from bottom to top.
            # The note stays in page space. Only the numeral and line turn.
            vertical = dim.rules(overview.transpose(Image.Transpose.ROTATE_270))
            for x, y, rule in vertical[:5]:
                reading = _check_figure(source, api, x, y, 270, note, rule)
                if reading:
                    reading["label"] = "Vertical dimension"
                    for field in ("line_bbox", "bbox"):
                        reading[field] = _turned_box(reading[field], 270)
                    reading["rotate_ccw"] = 270
                    results.append(reading)
    unique = []
    for hit in results:
        if turn:
            for field in ("bbox", "line_bbox", "label_bbox"):
                if field in hit:
                    hit[field] = _turned_box(hit[field], turn)
            if "unit_note" in hit:
                hit["unit_note"] = {
                    **hit["unit_note"],
                    "bbox": _turned_box(hit["unit_note"]["bbox"], turn),
                }
            hit["rotate_ccw"] = turn
        if not any(
            hit["kind"] == old["kind"]
            and hit["value_mm"] == old["value_mm"]
            and max(abs(a - b) for a, b in zip(hit["bbox"], old["bbox"])) < 5
            for old in unique
        ):
            unique.append(hit)
        if len(unique) > dim.MAX_PER_PAGE:
            issues.append("check_dimension_limit")
            break
    return unique[: dim.MAX_PER_PAGE]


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

    def examine(self, source, *, allow_ocr, show, mixed_image=False):
        hits = []
        hints = []
        issues = []
        ocr = None
        api = None
        sheet_words = []
        raster = isinstance(source, Image.Image)
        if not raster:
            glyphs_all, aspect = _glyphs(source)
            glyphs = [c for c in glyphs_all if c.left >= 430 and c.top >= 530]
            if len(glyphs) > 12000:
                # Narrow the title search on dense maps. Keep the full page
                # for status context, unit notes and dimension evidence.
                glyphs = [c for c in glyphs if c.left >= 775]
                issues.append("check_dense_title")
            if len(glyphs) > 12000:
                raise ValueError("Dense title area")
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
            sheet_words = words_from_glyphs(glyphs_all, aspect)
            issues.extend(status_warnings(sheet_words))
            # Never lose the first word of a native line to the title crop.
            hits = [h for h in hits if h["key"] != "document_type"]
            hits.extend(
                _safe_stamps(status_hits(sheet_words, anchors(sheet_words)[2], "layout"), issues)[
                    :4
                ]
            )
        mixed_title = (
            not raster
            and mixed_image
            and (
                any(v["key"] == "drawing_id" for v in hits)
                or (any(v["key"] == "document_type" for v in hits) and anchors(words)[0])
            )
        )
        if (allow_ocr or mixed_title) and not {"drawing_id", "revision", "document_type"} <= {
            v["key"] for v in hits
        }:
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
                        if any(v["key"] == "drawing_id" for v in hits):
                            extra, warnings = scan_stamp(source, api)
                            rescue(source, api, hits, warnings)
                        else:
                            extra, warnings = scan(source, api, hints)
                        keys = {v["key"] for v in hits}
                        hits.extend(h for h in extra if h["key"] not in keys)
                        issues.extend(v for v in warnings if v not in issues)
                        hits = _safe_stamps(hits, issues)
                        if not hits:
                            issues.append("ocr_no_title_block")
                    except Exception:
                        issues.append("ocr_unreadable")
        if any(
            h["key"] == "revision"
            and h["method"] == "ocr"
            and conflicts_with_history(h["value"], sheet_words)
            for h in hits
        ):
            hits = [h for h in hits if h["key"] != "revision" or h["method"] != "ocr"]
            issues.append("check_ocr_revision")
        try:
            turn = next((h["rotate_ccw"] for h in hits if h.get("rotate_ccw")), 0)
            dimensions = _dimensions(
                source, sheet_words, api if allow_ocr else None, issues, turn, hits
            )
        except Exception:
            issues.append("check_dimension_unreadable")
            dimensions = []
        if hits:
            issues.append("verify_title_block")
            if "ocr_no_title_block" in issues:
                issues.remove("ocr_no_title_block")
        if "check_status_options" in issues or any(h["key"] == "document_type" for h in hits):
            hints.clear()
        if hints:
            issues.append("check_stamp_text")
        if show:
            for result in [*hits, *hints, *dimensions]:
                if self.previews <= 0:
                    break
                try:
                    view = preview(source, result["bbox"], result.get("rotate_ccw", 0))
                except Exception:
                    continue
                if view:
                    result["preview_png"] = view
                    self.previews -= 1
        return {
            "hits": hits,
            "stamp_hints": hints,
            "dimensions": dimensions,
            "issues": issues,
            "ocr": ocr,
        }
