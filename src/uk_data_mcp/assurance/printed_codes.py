"""Separated slash codes, aligned scale and status fields on older drawings."""

from __future__ import annotations

import re

from .title_block import drawing_number, hit, join, lines, reliable, status_warnings


def sheet_row(words):
    """Read a serial and revision from the row containing the sheet counter.

    A separate contractor or originator reference is often printed immediately
    above this row. Never merge these fields or substitute letters for digits.
    """
    candidates = []
    if len(words) > 160:
        return
    for title in words:
        if title.token != "DRAWING" or not reliable(title, 72):
            continue
        h = title.height
        headings = sorted(
            (
                w
                for w in words
                if w.left > title.right
                and abs(w.cy - title.cy) < h * 0.52
                and w.token in {"NO", "NUMBER", "SHEET", "REV", "REVISION"}
                and reliable(w, 70)
            ),
            key=lambda w: w.left,
        )
        if len(headings) != 3:
            continue
        number, sheet, rev = headings
        if not (
            number.token in {"NO", "NUMBER"}
            and number.left - title.right < h
            and sheet.token == "SHEET"
            and rev.token in {"REV", "REVISION"}
        ):
            continue
        codes = [
            w
            for w in words
            if number.right < w.left
            and w.right < sheet.left
            and 0.65 * h < w.cy - title.cy < 3 * h
            and w.height > h
            and reliable(w, 68)
            and re.fullmatch(r"[A-Z0-9]{2,8}(?:[_/-][A-Z0-9]{2,8}){1,4}[_/-][0-9]{3,7}", w.text)
            and drawing_number(w.text)
        ]
        if len(codes) != 1:
            continue
        code = codes[0]
        if any(
            w.token
            and w != code
            and number.right < w.cx < sheet.left
            and abs(w.cy - code.cy) < h * 0.79
            for w in words
        ):
            continue
        revisions = [
            w
            for w in words
            if abs(w.cx - rev.cx) < h * 0.8
            and h * 0.75 < w.cy - rev.cy < h * 3
            and abs(w.cy - code.cy) < h * 1.1
            and reliable(w, 70)
            and re.fullmatch("[A-Z](?:[0-9]{1,2})?", w.text)
        ]
        found = [hit("drawing_id", code, "Drawing number on sheet row", "ocr")]
        if len(revisions) == 1:
            found.append(hit("revision", revisions[0], "Revision on sheet row", "ocr"))
        candidates.append(found)
    if len(candidates) == 1:
        return candidates[0]


# Two separators inside the same reference, not a series of dates.
_CODE = re.compile(
    r"(?:[A-Z]{1,5}[0-9]{1,6}/[0-9]{2,6}/[0-9]{2,6}|"
    r"[0-9]{4,7}/[A-Z]{1,4}[0-9]{1,4}/[A-Z]{1,4}[0-9]{1,5})"
)


def suspect(words):
    """Only revisit the right footer if a slash serial was observed in context."""
    if not 4 <= len(words) <= 200:
        return False
    area = [v for v in words if v.cy > 825 and v.left > 730]
    if not any(v.token == "NO" for v in area):
        return False
    return any(v.token in {"AS", "BUILT", "ASBUILT", "DRG", "DRAWING"} for v in area) and any(
        "/" in w.text and re.search(r"\d", w.text) for w in area
    )


def fragment(h, words):
    """Even an otherwise confident short code may be one component of a larger one."""
    if h["key"] != "drawing_id" or h["method"] != "ocr" or "/" in h["value"]:
        return False
    x, y, r, b = h["bbox"]
    if b - y > 30 or len(h["value"]) > 25:
        return False
    for w in words:
        if not abs(w.cy - (y + b) / 2) < 0.52 * (b - y):
            continue
        if (
            -1.5 < w.left - r < 1.4 * (b - y)
            and re.fullmatch(
                r"(?:[/\[{][0-9A-Z]{0,9}(?:/[0-9A-Z]{2,8})?|[0-9A-Z]{1,6}/[A-Z0-9]+)", w.text
            )
            or -1.5 < x - w.right < 1.4 * (b - y)
            and re.fullmatch(r"[A-Z0-9]+/", w.text)
            or w.left <= x + 2
            and r + 4 < w.right
            and w.text.startswith(h["value"] + "/")
        ):
            return True
    return False


