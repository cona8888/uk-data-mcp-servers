"""Distinguish a painted record mark from invisible PDF search text.

A single PDFium line may contain unrelated map text, a title and a stamp.
Visible status evidence needs intact surrounding text and additional context.
A hidden heading may locate a bounded search, never supply a field.
"""

from __future__ import annotations

import re

from .. import _bridge_layout as layout
from . import title_block as tb


def locate(text, raw, hidden, bounds, rotation, transform):
    """Return only search hints. Never extract the entry in an invisible cell."""
    if len(raw) > 36000 or len(hidden) > 6500:
        return {}
    result = {}
    if len(hidden) < sum(not c.isspace() for c in raw):
        if re.search(r"\bas[- ]+(?:built|constructed)\b", raw, re.I):
            result["panel"] = True
        if re.search(r"\bawaiting approval\b", raw, re.I):
            result["approval"] = True
        return result
    # A vertically stacked title strip can be well to the left of the
    # usual corner. Use only the four headings to find a candidate crop.
    if len(raw) > 12000:
        return {}
    group = []
    for phrase in ("Drawing Number", "Purpose of Issue", "Revision", "Status"):
        hits = list(re.finditer(r"\b" + phrase + r"\b", raw, re.I))
        if len(hits) != 1:
            return {}
        box = transform(text.get_charbox(hits[0].start(), loose=True), bounds, rotation)
        group.append(tb.Word("", *box))
    head = group[0]
    if (
        not 120 < head.left < 840
        or not 750 < head.cy < 920
        or not all(abs(v.left - head.left) < 2 and 4 < v.height < 10 for v in group)
        or not all(18 < v.cy - u.cy < 38 for u, v in zip(group, group[1:]))
    ):
        return {}
    return {
        "column": (
            round(head.left) - 13,
            round(head.top) - 14,
            round(head.left) + 122,
            min(1000, round(group[-1].bottom) + 26),
        )
    }


def _context(layer, words, mark):
    def visible(word):
        return layer.clear(word) and not layer.translucent(word)

    h = mark.height
    # Require either a separate label or another occurrence in smaller
    # type. A history entry or a title cannot qualify on its own.
    if mark.token == "ASCONSTRUCTED" and h >= 12:
        return any(
            w.token == "CONSTRUCTED"
            and w.height < 0.72 * h
            and abs(w.cx - mark.cx) < 3 * h
            and w.cy > mark.cy + 3 * h
            and visible(w)
            for w in words
        )
    if mark.token != "ASBUILT":
        return False
    if any(
        v.token == "STATUS"
        and 0 < mark.left - v.right < 10 * h
        and abs(v.cy - mark.cy) < h
        and v.height < 0.8 * h
        and visible(v)
        for v in words
    ):
        return True
    return h >= 10 and any(
        v.token == "ASBUILT"
        and v.height < 0.55 * h
        and abs(v.cx - mark.cx) < 7 * h
        and 1.1 * h < mark.cy - v.cy < 3 * h
        and visible(v)
        for v in words
    )


def panel_mark(layer):
    """A single large mark or a labelled status with an unobscured margin."""
    if not layer or layer.orientation:
        return
    words = layer.words[0]
    if not 12 <= len(words) <= 1400 or tb.status_warnings(words):
        return
    readings = tb.status_hits(words, tb.anchors(words)[2], "layout")
    if len(readings) != 1 or readings[0]["label"] != "As-built stamp":
        return
    item = readings[0]
    x, y, r, b = item["bbox"]
    if not (790 < x < r < 991 and 268 < y < b < 970 and 5 <= b - y < 36):
        return
    mark = tb.Word(item["source_text"], x, y, r, b)
    if not _context(layer, words, mark):
        return
    margin = tb.Word("", x - 53, y - 3, min(1000, r + 28), b + 3)
    if not layer.clear(margin) or layer.translucent(margin):
        return
    for angle, group in layer.words.items():
        for v in group:
            q = layout.displayed(v, angle)
            if not (margin.left < q.cx < margin.right and margin.top < q.cy < margin.bottom):
                continue
            if angle or q.token not in {
                "AS",
                "BUILT",
                "CONSTRUCTED",
                "ASCONSTRUCTED",
                "ASBUILT",
                "STATUS",
                "DWG",
                "NOTES",
            }:
                return
    if any(
        w.token
        in {
            "NOT",
            "NON",
            "NO",
            "EXCEPT",
            "VOID",
            "DRAFT",
            "SUPERSEDED",
            "CANCELLED",
            "REQUIRED",
            "PROPOSED",
            "WITHDRAWN",
            "EXAMPLE",
            "SPECIMEN",
            "UNVERIFIED",
        }
        and x - 60 < w.cx < r + 40
        and abs(w.cy - mark.cy) < 2 * mark.height
        for w in words
    ):
        return
    return item


