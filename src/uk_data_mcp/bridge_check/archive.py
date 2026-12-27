"""Find a ruled archive title and show small, damaged figures without guessing them."""

from __future__ import annotations

import re

from PIL import Image

from ..assurance import ruled_scans as rules
from ..assurance import scan_callouts as calls
from ..assurance.recognition import tess_words
from .linework import ink, page_box

MAX_DETAILS = 6


def repeated_title(reads):
    """Both cells must agree across two or more complete reads."""
    complete = [
        row
        for row in reads
        if len(row) == 2 and [item["key"] for item in row] == ["drawing_id", "revision"]
    ]
    if len(complete) < 2:
        return
    for i in (0, 1):
        if len({row[i]["value"] for row in complete}) != 1:
            return
        boxes = [row[i]["bbox"] for row in complete]
        if any(max(edge) - min(edge) > 4 for edge in zip(*boxes, strict=True)):
            return
    number, issue = complete[0]
    if not re.fullmatch(r"[0-9]{2,6}/[A-Z]{1,4}/[0-9]{2,6}", number["value"]):
        return
    return {
        "drawing_id": number["value"],
        "revision": issue["value"],
        "method": "ocr",
        "format": "ruled_footer",
        "bbox": number["bbox"],
        "revision_bbox": issue["bbox"],
        "rotate_ccw": 0,
    }


def title(image, engine):
    """Check the same footer at different resolutions without using the history as issue."""
    w, h = image.size
    if w < 3600 or w <= h:
        return
    footer = image.crop((0, round(0.81 * h), w, h))
    reads = []
    for factor, method in (
        (1, None),
        (0.72, Image.Resampling.BOX),
        (0.78, Image.Resampling.NEAREST),
    ):
        part = footer
        if factor != 1:
            part = footer.resize((round(factor * w), round(factor * footer.height)), method)
        if not 1 <= len(list(rules._tables(part))) <= 5 or not next(
            rules._serial_boxes(part), None
        ):
            if factor == 1:
                return
            continue
        panel = rules.Panel(part, rules.FOOTER, lambda *args: tess_words(engine, *args))
        reads.append(rules._legacy_title(panel))
    return repeated_title(reads)


def _parts(view):
    """Overlap strips to keep whole letters at the edges. Enforce a sheet-wide limit."""
    parts = []
    for i in range(0, view.height, 1600):
        y = max(0, i - 38)
        patch = view.crop((0, y, view.width, min(view.height, i + 1640)))
        for a, t, b, z in calls._fragments(patch):
            if i <= y + t < i + 1600:
                parts.append((a, t + y, b, z + y))
                if len(parts) > calls._MAX_PARTS:
                    raise ValueError("Too many components for an archive detail")
    return parts


def _detail(view, args, vertical):
    (x, t, b, z), y = args[0], args[-1]
    cx = (x + b) // 2
    h = z - t
    if not (h >= 10 and 2.01 * h <= b - x < 3.7 * h and z < y):
        return
    if vertical:
        radius = round(h * 3.9)
        box = (cx - radius, y + 3, cx + radius, y + round(h * 1.34))
        if box[0] < 0 or box[2] > view.width or box[3] > view.height:
            return
        cols = rules.bands(rules.profile(ink(view.crop(box)), True), 48, 4)
        if not cols:
            return
        a, r = cols[0][0], cols[-1][-1]
        if not (3.7 * h < r - a < 6.6 * h and abs((a + r) * 0.5 - radius) < 0.88 * h):
            return
        return cx - radius, t, cx + radius, box[3]
    a, top, r, bottom = args[1]
    if 4.5 * h < r - a < 9.2 * h and 0.40 * h < a - b < 1.65 * h and abs(bottom - z) < 0.38 * h:
        return x, min(t, top), r, y + 2


def details(image, engine, issues):
    """Locate a run of digit-like ink above a rule with adjacent text.

    This includes clipped or disputed glyphs. Emit no OCR text, numeric
    candidate, unit or inferred property for the manual review queue.
    """
    seen = tried = 0
    for vertical in (False, True):
        view = image.transpose(Image.Transpose.ROTATE_270) if vertical else image
        panel = rules.Panel(view, (0, 0, 1000, 1000), lambda *a: tess_words(engine, *a))
        for fn, *args in calls._regions(panel, _parts(view), vertical, True, None):
            if fn not in (calls._caption, calls._road):
                continue
            detail = _detail(view, args, vertical)
            if not detail:
                continue
            tried += 1
            if tried > 16 or seen >= MAX_DETAILS:
                issues.append("check_detail_limit")
                return
            x, t, b, z = args[0]
            snippets = [panel.line((x - 2, t - 2, b + 2, z + 2), i) for i in (3, 0, 1)]
            if (
                sum(
                    len(ws) == 1 and bool(re.fullmatch(r"[0-9]{3,5}[0-9%)]", ws[0].text))
                    for ws in snippets
                )
                < 2
            ):
                continue
            seen += 1
            turn = 270 if vertical else 0
            yield {
                "reason": "read_original",
                "rotate_ccw": turn,
                "bbox": page_box(view.size, detail, turn),
            }
