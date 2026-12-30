"""Inspect a labelled number and issue without rasterising a source PDF.

The text layer is evidence for a human to compare with the visible page. It
cannot establish visibility, approval, record status or a current issue.
"""

from __future__ import annotations

import ctypes
import math
import re
from contextlib import closing

from . import _source_grid
from .assurance import component_grid, sheet_reference
from .assurance import title_block as tb
from .assurance.recognition import MAX_GLYPHS, transform


def _corner(page):
    """Keep upright, opaque text. Abstain on a suspect layer or a very dense corner."""
    import pypdfium2 as pdf

    width, height = page.get_size()
    if not 0.12 < width / height < 9:
        return None
    bounds, rotation = page.get_bbox(), page.get_rotation()
    glyphs, points, clusters = [], [], set()
    hidden_above = False
    previous = None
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
            obj = pdf.raw.FPDFText_GetTextObject(text, i)
            # Hidden map labels outside the complete title block can be
            # remote from the printed table. Allow only a full, independently
            # labelled pair below a large clear margin on such a page.
            if obj and pdf.raw.FPDFTextObj_GetTextRenderMode(obj) == 3 and b < 830 and y < b:
                hidden_above = True
                continue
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
            if char == "." and x == r and 0 < b - y < 0.1 and len(points) < 8:
                # A zero-width survey point is harmless outside the title.
                # A lost decimal anywhere around a candidate is not.
                points.append((x, y))
                continue
            if not (x < r and 0 < b - y < 70):
                return None
            angle = math.degrees(pdf.raw.FPDFText_GetCharAngle(text, i)) + rotation
            if math.isfinite(angle) and abs(math.remainder(angle, 360)) <= 2:
                word = tb.Word(char, x, y, r, b)
                # One glyph in a subset font can encode two letters. Keep
                # this distinction only for known captions, never for values.
                identity = ctypes.cast(obj, ctypes.c_void_p).value
                if previous == (i - 1, identity, x, y, r, b) and char.isalpha():
                    clusters.add((glyphs[-1], word))
                previous = i, identity, x, y, r, b
                glyphs.append(word)
                if len(glyphs) > 6000:
                    return None
    words = tb.words_from_glyphs(glyphs, height / width)
    if points and not _away_from_title(words, points):
        return None
    # Overprinted issues can sort into a valid-looking new revision. Check
    # individual glyphs on and beside the returned cells. Two overlapping
    # spot levels elsewhere on the map should not veto a clear title block.
    fields = cells(words)
    if hidden_above and not (
        fields.get("drawing_id", {}).get("source") == "component_cells"
        and "revision" in fields
        and all(item["bbox"][1] > 885 for item in fields.values())
    ):
        return None
    if "drawing_id" not in fields and (panel := _application_panel(words)):
        # Some providers put a set reference in the number box. Use only a
        # completely labelled, separately printed identifier for a numbered
        # sheet. Never take a number from a CAD path, a project PIN or the URL.
        if sheet_reference._numbered_sheet(words, tb.bbox(panel)):
            from ._archive_worker import _footer

            with closing(page.get_textpage()) as layer:
                footer = _footer(page, layer)
            if footer:
                fields["drawing_id"] = {
                    "value": footer["source_text"],
                    "bbox": footer["bbox"],
                    "source": "projectwise_footer",
                }
    if not fields:
        return {}
    captions = [w for _, w in _labels(words)] if clusters else []
    for row in tb.lines(glyphs):
        for left, right in zip(row, row[1:]):
            common = min(left.right, right.right) - right.left
            if common <= 0.6 * min(left.right - left.left, right.right - right.left):
                continue
            if (left, right) in clusters and _caption_ligature(left, right, captions, fields):
                continue
            for item in fields.values():
                x, y, r, b = item["bbox"]
                # A joined component box spans both rows and the intervening
                # gap. Base its margin on the adjacent glyphs, so clashes in
                # a separate scale box above the headings cannot veto it.
                padding = b - y
                if item.get("source") == "component_cells":
                    padding = min(padding, max(padding / 2, left.height, right.height))
                if (
                    left.right >= x - padding
                    and left.left <= r + padding
                    and y - 2 * padding <= left.cy <= b + padding
                ):
                    return None
    return fields