def _column(words):
    """Read complete, aligned, independently labelled cells from visible ink."""
    if not 12 <= len(words) <= 52 or tb.status_warnings(words):
        return
    headings = [v for v in words if v.token == "PURPOSE"]
    if len(headings) != 1:
        return
    anchor = headings[0]
    area = [v for v in words if anchor.left - 6 < v.cx < anchor.left + 100]
    if any(not w.token for w in area):
        return
    rows = tb.lines(area, tolerance=0.38)
    if len(rows) != 8:
        return
    values = [tb.join(row) for row in rows]
    if [v.token for v in values[::2]] != ["DRAWINGNUMBER", "PURPOSEOFISSUE", "REVISION", "STATUS"]:
        return
    _, code, _, mark, _, rev, _, status = values
    if not (
        all(abs(v.left - anchor.left) < 2.5 and tb.reliable(v, 80) for v in values)
        and all(5 < b.cy - a.cy < 22 for a, b in zip(values, values[1:]))
        and len(rows[1]) == len(rows[5]) == len(rows[7]) == 1
        and re.fullmatch(r"[A-Z0-9_]{2,8}(?:-[A-Z0-9_]{1,12}){3,7}-\d{3,7}", code.text)
        and tb.drawing_number(code.text)
        and code.right < anchor.left + 108
        and re.fullmatch(r"AS[ -]BUILT", mark.text, re.I)
        and status.text == "AB"
        and re.fullmatch(r"AB[0-9]{1,3}", rev.text)
        and tb.revision(rev.text)
        and tb.reliable(mark, 90)
        and tb.reliable(code, 85)
    ):
        return
    return [
        tb.hit("drawing_id", code, "Drawing number", "ocr"),
        tb.hit("revision", rev, "Revision", "ocr"),
        {
            **tb.hit("document_type", mark, "Purpose of issue", "ocr", value="as-built"),
            "source_text": mark.text,
        },
    ]


def read_column(rect, ocr):
    first = _column(ocr(rect, 5100))
    if not first:
        return []
    second = _column(ocr(rect, 6900))
    if not second or any(
        a["value"] != b["value"] or max(abs(v - w) for v, w in zip(a["bbox"], b["bbox"])) > 2
        for a, b in zip(first, second)
    ):
        return []
    return [
        {**a, "pass": "detail", "confidence": min(a["confidence"], b["confidence"])}
        for a, b in zip(first, second)
    ]


def dated(source, api, ocr, check):
    """Attach the separate adverse status from ink to the dated stamp."""
    rect = (856, 844, 993, 995)
    issues = []
    for edge in (5900, 7240):
        words = ocr(rect, edge)
        status = tb.competing_issue(words, "ocr")
        if not status or status["raw"].upper() != "AWAITING APPROVAL" or tb.status_warnings(words):
            return
        issues.append(status)
    if max(abs(a - b) for a, b in zip(issues[0]["bbox"], issues[1]["bbox"])) > 2:
        return
    if item := check(source, api):
        return {**item, "issue_cell": issues[0]}
