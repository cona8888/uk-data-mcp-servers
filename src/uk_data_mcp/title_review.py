"""Inspect two labelled cells on a source PDF without rasterising its display list.

The text layer is evidence for a human to compare with the visible page. It
cannot establish visibility, approval, record status or a current issue.
"""

from __future__ import annotations

import ctypes
import math
import re
from contextlib import closing

from .assurance import component_grid
from .assurance import title_block as tb
from .assurance.recognition import MAX_GLYPHS, transform


def _corner(page):
    """Keep upright, opaque text. Abstain on a suspect layer or a very dense corner."""
    import pypdfium2 as pdf

    width, height = page.get_size()
    if not 0.12 < width / height < 9:
        return None
    bounds, rotation = page.get_bbox(), page.get_rotation()
    glyphs = []
    with closing(page.get_textpage()) as text:
        count = text.count_chars()
        if not 0 <= count <= MAX_GLYPHS:
            return None
        rgba = [ctypes.c_uint() for _ in range(4)]
        for i in range(count):
            char = chr(pdf.raw.FPDFText_GetUnicode(text, i))
            if not char.isprintable() or char.isspace():
                continue
            x, y, r, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
            if x < 600 or y < 740 or b > 1001 or r > 1001:
                continue
            if not (x < r and 0 < b - y < 70):
                return None
            obj = pdf.raw.FPDFText_GetTextObject(text, i)
            if (
                not obj
                or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) not in (0, 2)
                or not pdf.raw.FPDFText_GetFillColor(text, i, *rgba)
                or rgba[3].value != 255
                or min(v.value for v in rgba[:3]) > 240
            ):
                # Dropping just the hidden letters could make a plausible but
                # different issue or remove part of a competing identifier.
                return None
            angle = math.degrees(pdf.raw.FPDFText_GetCharAngle(text, i)) + rotation
            if math.isfinite(angle) and abs(math.remainder(angle, 360)) <= 2:
                glyphs.append(tb.Word(char, x, y, r, b))
                if len(glyphs) > 6000:
                    return None
    words = tb.words_from_glyphs(glyphs, height / width)
    # Overprinted issues can sort into a valid-looking new revision. Check
    # individual glyphs on and beside the returned cells. Two overlapping
    # spot levels elsewhere on the map should not veto a clear title block.
    fields = cells(words)
    if not fields:
        return {}
    for row in tb.lines(glyphs):
        for left, right in zip(row, row[1:]):
            common = min(left.right, right.right) - right.left
            if common <= 0.6 * min(left.right - left.left, right.right - right.left):
                continue
            for item in fields.values():
                x, y, r, b = item["bbox"]
                padding = b - y
                if (
                    left.right >= x - padding
                    and left.left <= r + padding
                    and y - 2 * padding <= left.cy <= b + padding
                ):
                    return None
    return fields


def _labels(words):
    labels = []
    for row in tb.lines(words, tolerance=0.4):
        for j, word in enumerate(row):
            if word.token in {"REVISION", "REV"}:
                labels.append(("revision", word))
            if word.token in {"DRAWINGNUMBER", "DRAWINGNO", "DRGNO", "DWGNO"}:
                labels.append(("drawing_id", word))
            for length, key, pattern in (
                (2, "drawing_id", r"(?:DRAWING|DRG|DWG)(?:NUMBER|NO)"),
                (3, "application", r"APPLICATIONDOCUMENTNUMBER"),
            ):
                group = row[j : j + length]
                if (
                    len(group) == length
                    and all(w.token for w in group)
                    and re.fullmatch(pattern, "".join(w.token for w in group))
                    and all(b.left - a.right < word.height for a, b in zip(group, group[1:]))
                ):
                    labels.append((key, tb.join(group)))
    return labels


def _below(words, label, key):
    """Require an intact, single token aligned below a heading."""
    h = label.height
    values = [
        w
        for w in words
        if 0.7 * h < w.cy - label.cy <= 3.25 * h and label.left - h < w.left < label.right + 0.6 * h
    ]
    if len(values) != 1:
        return None
    value = values[0]
    if not 0.78 * h <= value.height <= 2.8 * h:
        return None
    if any(
        w is not value
        and abs(w.cy - value.cy) < value.height * 0.5
        and w.left < value.right + 0.65 * value.height
        and w.right > value.left - 0.65 * value.height
        for w in words
    ):
        return None
    if key == "drawing_id":
        if (
            not tb.drawing_number(value.text)
            or re.search(r"/APP/|\.(?:DWG|DXF|DGN|PDF)$", value.text, re.I)
            or abs(label.left - value.left) > 1.2 * h
        ):
            return None
    elif not (
        tb.revision(value.text)
        and re.fullmatch(r"[A-Z]{0,2}[0-9]{1,3}(?:\.\d{1,2})?", value.text)
        and abs(value.left - label.left) < h
    ):
        return None
    return tb.hit(key, value, "Drawing number" if key == "drawing_id" else "Revision", "layout")


def cells(words):
    """Keep a shared application reference out of the drawing-number field."""
    labels = _labels(words)
    drawings = [w for k, w in labels if k == "drawing_id"]
    applications = [w for k, w in labels if k == "application"]
    results = {}
    if len(drawings) == 1:
        anchor = drawings[0]
        if number := _below(words, anchor, "drawing_id"):
            results["drawing_id"] = number
    elif not drawings and len(applications) == 1:
        anchor = applications[0]
    else:
        return {}
    revisions = [w for k, w in labels if k == "revision" and w.left > anchor.right]
    if len(revisions) == 1:
        label = revisions[0]
        if abs(label.cy - anchor.cy) < 0.5 * min(label.height, anchor.height):
            revision = _below(words, label, "revision")
        else:
            # Some title blocks put the issue beside the sheet size. Require
            # the scale and paper-size cells too, to exclude revision histories.
            revision = component_grid.issue_by_size(words, list(results.values()))
        if revision:
            results["revision"] = revision
    return {k: {"value": v["value"], "bbox": v["bbox"]} for k, v in results.items()}


def read_cells(page):
    fields = _corner(page)
    return {
        "fields": fields or {},
        "outcome": (
            "check_original" if fields else "uncertain_text" if fields is None else "no_clear_cells"
        ),
    }