def _parts(row):
    if not 3 <= len(row) <= 12:
        return
    for i, v in enumerate(row[:-2]):
        if v.token not in {"DRG", "DWG", "DRAWING"} or row[i + 1].token != "NO":
            continue
        parts = row[i + 2 :]
        if (
            not reliable(join([v, row[i + 1]]), 60)
            or not 1 <= len(parts) <= 5
            or parts[0].left - row[i + 1].right > 1.6 * v.height
            or any(
                b.left - a.right > max(1.4 * v.height, a.height * 1.35)
                for a, b in zip(parts, parts[1:])
            )
        ):
            continue
        # Only remove whitespace at the printed separators.
        if any(
            not (a.text.endswith("/") or b.text.startswith("/")) for a, b in zip(parts, parts[1:])
        ):
            continue
        code = join(parts, "")
        if (
            not _CODE.fullmatch(code.text)
            or not drawing_number(code.text)
            or not 5 <= code.height < 21
            or code.right - code.left > 150
        ):
            continue
        return v, code


def _box(words, heading):
    """Locate the short mark alongside SHEET No., never the adjacent number."""
    h = heading.height
    sheet = [
        v
        for v in words
        if v.token == "SHEET"
        and reliable(v, 83)
        and abs(v.left - heading.left) < h
        and h < v.cy - heading.cy < 4.3 * h
    ]
    if len(sheet) != 1:
        return
    head = sheet[0]
    row = sorted(
        [v for v in words if 0 < v.left - head.left < 15 * h and abs(v.cy - head.cy) < 0.93 * h],
        key=lambda v: v.left,
    )
    if (
        len(row) != 4
        or [v.token for v in row[2:]] != ["AS", "BUILT"]
        or row[0].token != "NO"
        or not row[1].text.isdigit()
        or not reliable(row[1], 53)
        or row[2].left - row[1].right < 0.45 * h
        or row[3].left - row[2].right > 1.2 * h
    ):
        return
    x, y, r, b = row[2].left - 2, head.cy - 1.38 * h, row[3].right + 2, head.cy + 0.36 * h
    if not (740 < x < r < 990 and 817 < y < b < 997 and 15 < r - x < 72):
        return
    if any(
        v.token
        in {"NOT", "PROPOSED", "VOID", "CANCELLED", "REFERENCE", "SUBMIT", "FOR", "REQUIRED", "TO"}
        and x - h < v.cx < r + 4 * h
        and y - h < v.cy < b + 1.6 * h
        for v in words
    ):
        return
    return x, y, r, b


def _caption(words, heading):
    """Recognise an isolated subject title, not an instruction to provide records."""
    for row in lines(words):
        if not re.fullmatch(
            r"AS BUILT (?:HIGHWAY|ROAD|SURFACE WATER|FOUL WATER|STORM WATER|SITE|BRIDGE) "
            r"(?:DRAINAGE|LAYOUT|DETAILS|SECTIONS|GENERAL ARRANGEMENT)",
            " ".join(v.token for v in row),
        ):
            continue
        label = join(row)
        if not reliable(label, 85) or abs(heading.left - label.left) > label.height:
            continue
        if (
            not 4 < label.height < 24
            or not 1.5 * label.height < heading.cy - label.cy < 17 * label.height
        ):
            continue
        nearby = [
            w
            for w in words
            if label.left - 5 < w.cx < label.right + 18 and abs(w.cy - label.cy) < 3 * label.height
        ]
        if any(
            w.token
            in {
                "NOT",
                "CANCELLED",
                "VOID",
                "DRAFT",
                "PROPOSED",
                "REQUIRED",
                "EXAMPLE",
                "REFER",
                "SUBMIT",
                "FOR",
            }
            for w in nearby
        ):
            continue
        if not any(
            w.token == "TITLE"
            and reliable(w, 83)
            and 0 < label.cy - w.cy < 3 * label.height
            and abs(w.left - label.left) < label.height
            for w in nearby
        ):
            continue
        if not any(
            w.token == "SHEET"
            and reliable(w, 85)
            and 0 < w.cy - label.cy < 3 * label.height
            and abs(w.left - label.left) < label.height
            for w in nearby
        ):
            continue
        return join(row[:2])


def fields(words):
    """Return a complete column and any separate printed status. No inference."""
    if not 5 <= len(words) <= 180 or status_warnings(words):
        return
    matches = [pair for row in lines(words) if (pair := _parts(row))]
    if len(matches) != 1:
        return
    heading, code = matches[0]
    if not any(
        v.token == "SCALE"
        and reliable(v, 75)
        and abs(v.left - heading.left) < 8
        and 0 < heading.cy - v.cy < 67
        for v in words
    ):
        return
    return code, _caption(words, heading), _box(words, heading)


def printed_title(a, b):
    if a and b and a.text == b.text and max(abs(a.cx - b.cx), abs(a.cy - b.cy)) < 3:
        item = hit("document_type", a, "As-built drawing title", "ocr", value="as-built")
        return {
            **item,
            "source_text": a.text,
            "confidence": min(a.confidence, b.confidence),
            "pass": "detail",
        }