def _caption_ligature(left, right, captions, fields):
    if not (left.text.isalpha() and right.text.isalpha() and left.text != right.text):
        return False
    for item in fields.values():
        x, y, r, b = item["bbox"]
        if left.left < r and left.right > x and left.top < b and left.bottom > y:
            return False
    return any(
        w.left <= left.left
        and left.right <= w.right
        and w.top <= left.top
        and left.bottom <= w.bottom
        and (left.text + right.text).upper() in w.token
        for w in captions
    )


def _away_from_title(words, points):
    labels = [w for _, w in _labels(words)]
    return bool(labels) and all(
        x < min(w.left for w in labels) - 30 or y < min(w.top for w in labels) - 30
        for x, y in points
    )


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


def _alone(words, value, *, caption=None):
    return not any(
        w is not value
        and w is not caption
        and abs(w.cy - value.cy) < value.height * 0.5
        and w.left < value.right + 0.65 * value.height
        and w.right > value.left - 0.65 * value.height
        for w in words
    )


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
    if not _alone(words, value):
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


def _application_panel(words):
    """A single printed set reference below the drawing-number label."""
    labels = [w for k, w in _labels(words) if k == "drawing_id"]
    if len(labels) != 1:
        return
    label = labels[0]
    candidates = [
        w
        for w in words
        if label.left - 4 < w.left
        and label.cy + 1 < w.cy < label.cy + 31
        and w.height > label.height * 0.75
        and w.token
    ]
    refs = [w for w in candidates if re.fullmatch(r"[A-Z]{2}\d{3,8}/APP/\d+(?:\.\d+)+", w.text)]
    if len(refs) != 1:
        return
    panel = refs[0]
    if (
        label.left < panel.left < label.right + 12
        and panel.height > label.height
        and _alone(words, panel)
        and not any(
            w is not panel
            and w.cy <= panel.bottom
            and (w.left < panel.right or tb.drawing_number(w.text))
            for w in candidates
        )
    ):
        return panel


def _offset_number(words, label):
    """Accept an intact multipart number offset to the right or indented below."""
    h = label.height
    if label.top < 825:
        return
    options = [
        w
        for w in words
        if label.left - h < w.left <= label.right + 2 * h and 0.7 * h < w.cy - label.cy <= 3.25 * h
    ]
    if len(options) != 1:
        return
    value = options[0]
    if (
        (
            1.15 * h < value.height < 2.8 * h
            or (
                0.6 * h < value.height <= 1.15 * h
                and value.left < label.right
                and value.top >= label.bottom
                and value.text.count("-") == 6
            )
        )
        and (value.left > label.right or abs(value.left - label.left) <= 1.6 * h)
        and re.fullmatch(r"[A-Z]{1,6}\d{3,9}(?:-[A-Z0-9_]{1,24}){3,8}-\d{3,8}", value.text)
        and tb.drawing_number(value.text)
        and _alone(words, value)
        and not sheet_reference.different_file(words)
    ):
        return tb.hit("drawing_id", value, "Drawing number", "layout")


