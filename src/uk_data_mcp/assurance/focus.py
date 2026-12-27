"""Local rereading of one reviewer-selected area. Never supplies automatic candidates."""

from __future__ import annotations

import base64
import io
import math
import re

from PIL import Image, ImageDraw, ImageOps


def validate(selection, show):
    """Use displayed page coordinates throughout, including on rotated PDF pages."""
    if not isinstance(selection, dict) or selection.keys() - {"page", "bbox", "rotate"}:
        raise ValueError("Supply page, optional bbox and clockwise rotation only.")
    page, angle = selection.get("page"), selection.get("rotate", 0)
    if type(page) is not int or not 1 <= page <= 12:
        raise ValueError("Select a page from 1 to 12.")
    if type(angle) is not int or angle not in (0, 90, 180, 270):
        raise ValueError("Use clockwise rotation of 0, 90, 180 or 270 degrees.")
    if "bbox" not in selection:
        if not show or angle:
            raise ValueError("A page overview needs include_previews and no rotation.")
        return
    rect = selection["bbox"]
    if not (
        isinstance(rect, list)
        and len(rect) == 4
        and all(type(v) is int and 0 <= v <= 1000 for v in rect)
    ):
        raise ValueError("Supply four whole numbers between 0 and 1000 for the area.")
    left, top, right, bottom = rect
    if right - left < 3 or bottom - top < 3:
        raise ValueError("Select a box at least 3 units wide and high.")
    if (right - left) * (bottom - top) > 120_000:
        raise ValueError("Select a smaller area, up to 12% of the page.")


def _preview(image, overview):
    """Bound pixel count and encoded size independently of the source and OCR input."""
    im = image.copy()
    im.info.clear()
    for side in [1800, 1280, 900, 600] if overview else [1100, 800, 560, 380]:
        im.thumbnail((side, side if overview else side // 2))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        if buf.tell() <= 360_000:
            return base64.b64encode(buf.getvalue()).decode("ascii")
    raise ValueError("Preview too large")


def _remove_rules(im):
    """Clear long dark table rules on a second pass only, retaining the source."""
    out = im.copy()
    draw = ImageDraw.Draw(out)
    for vertical in (False, True):
        sample = im.transpose(Image.Transpose.TRANSPOSE) if vertical else im
        width, height = sample.size
        if width < 35:
            continue
        projection = sample.point([255 if n < 155 else 0 for n in range(256)])
        density = projection.resize((1, height), Image.Resampling.BOX).tobytes()
        for i, v in enumerate(density):
            if v > 166:
                draw.line((i, 0, i, im.height) if vertical else (0, i, im.width, i), 255)
    return out


def _transcribe(reader, original):
    from .recognition import deskew, enhance, tess_words

    low, high = original.getextrema()
    if high - low < 3:
        # Single-line segmentation can invent short tokens on uniform paper.
        return [], ["no_legible_text"], {}
    try:
        api = reader.engine()
    except (ImportError, OSError, RuntimeError):
        return [], ["ocr_unavailable"], {}
    im = original
    inverted = sum(im.histogram()[:100]) > im.width * im.height * 0.53
    if inverted:
        im = ImageOps.invert(im)
    im = enhance(im)
    tilt = deskew(im)
    if tilt:
        im = im.rotate(tilt, resample=Image.Resampling.BICUBIC, fillcolor=255)
    single = im.width > 2.45 * im.height
    ruled = _remove_rules(im)
    if single:
        # Tall capitals on engineering drawings can be hundreds of pixels high.
        # Offer OCR a smaller line too, without discarding the high resolution pass.
        ruled.thumbnail((1500, 88), Image.Resampling.LANCZOS)
    variants = [
        ("Contrast", im, 7 if single else 6),
        ("Table lines reduced", ruled, 7 if single else 11),
        ("Basic contrast", ImageOps.autocontrast(original), 6 if single else 7),
    ]
    readings, problems = [], []
    for label, sample, mode in variants:
        if api.stopped:
            break
        try:
            # A white border helps when the selected box nearly touches a glyph.
            words = tess_words(api, ImageOps.expand(sample, 14, 255), (0, 0, 1000, 1000), mode)
        except (OSError, RuntimeError, ValueError):
            problems.append("incomplete_ocr")
            continue
        if len(words) > 52:
            problems.append("select_less_text")
            continue
        text = " ".join(w.text for w in words).strip()
        if not text or not text.isprintable() or not re.search(r"[a-zA-Z0-9]", text):
            continue
        if len(text) > 300:
            problems.append("select_less_text")
            continue
        found = next((r for r in readings if r["text"] == text), None)
        if found is None:
            found = {"text": text, "passes": []}
            readings.append(found)
        found["passes"].append(label)
    if api.stopped:
        problems.append("ocr_time_limit")
    if len(readings) > 1:
        problems.append("different_readings")
    if not readings:
        problems.append("no_legible_text")
    return (
        readings,
        sorted(set(problems)),
        {
            "engine": reader.version,
            "contrast_adjusted": True,
            "inverted": inverted,
            "deskew_degrees": tilt,
        },
    )


def inspect_page(source, reader, selection, show, count):
    """Runs inside the same bounded, isolated subprocess as whole-sheet recognition."""
    from .recognition import enhance, region

    validate(selection, show)
    if selection["page"] > count:
        return {"problem": "unknown_page"}
    result = {"page": selection["page"], "page_count": count}
    rect = selection.get("bbox")
    if rect is None:
        im = region(source, (0, 0, 1000, 1000), 1800)
        # Contrast may be very low on a copy. Never change the geometry of this view.
        adjusted = im.getextrema()[0] > 175
        result.update(
            method="overview",
            preview_png=_preview(enhance(im) if adjusted else im, True),
            contrast_adjusted=adjusted,
        )
        return result
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    if isinstance(source, Image.Image) and min(w * source.width, h * source.height) < 3000:
        return {"problem": "empty_selection"}
    # Cap the area, the longest side, and the effective resolution independently.
    edge = min(22_000, int(1_380_000 / math.sqrt(w * h)), 2_600_000 // max(w, h))
    im = region(source, rect, edge)
    rotation = selection.get("rotate", 0)
    if rotation:
        im = im.rotate(-rotation, expand=True)
    if min(im.size) < 8:
        return {"problem": "empty_selection"}
    # Keep small selections readable even when a PDF uses a very large media box.
    scale = min(3, 80 / im.height, 1700 / im.width)
    if scale > 1:
        im = im.resize(
            (round(im.width * scale), round(im.height * scale)), Image.Resampling.LANCZOS
        )
    readings, issues, quality = _transcribe(reader, im)
    result.update(
        method="selected_ocr",
        bbox=rect,
        rotate=rotation,
        readings=readings,
        issues=issues,
        quality=quality,
    )
    if show:
        result["preview_png"] = _preview(im, False)
        if im.getextrema()[0] > 145:
            result["enhanced_png"] = _preview(enhance(im), False)
    return result
