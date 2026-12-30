"""Read complete cells on an upright print. No PDF search layer or page neighbours."""

from __future__ import annotations

import json
import logging
import re
import sys
import time


def _number(panel, rect):
    from .assurance.drawing import drawing_identifier
    from .assurance.ruled_scans import profile
    from .bridge_check.linework import ink

    x, y, r, b = rect
    if x < 8 or y < 3 or b + 3 > panel.image.height or b - y < 12:
        return
    # Find the inside edge of the printed vertical ruling. A first letter
    # can touch it. Keep the rest of the crop, including any leading ink.
    left = profile(ink(panel.image.crop((x - 8, y, x + 2, b))), True)
    start = next((i for i, v in enumerate(left) if v > 240), None)
    if start is None:
        return
    end = next((i for i in range(start, len(left)) if left[i] < 210), None)
    if end is None:
        return
    x = x - 8 + end
    reads = []
    strong = 0
    for variant in (0, 1, 3):
        words = panel.line((x, y - 3, r, b + 3), variant)
        if not 1 <= len(words) <= 2 or min(w.confidence or 0 for w in words) < 60:
            return
        if words[0].left < x - 1 or words[-1].right > r - 1:
            return
        # Keep an interior space and mixed case exactly as printed. Do not
        # collapse separate references or a suffix detached from the code.
        if len(words) == 2 and not (
            0.12 * (b - y) < words[1].left - words[0].right < 0.85 * (b - y)
            and abs(words[0].cy - words[1].cy) < 0.3 * (b - y)
        ):
            return
        token = " ".join(w.text for w in words)
        if not (
            re.fullmatch(
                r"[A-Z0-9]{3,14}(?:-[A-Za-z0-9_]{1,16}(?: [A-Z0-9]{1,3})?){2,7}-[0-9]{3,8}", token
            )
            and drawing_identifier(token)
        ):
            return
        strong += min(w.confidence or 0 for w in words) >= 82
        reads.append(token)
    if len(set(reads)) == 1 and strong >= 2:
        return reads[0]


def _revision(image, engine, rect):
    from PIL import Image, ImageOps

    from .assurance.recognition import PAGE, tess_words
    from .assurance.ruled_scans import bands, profile
    from .bridge_check.linework import ink

    x, y, r, b = rect
    if b - y < 16 or y < 6 or b + 5 > image.height:
        return
    crop = image.crop((x, y - 6, r, b + 5))
    glyphs = bands(profile(ink(crop), True), 5)
    if not 1 <= len(glyphs) <= 3 or glyphs[0][0] < 1 or glyphs[-1][1] >= crop.width:
        return
    reads = []
    for factor in (0.6, 0.7, 1.2):
        size = tuple(round(d * factor) for d in crop.size)
        pic = ImageOps.expand(crop.resize(size, Image.Resampling.LANCZOS), 16, 255)
        words = tess_words(engine, pic, PAGE, 7)
        if len(words) != 1 or (words[0].confidence or 0) < 68:
            return
        token = words[0].text
        if len(token) != len(glyphs) or not re.fullmatch(r"[A-Z][0-9]{2}|[0-9]", token):
            return
        reads.append(token)
    if len(set(reads)) == 1:
        return reads[0]


def _title(panel, engine, issues):
    from .bridge_check import issue_cells as cells
    from .bridge_check.linework import page_box

    image = panel.image
    found = []
    for i, (a, t, b, c, z) in enumerate(cells._frames(image)):
        if i >= 6:
            issues.append("check_dense_title")
            return
        number = cells.rows(image, (a + 4, t + 4, b - 4, z - 4))
        rev = cells.rows(image, (b + 4, t + 4, c - 4, z - 4))
        if len(number) != 2 or len(rev) != 2:
            continue
        if not cells.text(image, number[0], engine, cells._HEADING, 80) or not cells.text(
            image, rev[0], engine, cells._ISSUE, 80
        ):
            continue
        if abs(number[1][1] - rev[1][1]) > 0.2 * (z - t) or abs(number[1][3] - rev[1][3]) > 0.2 * (
            z - t
        ):
            continue
        code = _number(panel, number[1])
        issue = _revision(image, engine, rev[1])
        if not code or not issue:
            continue
        found.append(
            {
                "drawing_id": code,
                "revision": issue,
                "method": "ocr",
                "bbox": page_box(image.size, (a, t, b, z)),
                "revision_bbox": page_box(image.size, (b, t, c, z)),
            }
        )
    if len(found) == 1:
        if found[0]["revision"].isdigit():
            issues.append("check_revision_prefix")
        return found[0]
    if found:
        issues.append("check_dense_title")


def run(data, preview=False, started=None):
    from pypdf.errors import LimitReachedError

    from . import _width_render
    from ._open_sections import sections
    from ._width_cells import inspect
    from .assurance import recognition as ocr
    from .assurance._pdf_worker import RasterLimit
    from .assurance.focus import _preview
    from .assurance.ruled_scans import Panel
    from .bridge_check._worker import _evidence

    reader = ocr.Reader(started=started)
    try:
        engine = reader.engine()
    except (ImportError, RuntimeError, OSError):
        return {"problem": "ocr_unavailable"}
    issues = []
    info = {"engine": reader.version, "issues": issues, "title": None, "dimensions": []}
    try:
        image = _width_render.render(data, issues)
    except (RasterLimit, LimitReachedError):
        return {"problem": "check_render_limit"}
    panel = Panel(image, (0, 0, *image.size), lambda *args: ocr.tess_words(engine, *args))
    try:
        info["title"] = _title(panel, engine, issues)
        info["dimensions"].extend(inspect(panel, issues))
        if not info["dimensions"]:
            info["dimensions"].extend(sections(panel, issues))
    except ocr._TimeLimit:
        issues.append("ocr_time_limit")
    except (ValueError, IndexError, OverflowError):
        issues.append("check_frame_limit")
    if not info["title"]:
        issues.append("check_title_manually")
    if not info["dimensions"]:
        issues.append("check_dimensions_manually")
    if "check_partial_extent" in issues:
        info["extent_note"] = (
            "The labelled components cover less than the overall arrow. Check the end points "
            "and any intervening features. No missing width has been inferred."
        )
    if preview:
        info["overview"] = _preview(image, True)
        details = [{"bbox": f["context_bbox"]} for f in info["dimensions"]]
        try:
            info["crops"] = _evidence(image, {**info, "manual_checks": details})
        except (ValueError, MemoryError, OSError):
            issues.append("check_crop_limit")
    return info


def main():
    started = (time.monotonic(), 0.0)
    from .assurance._pdf_worker import _limits

    _limits()
    logging.disable(logging.CRITICAL)
    try:
        result = run(sys.stdin.buffer.read(), sys.argv[1:] == ["preview"], started)
    except Exception:
        result = {"problem": "unreadable_document"}
    sys.stdout.buffer.write(json.dumps(result, allow_nan=False).encode("ascii"))


if __name__ == "__main__":
    main()