def _block_issue(words, label, anchor, number, panel):
    """Restrict the extra search to printed title rows with corroborating cells."""
    h = label.height
    if label.top < 830 or label.left < 860:
        return
    row = sorted(
        (w for w in words if w.left >= anchor.left - 4 and abs(w.cy - label.cy) < 0.5 * h),
        key=lambda w: w.left,
    )
    tokens = [w.token for w in row]
    if panel and abs(label.cy - anchor.cy) <= h / 2 and label.left > panel.right:
        # The revision digit is centred on a much taller application number.
        candidates = [
            w
            for w in words
            if label.left - h < w.cx < label.right + 4 * h
            and label.bottom < w.cy <= panel.bottom + h
        ]
        if len(candidates) != 1:
            return
        value = candidates[0]
        if not (
            abs(value.cy - panel.cy) < h / 2
            and 0.8 * panel.height < value.height < 1.2 * panel.height
            and re.fullmatch(r"\d", value.text)
        ):
            return
    elif (
        panel
        and 0 < label.cy - panel.bottom < 30
        and label.token == "REV"
        and "SCALE" in tokens
        and "SHEET" in tokens
        and sheet_reference._numbered_sheet(words, tb.bbox(panel))
    ):
        if len(row) < 2 or row[-2] is not label:
            return
        value = row[-1]
        if not (0 < value.left - label.right < 2 * h and 1 < value.height / h < 3):
            return
    elif (
        number
        and 1.8 < (anchor.cy - label.cy) / h < 9
        and tokens
        in (
            ["SHEET", "SIZE", "SCALE", "STATUS", "REVISION"],
            ["SHEETSIZE", "SCALE", "STATUS", "REVISION"],
        )
    ):
        candidates = [
            w
            for w in words
            if label.left - h < w.cx < label.right + h and label.bottom < w.cy < anchor.top
        ]
        if len(candidates) != 1:
            return
        value = candidates[0]
        if not (
            0.65 < value.height / h < 3
            and value.top > label.cy
            and value.bottom < anchor.cy
            and any(
                re.fullmatch(r"A[0-5]", w.text)
                and row[0].left < w.cx < row[-3].left
                and abs(w.cy - value.cy) < h / 2
                for w in words
            )
        ):
            return
    elif (
        number
        and 0 < anchor.top - label.bottom < h
        and tokens[:2] == ["CLIENT", "NO"]
        and len(row) == 5
        and row[-2] is label
        and number["value"].startswith(row[2].text + "-")
        and label.left > number["bbox"][2]
    ):
        value = row[-1]
        if not (0 < value.left - label.right < h and 0.5 < value.height / h < 1.5):
            return
    else:
        return
    if (
        tb.revision(value.text)
        and re.fullmatch(r"(?:[A-Z]{1,2}\d{2,3}|\d)", value.text)
        and _alone(words, value, caption=label)
    ):
        return tb.hit("revision", value, "Revision", "layout")


def _component_pair(words, anchor, label):
    """Require all seven printed cells and a single aligned issue in the last column."""
    if not (anchor.top > 820 and abs(label.cy - anchor.cy) < anchor.height / 2):
        return
    scope = [
        w
        for w in words
        if anchor.left - 5 <= w.cx < label.left and anchor.cy + 1 < w.cy < anchor.cy + 44
    ]
    if not (
        14 <= len(scope) < 50
        and {"ORIGINATOR", "TYPE", "ROLE", "NUMBER"} <= {w.token for w in scope}
    ):
        return
    code = tb.segmented(scope)
    if (
        not code
        or code.right >= label.left
        or code.text.count("-") != 6
        or not tb.drawing_number(code.text)
        or sheet_reference.different_file(words)
    ):
        return
    candidates = [
        w for w in words if w.left > label.left - 2 and label.bottom < w.cy <= code.bottom + 3
    ]
    if len(candidates) != 1:
        return
    value = candidates[0]
    if (
        re.fullmatch(r"[A-Z]\d{2}", value.text)
        and code.top < value.cy < code.bottom
        and abs(value.left - label.left) < label.height
        and _alone(words, value)
    ):
        return {
            "drawing_id": {"value": code.text, "bbox": tb.bbox(code), "source": "component_cells"},
            "revision": {"value": value.text, "bbox": tb.bbox(value)},
        }


def _consent_reference(words, anchor):
    """An application caption has to identify itself and its distinct set code."""
    if anchor.cy >= 870:
        return False
    row = sorted(
        (w for w in words if w.left >= anchor.left - 55 and abs(w.cy - anchor.cy) < 1),
        key=lambda w: w.left,
    )
    if " ".join(w.text for w in row).upper() != "DEVELOPMENT CONSENT ORDER DRAWING NUMBER":
        return False
    below = [w for w in words if w.left >= row[0].left - 2 and 2 < w.cy - anchor.cy <= 18]
    return (
        len(below) == 1
        and re.fullmatch(r"TR[0-9]{6}/APP/[0-9]+(?:\.[0-9]+)+", below[0].text)
        and _alone(words, below[0])
    )


def _labelled_grid(words, drawings, labels):
    """Check a two-row highways number and its separate right-hand issue column."""
    if not 1 <= len(drawings) <= 2 or len(words) > 900:
        return
    anchor = max(drawings, key=lambda w: w.cy)
    if not (anchor.cy > 880 and anchor.left > 710 and 2 <= anchor.height <= 10):
        return
    if any(not _consent_reference(words, w) for w in drawings if w is not anchor):
        return
    revisions = [w for kind, w in labels if kind == "revision" and w.cy >= anchor.cy - 2]
    if len(revisions) != 1 or sheet_reference.different_file(words):
        return
    rev = revisions[0]
    if rev.left < anchor.right + 35 or rev.cy > anchor.cy + 36:
        return
    area = [w for w in words if w.cx > anchor.left - 3 and anchor.cy - 2 <= w.cy < anchor.cy + 52]
    left = [w for w in area if w.cx < rev.left - 1]
    right = [w for w in area if w.cx >= rev.left - 1]
    rows = tb.lines(left, tolerance=0.35)
    if len(rows) != 5:
        return
    label, upper, first, last, lower = rows
    if [w.token for w in label] != ["DRAWING", "NUMBER"] or any(w.right >= rev.left for w in left):
        return
    high = [w for w in upper if w.text != "|"]
    low = [w for w in lower if w.text != "|"]
    if [w.text.upper() for w in high] not in (
        ["HIGHWAYS", "ENGLAND", "PIN", "ORIGINATOR", "VOLUME"],
        ["HE", "PIN", "ORIGINATOR", "VOLUME"],
    ) or [w.text.upper() for w in low] != ["LOCATION", "TYPE", "ROLE", "NUMBER"]:
        return
    if len(first) != 3 or len(last) != 4:
        return
    parts = first + last
    patterns = (
        r"HE[0-9]{6}",
        r"[A-Z0-9]{2,6}",
        r"[A-Z0-9_]{2,12}",
        r"[A-Z0-9][A-Z0-9_]{1,20}",
        r"DR",
        r"[A-Z]{1,3}",
        r"[0-9]{4,7}",
    )
    headings = [high[0], *high[-2:], *low]
    if not all(
        re.fullmatch(pattern, part.text)
        and 0.7 < part.height / parts[0].height < 1.35
        and abs(part.left - heading.left) <= max(6, 1.6 * heading.height)
        and 0.4 * heading.height < abs(part.cy - heading.cy) < 3.3 * heading.height
        for part, heading, pattern in zip(parts, headings, patterns, strict=True)
    ):
        return
    if any(a.right >= b.left for row in (first, last) for a, b in zip(row, row[1:])):
        return
    code = tb.join(parts, "-")
    if not tb.drawing_number(code.text):
        return
    column = tb.lines(right, tolerance=0.35)
    if abs(rev.cy - anchor.cy) < 1.5:
        # Issue aligned with the drawing heading, spanning both value rows.
        if len(column) != 2 or column[0] != [rev]:
            return
        issue = column[-1]
        if len(issue) != 1 or not code.top < issue[0].cy < code.bottom:
            return
    else:
        # Where the project reference appears above Revision it must repeat
        # the first code verbatim. Never take it for the full identifier.
        if not (
            len(column) == 4
            and [w.token for w in column[0]] == ["PROJECT", "REF", "NO"]
            and len(column[1]) == 1
            and column[1][0].text == first[0].text
            and column[2] == [rev]
            and len(column[-1]) == 1
            and abs(column[0][0].cy - anchor.cy) < 1.5
            and column[-1][0].cy > rev.bottom
            and abs(column[-1][0].cy - last[0].cy) < last[0].height
        ):
            return
        issue = column[-1]
    value = issue[0]
    if not (
        re.fullmatch(r"[A-Z][0-9]{2}", value.text)
        and value.left >= rev.left - 2
        and value.left < rev.right + 3
        and 0.7 < value.height / parts[0].height < 1.35
        and _alone(words, value)
    ):
        return
    return {
        "drawing_id": {"value": code.text, "bbox": tb.bbox(code), "source": "component_cells"},
        "revision": {"value": value.text, "bbox": tb.bbox(value)},
    }


def _paired_fields(words, anchor, label):
    """Two complete values on one baseline under adjacent title headings."""
    h = anchor.height
    if not (
        anchor.token == "DRAWINGNUMBER"
        and anchor.top > 810
        and 2.5 < h < 11
        and 0.8 < label.height / h < 1.25
        and abs(anchor.cy - label.cy) < 0.35 * h
        and not sheet_reference.different_file(words)
    ):
        return
    row = sorted(
        (
            w
            for w in words
            if w.right > anchor.left - 1.5 * h
            and w.left < label.right + 3.5 * h
            and 0.55 * h < w.cy - anchor.cy < 4.3 * h
        ),
        key=lambda w: w.left,
    )
    if len(row) == 3:
        # A space after the section name belongs to the identifier.
        if pair := sheet_reference.section_reference(words):
            return {v["key"]: v for v in pair}
    if len(row) != 2:
        return
    code, issue = row
    # A value a little farther from its heading can be recovered only if
    # the opposite column confirms the alignment. Never extend a search
    # down the page for an isolated, missing revision.
    if (
        re.fullmatch(r"[A-Z]{2,5}\d{4,8}(?:-[A-Z0-9_]{1,14}){5}-\d{3,7}", code.text)
        and tb.drawing_number(code.text)
        and re.fullmatch(r"[A-Z]\d{2}", issue.text)
        and tb.revision(issue.text)
        and 1.25 * h < code.cy - anchor.cy < 3.65 * h
        and 1.25 * h < issue.cy - label.cy < 3.65 * h
        and abs(issue.cy - code.cy) < 0.2 * h
        and abs(code.left - anchor.left) < h
        and code.right + h < label.left
        and abs(issue.left - label.left) < 1.25 * h
        and abs(issue.height - code.height) < 0.25 * h
        and all(0.85 * h < w.height < 2 * h and _alone(words, w) for w in row)
    ):
        return {
            "drawing_id": tb.hit("drawing_id", code, "Drawing number", "layout"),
            "revision": tb.hit("revision", issue, "Revision", "layout"),
        }


def cells(words):
    """Keep a shared application reference out of the drawing-number field."""
    labels = _labels(words)
    drawings = [w for k, w in labels if k == "drawing_id"]
    applications = [w for k, w in labels if k == "application"]
    if drawings and not applications and (grid := _labelled_grid(words, drawings, labels)):
        return grid
    if drawings and not applications and (grid := _source_grid.read(words, drawings, labels)):
        return grid
    results = {}
    if len(drawings) == 1:
        anchor = drawings[0]
        if number := _below(words, anchor, "drawing_id") or _offset_number(words, anchor):
            results["drawing_id"] = number
    elif not drawings and len(applications) == 1:
        anchor = applications[0]
    else:
        return {}
    revisions = [w for k, w in labels if k == "revision" and w.left > anchor.right]
    if len(revisions) == 1:
        label = revisions[0]
        if drawings and not results and (pair := _component_pair(words, anchor, label)):
            return pair
        if abs(label.cy - anchor.cy) < 0.5 * min(label.height, anchor.height):
            revision = _below(words, label, "revision")
        else:
            # Some title blocks put the issue beside the sheet size. Require
            # the scale and paper-size cells too, to exclude revision histories.
            revision = component_grid.issue_by_size(words, list(results.values()))
        if not revision and drawings:
            revision = _block_issue(
                words, label, anchor, results.get("drawing_id"), _application_panel(words)
            )
        if revision:
            results["revision"] = revision
        if drawings and not applications and len(results) < 2:
            pair = _paired_fields(words, anchor, label)
            if pair and all(
                (v["value"], v["bbox"]) == (pair[k]["value"], pair[k]["bbox"])
                for k, v in results.items()
            ):
                results = pair
    return {k: {"value": v["value"], "bbox": v["bbox"]} for k, v in results.items()}


def read_cells(page):
    fields = _corner(page)
    return {
        "fields": fields or {},
        "outcome": (
            "check_original" if fields else "uncertain_text" if fields is None else "no_clear_cells"
        ),
    }
