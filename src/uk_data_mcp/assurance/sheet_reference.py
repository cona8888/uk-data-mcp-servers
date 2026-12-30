"""Distinguish an individually labelled sheet from an application set."""

from __future__ import annotations

import re
from contextlib import closing

from .title_block import Word, hit, join, lines


def painted_corner(text, raw, hidden, bounds, rotation, transform):
    """Recover only a whole painted corner, spatially separate from hidden ink.

    A CAD exporter can combine a footer and distant contour labels in the
    same PDF text line. Never drop isolated characters from that line.
    Reject any unpainted text even in a margin around this panel.
    """
    import pypdfium2 as pdf

    if len(hidden) > 6500 or len(raw) > 18000:
        return []
    excluded = set(hidden)
    result = []
    for i, char in enumerate(raw):
        if char.isspace():
            continue
        x, y, right, bottom = transform(text.get_charbox(i, loose=True), bounds, rotation)
        if right < 805 or bottom < 829:
            continue
        obj = pdf.raw.FPDFText_GetTextObject(text, i)
        if (
            i in excluded
            or not obj
            or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) not in (0, 1, 2)
            or not char.isprintable()
            or not 0 < right - x < 35
            or not 0 < bottom - y < 40
            or right > 1000
            or bottom > 1000
        ):
            return []
        result.append(Word(char, x, y, right, bottom))
        if len(result) > 1200:
            return []
    return result


def component_pair(glyphs, aspect):
    """Keep both values only when a whole labelled table agrees at two spacings."""
    from .title_block import recognise, words_from_glyphs

    votes = []
    for spacing in (0.16, 0.12, 0.08):
        if spacing == 0.12 and votes:
            continue
        words = words_from_glyphs(glyphs, aspect, spacing=spacing)
        if not {"ORIGINATOR", "SUITABILITY", "VOLUME", "REVISION"} <= {w.token for w in words}:
            return []
        hits = recognise(words, "layout")
        issue_fields(words, hits)
        # A hyphen can touch the type and role at default spacing. Retry
        # only when no field was found and the full heading grid is present.
        # Never override a partial, ambiguous or contradictory result.
        if not hits and spacing == 0.16 and _joined_role(words):
            continue
        if (
            len(hits) != 2
            or {v["key"] for v in hits} != {"drawing_id", "revision"}
            or {v["label"] for v in hits} != {"Drawing number (components)", "Revision"}
            or any(v["bbox"][0] < 821 or v["bbox"][1] < 854 for v in hits)
        ):
            return []
        votes.append(hits)
    return votes[0] if len(votes) == 2 and votes[0] == votes[1] else []


def _joined_role(words):
    """Match a hyphenated group over distinct Type and Role headings."""
    rows = [
        line
        for line in lines(words, tolerance=0.36)
        if [w.token or w.text for w in line]
        == ["LOCATION", "|", "TYPE", "|", "ROLE", "|", "NUMBER"]
    ]
    if len(rows) != 1:
        return False
    location, start, kind, _, role, end, serial = rows[0]
    h = location.height
    groups = [
        v
        for v in words
        if location.left - h < v.cx < serial.right + h and h < location.cy - v.cy < 3 * h
    ]
    if len(groups) != 3:
        return False
    area, pair, number = sorted(groups, key=lambda v: v.cx)
    return (
        re.fullmatch(r"[A-Z]\d{1,4}", area.text)
        and re.fullmatch(r"-DR-[A-Z]{1,2}-", pair.text)
        and re.fullmatch(r"\d{4,6}", number.text)
        and abs(area.cx - location.cx) < h / 2
        and abs(start.cx - pair.left) < h / 2
        and pair.left < kind.cx < role.cx < pair.right
        and abs(end.cx - pair.right) < h / 2
        and abs(number.cx - serial.cx) < h / 2
        and max(w.cy for w in groups) - min(w.cy for w in groups) < h / 3
    )


def _rows(tail, label, cells):
    """Only take a full heading row with the expected columns and order."""
    for row in lines(tail, tolerance=0.38):
        for i, w in enumerate(row):
            if w.token != label:
                continue
            part = row[i:]
            if [v.token or v.text for v in part] != cells:
                continue
            if any(b.left < a.right for a, b in zip(part, part[1:])):
                continue
            yield part


def _wrapped(tail, revisions):
    """A trailing hyphen continues a drawing number on the next line."""
    if len(revisions) != 1:
        return
    for head, num, rev in _rows(tail, "DRAWING", ["DRAWING", "NUMBER", "REVISION"]):
        if rev.left - num.right < head.height * 10:
            continue
        under = [
            w
            for w in tail
            if head.left - head.height < w.cx < rev.left
            and 0.5 * head.height < w.cy - head.cy < head.height * 6.6
        ]
        pair = lines(under, tolerance=0.32)
        if len(pair) != 2:
            continue
        top, bottom = pair
        if (
            len(top) != 6
            or len(bottom) != 7
            or any(w.text != "-" for w in top[1::2] + bottom[1::2])
            or not all(1.2 < w.height / head.height < 3.3 for w in under)
            or any(a.right > b.left for row in pair for a, b in zip(row, row[1:]))
            or not 0.75 < (bottom[0].cy - top[0].cy) / top[0].height < 1.6
            or revisions[0]["bbox"][0] < rev.left - 2
            or not head.cy < revisions[0]["bbox"][1] < bottom[0].cy
        ):
            continue
        value = join(top + bottom, "")
        if re.fullmatch(
            r"[A-Z0-9]{5,10}-[A-Z]{2,5}-[A-Z0-9]{2,5}-[A-Z0-9_]{2,9}-DR-[A-Z]{1,2}-\d{4,6}",
            value.text,
        ):
            yield hit("drawing_id", value, "Drawing number (continued)", "layout")


def _number_status_revision(tail):
    """Read three cells under the full key for a project drawing code."""
    fields = "PROJECT - ORIGINATOR - ZONE - LEVEL - TYPE - ROLE - NUMBER STATUS REV".split()
    for heading in _rows(tail, "PROJECT", fields):
        head = heading[0]
        vals = sorted(
            (
                w
                for w in tail
                if head.left - head.height < w.cx
                and 0.65 * head.height < w.cy - head.cy < 3.8 * head.height
            ),
            key=lambda w: w.cx,
        )
        if len(vals) != 3:
            continue
        code, status, rev = vals
        if (
            re.fullmatch(
                r"[A-Z0-9]{3,10}-[A-Z]{2,6}-[A-Z0-9]{2,6}-[A-Z0-9_]{2,8}-DR-[A-Z]{1,2}-\d{4,6}",
                code.text,
            )
            and re.fullmatch(r"[A-Z]\d", status.text)
            and re.fullmatch(r"[A-Z]\d{2}(?:\.\d{1,2})?", rev.text)
            and abs(code.left - head.left) < head.height
            and code.right < status.left < status.right < rev.left
            and abs(heading[-2].cx - status.cx) < head.height
            and abs(heading[-1].cx - rev.cx) < head.height
            and max(v.cy for v in vals) - min(v.cy for v in vals) < head.height * 0.45
        ):
            yield hit("drawing_id", code, "Drawing number (project components)", "layout")
            yield hit("revision", rev, "Revision", "layout")


def _suitability(tail, code):
    for a, _, _, rev in _rows(
        tail, "SUITABILITY", ["SUITABILITY", "SUITABILITY", "DESCRIPTION", "REVISION"]
    ):
        if not 1 < a.cy - code["bbox"][3] < 7 * a.height:
            continue
        line = sorted(
            (
                w
                for w in tail
                if w.left >= a.left - 2 and 0.6 * a.height < w.cy - a.cy < 2.6 * a.height
            ),
            key=lambda w: w.cx,
        )
        if len(line) < 3:
            continue
        val = line[-1]
        complete = [w.token for w in line[:-1]] in (
            ["A", "APPROVED", "FOR", "STAGE", "COMPLETE"],
            ["S1", "FIT", "FOR", "COORDINATION"],
        )
        if (
            (re.fullmatch(r"[A-Z]\d", line[0].text) or complete)
            and re.fullmatch(r"[A-Z]\d{2}(?:\.\d{1,2})?", val.text)
            and (
                abs(val.left - rev.left) < a.height * 0.7
                # A short value can be centred under a much wider heading.
                # Require the whole code in the column and the complete
                # suitability description to distinguish it from an issue log.
                or (
                    complete
                    and rev.left <= val.left < val.right <= rev.right
                    and abs(val.cx - rev.cx) < a.height * 0.32
                )
            )
            and line[-2].right < rev.left - (1 if complete else 2) * a.height
            and max(v.cy for v in line) - min(v.cy for v in line) < a.height * 0.4
        ):
            yield hit("revision", val, "Revision", "layout")


def _size_cell(tail, code, hits):
    """Separate a paper size from the issue in an adjacent, labelled row."""
    cells = []
    for v in tail:
        if v.token not in {"SIZE", "REV"}:
            continue
        vals = [w for w in tail if abs(w.cy - v.cy) < v.height * 0.45 and w.left > v.right]
        if len(vals) == 1 and 0 < vals[0].left - v.right < 5 * v.height:
            cells.append((v, vals[0]))
    if len(cells) != 2:
        return
    (rev, issue), (size, paper) = sorted(cells, key=lambda p: p[0].cy)
    if not (
        rev.token == "REV"
        and size.token == "SIZE"
        and abs(size.left - rev.left) < rev.height
        and abs(issue.left - paper.left) < rev.height
        and 1.1 * rev.height < size.cy - rev.cy < 4 * rev.height
        and re.fullmatch(r"A[0-5]", paper.text)
        and re.fullmatch(r"[A-Z]\d{1,2}", issue.text)
        and 0 < rev.cy - code["bbox"][3] < 7 * rev.height
        and any(
            h["key"] == "revision" and h["value"] == issue.text and h["method"] == "layout"
            for h in hits
        )
    ):
        return
    for h in hits[:]:
        if (
            h["key"] == "revision"
            and h["method"] == "layout"
            and h["value"] == paper.text
            and abs(h["bbox"][0] - paper.left) < 1
            and abs(h["bbox"][1] - paper.top) < 1
        ):
            hits.remove(h)
    # Distinct job and sheet groups under a single drawing number heading.
    if not re.fullmatch(r"\d{2,4}-\d{3,5}", code["value"]):
        return
    row = sorted(
        [w for w in tail if abs(w.cy - sum(code["bbox"][1::2]) / 2) < 1.5], key=lambda w: w.cx
    )
    if len(row) != 2:
        return
    first, last = row
    if (
        first.text == code["value"]
        and re.fullmatch(r"\d{3,5}", last.text)
        and 0 < last.left - first.right < first.height * 0.48
        and abs(first.height - last.height) < 0.12 * first.height
        and first.left > 750
        and last.right < rev.left
        and any(
            w.token == "NO"
            and 0 < first.cy - w.cy < 1.55 * first.height
            and abs(first.left - w.cx) < first.height
            for w in tail
        )
        and not any(
            w.token in {"SHEET", "SHT", "PAGE", "REVISION"} and first.top - 10 < w.cy < last.bottom
            for w in tail
        )
    ):
        code.update(hit("drawing_id", join(row), "Drawing number (job and sheet)", "layout"))


def issue_fields(words, hits):
    tail = [v for v in words if v.left > 620 and v.cy > 781]
    if not 8 <= len(tail) <= 450:
        return
    codes = [v for v in hits if v["key"] == "drawing_id"]
    revisions = [v for v in hits if v["key"] == "revision"]
    tokens = {w.token for w in tail}
    if not codes and {"DRAWING", "NUMBER", "REVISION"} <= tokens:
        options = list(_wrapped(tail, revisions))
        if len(options) == 1:
            hits.extend(options)
    if not codes and not revisions and {"PROJECT", "ORIGINATOR", "ROLE", "STATUS", "REV"} <= tokens:
        options = list(_number_status_revision(tail))
        if len(options) == 2:
            hits.extend(options)
    if len(codes) != 1 or codes[0]["method"] != "layout":
        return
    if {"SIZE", "REV"} <= tokens and revisions:
        _size_cell(tail, codes[0], hits)
    if not revisions and {"ORIGINAL", "SIZE", "SCALE", "REV"} <= tokens:
        if issue := _large_digit(tail, codes[0]):
            hits.append(issue)
    if (
        not revisions
        and "SUITABILITY" in tokens
        and codes[0]["label"] == "Drawing number (components)"
    ):
        options = list(_suitability(tail, codes[0]))
        if len(options) == 1:
            hits.extend(options)


def _large_digit(tail, code):
    """A large issue digit beside an equally large application number."""
    if not re.fullmatch(r"[A-Z]{2}\d{3,8}/APP/\d+(?:\.\d+)+", code["value"]):
        return
    x, y, r, b = code["bbox"]
    if x < 700 or y < 810 or not 9 < b - y < 24:
        return
    labels = [v for v in tail if v.token == "REV" and r < v.left < r + 25 and 0 < y - v.cy < 20]
    if len(labels) != 1:
        return
    head = labels[0]
    options = [
        v for v in tail if head.left - 1 < v.cx < head.left + 26 and head.cy + 3 < v.cy < b + 4
    ]
    if len(options) != 1:
        return
    val = options[0]
    if (
        re.fullmatch(r"\d", val.text)
        and 0.85 * (b - y) < val.height < 1.15 * (b - y)
        and head.right < val.left
        and abs(val.cy - (y + b) / 2) < 0.3 * (b - y)
        and any(
            v.token == "DRAWING" and abs(v.cy - head.cy) < 1.5 and abs(v.cx - x) < 15 for v in tail
        )
        and any(
            re.fullmatch(r"A[0-5]", v.text)
            and v.right < head.left
            and 0 < head.left - v.right < 6
            and b < v.cy < b + 32
            for v in tail
        )
    ):
        return hit("revision", val, "Revision (large title cell)", "layout")


def _numbered_sheet(words, panel):
    """Require 'Sheet k of n' next to the bottom title and revision."""
    x, y, right, bottom = panel
    captions = [
        w
        for w in words
        if w.token == "SHEET" and x < w.left < right and bottom < w.cy < bottom + 36
    ]
    if len(captions) != 1:
        return False
    label = captions[0]
    row = sorted(
        (w for w in words if label.right < w.left < label.right + 50 and abs(w.cy - label.cy) < 4),
        key=lambda w: w.left,
    )
    if any(a.right > b.left + 0.15 * a.height for a, b in zip(row, row[1:])):
        return False
    text = "".join(w.token for w in row)
    match = re.fullmatch(r"(\d{1,3})OF(\d{1,3})REV(?:ISION)?[A-Z0-9.]{0,8}", text)
    return bool(match and 1 <= int(match[1]) <= int(match[2]) and int(match[2]) > 1)


def different_file(words):
    """A nearby CAD footer repeating the same reference with a different serial."""
    refs = [w for w in words if w.left > 730 and w.top > 815 and w.text.lower().endswith(".dwg")]
    if not 1 <= len(refs) <= 4:
        return False
    for ref in refs:
        prefix, _, serial = ref.text[:-4].rpartition("-")
        if prefix.count("-") < 4 or not re.fullmatch(r"\d{4,7}", serial):
            continue
        for word in words:
            if (
                word.text.startswith(prefix + "-")
                and word.text != ref.text[:-4]
                and re.fullmatch(r"\d{4,7}", word.text[len(prefix) + 1 :])
                and 0 <= ref.top - word.bottom <= 3 * word.height
                and word.left < ref.cx < word.right
                and word.height > ref.height
            ):
                return True
    return False


def reconcile(page, words, hits, issues):
    """A set reference alone cannot identify the numbered sheet within it."""
    # Share the geometry and ink checks with the separately pinned archive
    # worker. Only use its pure footer helper on an already opened page.
    from .._archive_worker import _footer

    ids = [h for h in hits if h["key"] == "drawing_id"]
    panels = [
        h
        for h in ids
        if h["method"] == "layout"
        and h["bbox"][0] > 600
        and h["bbox"][1] > 780
        and re.fullmatch(r"[A-Z]{2}\d{3,8}/APP/\d+(?:\.\d+)+", h["value"])
    ]
    if len(panels) != 1 or not _numbered_sheet(words, panels[0]["bbox"]):
        return
    issues.append("check_application_reference")
    hits.remove(panels[0])
    with closing(page.get_textpage()) as layer:
        ref = _footer(page, layer)
    # A component printed over the set number is insufficient on its own.
    # Never replace a different complete number elsewhere in the panel.
    x, y, right, bottom = panels[0]["bbox"]
    others = [h for h in ids if h is not panels[0]]
    for h in others:
        a, b, c, e = h["bbox"]
        if not (
            ref
            and h["method"] == "layout"
            and h["value"] == ref["source_text"].split("-")[0]
            and a < right
            and c > x
            and b < bottom
            and e > y
        ):
            hits[:] = [h for h in hits if h["key"] != "drawing_id"]
            return
    if ref:
        hits[:] = [h for h in hits if h["key"] != "drawing_id"]
        hits.append(
            {
                "key": "drawing_id",
                "value": ref["source_text"],
                "bbox": ref["bbox"],
                "label": "Drawing number (ProjectWise footer)",
                "method": "layout",
                "confidence": None,
            }
        )


def _glyph_copies(glyphs, aspect):
    """Repair one duplicated group only, with exact glyph and position equality.

    Do not infer a digit from a run of repeated letters. Every overdrawn
    glyph has to occupy the exact same box as its duplicate. Require the
    same two-row table under both baseline tolerances.
    """
    from collections import Counter

    from .title_block import recognise, words_from_glyphs

    counts = Counter(w for w in glyphs if w.left > 600 and w.top > 780)
    if (
        not 40 <= len(counts) <= 1200
        or not 18 <= sum(n == 2 for n in counts.values())
        or max(counts.values()) != 2
    ):
        return
    seen = []
    for tolerance in (0.41, 0.32):
        words = words_from_glyphs(list(counts), aspect, tolerance=tolerance)
        tokens = {w.token for w in words}
        if not {"PIN", "ORIGINATOR", "VOLUME", "LOCATION", "ROLE", "NUMBER", "TYPE"} <= tokens:
            return
        checked = recognise(words, "layout")
        ids = [h for h in checked if h["key"] == "drawing_id"]
        revs = [h for h in checked if h["key"] == "revision"]
        if (
            len(ids) != 1
            or len(revs) != 1
            or ids[0]["label"] != "Drawing number (components)"
            or not re.fullmatch(r"[A-Z]\d{2}", revs[0]["value"])
        ):
            return
        parts = ids[0]["value"].split("-")
        if len(parts) != 7 or len(set(parts)) != 7:
            return
        x, y, r, b = ids[0]["bbox"]
        fields = [w for w in words if x - 1 < w.cx < r + 1 and y <= w.cy <= b]
        top = [w for w in words if x - 3 < w.cx < r + 3 and y - 3 <= w.cy <= b + 1]
        headings = {"PIN", "ORIGINATOR", "VOLUME", "LOCATION", "TYPE", "ROLE", "NUMBER"}
        if any(w.token not in headings and w.text not in parts for w in fields):
            return
        columns = [w for w in top if w.token in headings]
        values = [w for w in top if w.text in parts]
        if len(columns) != 7 or len(values) != 7 or {w.token for w in columns} != headings:
            return

        def multiplicity(items):
            nums = set()
            for item in items:
                pieces = [
                    c
                    for c in counts
                    if item.left <= c.cx <= item.right and abs(c.cy - item.cy) < item.height * 0.27
                ]
                if "".join(v.text for v in sorted(pieces, key=lambda ch: ch.left)) != item.text:
                    return
                nums.update(counts[c] for c in pieces)
            return nums.pop() if len(nums) == 1 else None

        revision = [
            w
            for w in words
            if w.text == revs[0]["value"] and abs(w.cy - sum(revs[0]["bbox"][1::2]) / 2) < 1
        ]
        titles = [
            w for w in words if w.token == "REV" and abs(w.cy - sum(revs[0]["bbox"][1::2]) / 2) < 8
        ]
        if len(revision) != 1 or len(titles) != 1:
            return
        if {multiplicity(values + revision), multiplicity(columns + titles)} != {1, 2}:
            return
        if sum(w.text == parts[0] for w in words) != 2:
            return
        seen.append([ids[0], revs[0]])
    if seen[0] == seen[1]:
        return seen[0]


def _direction_title(tail, headings, origin, first, last, bottom):
    """A two-line reference without a repeat footer needs the whole title grid."""
    if [v.token for v in bottom] != "SECTION TYPE ID DIRECTION TYPE ROLE NUMBER".split():
        return
    top = sorted([*headings, origin], key=lambda w: w.cx)
    h = origin.height
    if (
        [v.token for v in top] != ["PROJECT", "ORIGINATOR", "VOLUME"]
        or abs(top[0].left - first[0].left) > h
        or abs(top[-1].cx - first[-1].cx) > h
        or any(abs(v.cx - col.cx) > h for v, col in zip(last, bottom[3:]))
    ):
        return
    for drawing, _, revision in _rows(tail, "DRAWING", ["DRAWING", "NUMBER", "REVISION"]):
        if not (
            abs(drawing.left - top[0].left) < h
            and 0.6 < (origin.cy - drawing.cy) / h < 2.1
            and revision.left > bottom[-1].right
        ):
            continue
        column = [
            v for v in tail if v.left > bottom[-1].right and revision.bottom < v.cy < last[0].cy
        ]
        if len(column) != 4:
            continue
        issue = min(column, key=lambda v: v.cy)
        stage = sorted((v for v in column if v is not issue), key=lambda v: v.cx)
        if (
            [v.token for v in stage] == ["PW", "STAGE", "CODE"]
            and all(abs(v.cy - stage[0].cy) < h / 2 for v in stage)
            and abs(stage[0].left - revision.left) < h
            and origin.cy < issue.cy < first[0].cy + h * 0.5
            and issue.bottom < stage[0].cy
            and stage[0].left <= issue.cx <= stage[-1].right
            and issue.height > h * 1.35
            and re.fullmatch(r"(?:[A-Z]\d{2}|\d{1,2})", issue.text)
        ):
            yield hit(
                "drawing_id", join(first + last, "-"), "Drawing number (components)", "layout"
            )
            yield hit("revision", issue, "Revision", "layout")


def _native_tables(tail):
    """Number rows above and below component headings in a printed title."""
    from .title_block import hit, join

    for w in tail:
        if w.token != "ORIGINATOR":
            continue
        headings = [
            item
            for item in tail
            if item.token in {"VOLUME", "PROJECT", "PIN", "HEPIN"}
            and -105 < item.cx - w.cx < 67
            and abs(item.cy - w.cy) < 0.78 * w.height
        ]
        if not any(t.token == "VOLUME" for t in headings):
            continue
        lower = [
            item
            for item in tail
            if item.token == "ROLE"
            and 0 < item.cx - w.cx < 63
            and 3.4 < (item.cy - w.cy) / w.height < 8.4
        ]
        if len(lower) != 1:
            continue
        role = lower[0]
        bottom = sorted(
            (
                v
                for v in tail
                if abs(v.cy - role.cy) < role.height * 0.45 and w.cx - 118 < v.cx < role.cx + 53
            ),
            key=lambda v: v.cx,
        )
        if not {"TYPE", "ROLE", "NUMBER"} <= {v.token for v in bottom}:
            continue
        number = next((v for v in bottom if v.token == "NUMBER" and v.cx > role.cx), None)
        if not number:
            continue
        box = [
            v
            for v in tail
            if min(t.left for t in headings) - 12 <= v.cx < number.right + 7
            and 0.65 * w.height < v.cy - w.cy
            and v.cy < role.cy - 0.56 * role.height
        ]
        if len(box) != 7:
            continue
        by_row = sorted(box, key=lambda v: v.cy)
        first = sorted(by_row[:3], key=lambda v: v.cx)
        last = sorted(by_row[3:], key=lambda v: v.cx)
        if not (
            abs(first[1].cx - w.cx) < w.height
            and abs(last[-1].cx - number.cx) < role.height
            and abs(last[-2].cx - role.cx) < role.height
            and min(v.cy for v in last) - max(v.cy for v in first) > w.height * 1.25
            and all(
                max(v.cy for v in row) - min(v.cy for v in row) < 0.5 * w.height
                for row in (first, last)
            )
            and all(v.height >= w.height * 1.36 for v in box)
        ):
            continue
        code = join(first + last, "-")
        if not re.fullmatch(
            r"[A-Z]{1,4}\d{5,8}-[A-Z]{2,5}-(?:[A-Z0-9]{2,6}|\d\.\d)-"
            r"[A-Z0-9_]{2,12}-[A-Z]{2}-[A-Z]{1,2}-\d{4,6}",
            code.text,
        ):
            continue
        if {"SECTION", "DIRECTION"} <= {v.token for v in bottom}:
            footers = [
                v
                for v in tail
                if v.top > role.bottom
                and 0 < v.cy - role.cy < 19
                and abs(v.left - first[0].left) < 8
                and "-" in v.text
            ]
            if len(footers) == 1 and footers[0].text == code.text:
                yield hit(
                    "drawing_id", footers[0], "Drawing number checked against components", "layout"
                )
            elif not footers:
                yield from _direction_title(tail, headings, w, first, last, bottom)
        elif (
            "LOCATION" in {v.token for v in bottom}
            and "PROJECT" in {v.token for v in headings}
            and sum(v.token == "REF" and v.cx > number.cx for v in tail) == 1
            and any(
                v.token == "REVISION" and v.left > number.cx and abs(v.cy - first[0].cy) < w.height
                for v in tail
            )
        ):
            yield hit("drawing_id", code, "Drawing number (components)", "layout")


def _other_tables(tail):
    from .title_block import hit, join, lines

    for row in lines(tail, tolerance=0.38):
        for i, label in enumerate(row):
            if label.token == "RHIF":
                names = row[i:]
                if [w.token for w in names] != [
                    "RHIF",
                    "Y",
                    "LLUN",
                    "DWG",
                    "NO",
                    "ADOLYGIAD",
                    "REVISION",
                ]:
                    continue
                values = sorted(
                    (
                        v
                        for v in tail
                        if v.left >= label.left - 3
                        and 1.1 * label.height < v.cy - label.cy < 2.55 * label.height
                    ),
                    key=lambda v: v.cx,
                )
                if len(values) != 2:
                    continue
                code, revision = values
                if (
                    re.fullmatch(r"[A-Z]\d{2,6}-[A-Z0-9]{1,5}(?:-\d{1,5}){1,4}", code.text)
                    and re.fullmatch(r"[A-Z]\d{2}", revision.text)
                    and abs(revision.left - names[-2].left) < label.height
                    and abs(code.left - label.left) < label.height
                    and abs(code.cy - revision.cy) < 1
                    and sum(
                        v.text == code.text.split("-")[0]
                        and abs(v.left - code.left) < 4
                        and 10 < code.cy - v.cy < 30
                        for v in tail
                    )
                    == 1
                ):
                    yield hit("drawing_id", code, "Rhif y Llun / Drawing number", "layout")
                    yield hit("revision", revision, "Adolygiad / Revision", "layout")
            if (
                label.token != "MODEL"
                or len(row[i:]) != 2
                or not re.fullmatch(r"\d{3,7}-\d{2,4}", row[i + 1].text)
            ):
                continue
            # A model number is only corroboration for the complete code
            # between the stacked Drawing/Number label and its issue cell.
            heads = [
                w
                for w in tail
                if w.token == "DRAWING" and 15 < label.cy - w.cy < 50 and 15 < label.cx - w.cx < 120
            ]
            for head in heads:
                if not any(
                    w.token == "NUMBER" and abs(w.cx - head.cx) < 4 and 1 < w.cy - head.cy < 9
                    for w in tail
                ):
                    continue
                rev = [
                    v
                    for v in tail
                    if v.token == "REV" and abs(v.cy - head.cy) < 2 and v.left > head.right
                ]
                if len(rev) != 1:
                    continue
                pieces = sorted(
                    (
                        v
                        for v in tail
                        if head.right < v.left < rev[0].left and abs(v.cy - head.cy) < 4
                    ),
                    key=lambda v: v.cx,
                )
                if (
                    len(pieces) == 3
                    and pieces[1].text == "-"
                    and join(pieces, "").text == row[i + 1].text
                ):
                    yield hit(
                        "drawing_id",
                        join(pieces, ""),
                        "Drawing number checked against model",
                        "layout",
                    )


def _identifier_table(tail):
    """A continuous code directly below a component key. Retain all seven fields."""
    columns = "PROJECT - ORIGINATOR - ZONE - LEVEL - FILE TYPE - ROLE - NUMBER REVISION"
    for project, *_, number, revision in _rows(tail, "PROJECT", columns.split()):
        h = project.height
        heading = sorted(
            (
                v
                for v in tail
                if project.left - h < v.cx < number.right and 0.6 < (project.cy - v.cy) / h < 2.2
            ),
            key=lambda v: v.cx,
        )
        if [v.token for v in heading] != ["DRAWING", "IDENTIFIER"]:
            continue
        values = sorted(
            (
                v
                for v in tail
                if project.left - h < v.cx < revision.right + 2 * h
                and 0.6 < (v.cy - project.cy) / h < 3.8
            ),
            key=lambda v: v.cx,
        )
        if len(values) != 2:
            continue
        code, issue = values
        if (
            abs(code.left - project.left) < h
            and abs(code.right - number.right) < 4 * h
            and code.right < revision.left
            and abs(issue.cx - revision.cx) < h
            and abs(issue.cy - code.cy) < h / 2
            and min(v.height for v in values) > 1.3 * h
            and re.fullmatch(
                r"[A-Z0-9]{3,10}-[A-Z]{2,6}-[A-Z0-9]{2,6}-[A-Z0-9]{2}-[A-Z]{2}-[A-Z]{1,2}-\d{4,6}",
                code.text,
            )
            and re.fullmatch(r"[A-Z]\d{2}", issue.text)
        ):
            yield hit("drawing_id", code, "Drawing identifier", "layout")
            yield hit("revision", issue, "Revision", "layout")


def _figure_table(tail):
    """Some drawing-number boxes contain a printed figure identifier."""
    for title in ("DRAWING NUMBER", "DRAWINGNUMBER"):
        for row in lines(tail, tolerance=0.38):
            n = len(title.split())
            if len(row) < n + 3 or [v.token for v in row[-3 - n : -3]] != title.split():
                continue
            label = join(row[-3 - n : -3])
            figure, number, rev = row[-3:]
            h = label.height
            if not (
                figure.token == "FIGURE"
                and rev.token == "REV"
                and re.fullmatch(r"\d{1,3}(?:\.\d{1,3})?[a-zA-Z]?", number.text)
                and 0 <= figure.left - label.right < h
                and 0 <= number.left - figure.right < h / 2
                and number.right < rev.left
                and min(figure.height, number.height) > h * 1.3
            ):
                continue
            status = sorted(
                (
                    v
                    for v in tail
                    if label.left - h < v.cx < rev.right and 2.1 < (label.cy - v.cy) / h < 3.1
                ),
                key=lambda v: v.cx,
            )
            if "".join(v.token for v in status) != "DRAWINGSTATUSFINAL":
                continue
            issues = [v for v in tail if abs(v.cx - rev.cx) < h and 0.4 < (v.cy - rev.cy) / h < 1.6]
            if len(issues) == 1 and re.fullmatch(r"\d{1,2}|[A-Z]", issues[0].text):
                yield hit("drawing_id", join([figure, number]), "Drawing number (figure)", "layout")
                yield hit("revision", issues[0], "Rev", "layout")


def section_reference(words):
    """Preserve a section designation and its space within a single drawing cell."""
    from .title_block import anchors, revision

    labels, issues, _ = anchors(words)
    if len(labels) != 1 or labels[0].token != "DRAWINGNUMBER":
        return
    title = labels[0]
    h = title.height
    headings = [
        w
        for w in issues
        if w.token in {"REV", "REVISION"}
        and w.left > title.right
        and abs(w.cy - title.cy) < 0.4 * h
    ]
    if len(headings) != 1 or title.top < 740 or not 2 < h < 14:
        return
    rev = headings[0]
    row = sorted(
        (
            w
            for w in words
            if title.left - h < w.cx < rev.right + 2 * h and 0.6 * h < w.cy - title.cy < 3.5 * h
        ),
        key=lambda w: w.left,
    )
    if len(row) != 3:
        return
    first, second, issue = row
    if not (
        re.fullmatch(r"[A-Z]{2,5}\d{5,8}-(?:[A-Z0-9]{2,8}-){1,4}(?i:section)", first.text)
        and re.fullmatch(r"[A-Z0-9]{1,3}-(?:[A-Z]{1,4}-){1,4}\d{3,7}", second.text)
        and len(first.text) + len(second.text) < 80
        and abs(first.left - title.left) < 1.5 * h
        and 0.05 < (second.left - first.right) / first.height < 0.48
        and second.right + h < rev.left
        and abs(issue.cx - rev.cx) < h
        and revision(issue.text)
        and all(
            0.75 < w.height / first.height < 1.25 and abs(w.cy - first.cy) < 0.2 * h for w in row
        )
    ):
        return
    return hit("drawing_id", join(row[:2]), "Drawing number (spaced)", "layout"), hit(
        "revision", issue, "Revision", "layout"
    )


def _centred_table(tail):
    """Seven values above their headings with a separate issue column."""
    origins = [w for w in tail if w.token == "ORIGINATOR"]
    if len(origins) != 1:
        return []
    origin = origins[0]
    h = origin.height
    if not 2 < h < 9:
        return []

    def row(offset):
        return sorted(
            (
                w
                for w in tail
                if -13 < (w.cx - origin.cx) / h < 21 and abs((w.cy - origin.cy) / h - offset) < 0.68
            ),
            key=lambda w: w.cx,
        )

    headers = row(-3.65)
    fields = row(0)
    middle = row(4.4)
    foot = row(8.5)
    if any(
        [w.token for w in line] != expected.split()
        for line, expected in (
            (headers, "DRAWING NUMBER PCF STAGE"),
            (fields, "PROJECT ORIGINATOR VOLUME SCHEME"),
            (middle, "LOCATION REVISION"),
            (foot, "TYPE ROLE NUMBER"),
        )
    ):
        return []
    upper, centre, lower = row(-1.7), row(2.25), row(6.84)
    if len(upper) != 4 or len(centre) != 2 or len(lower) != 4:
        return []
    values = [*upper[:3], centre[0], *lower[:3]]
    code = join(values, "-")
    issue = lower[-1]
    if (
        not re.fullmatch(
            r"[A-Z]{1,4}\d{5,8}-[A-Z]{2,5}-[A-Z0-9]{2,6}-[A-Z0-9]+(?:_[A-Z0-9]+){1,4}-[A-Z]{2}-[A-Z]{1,2}-\d{4,7}",
            code.text,
        )
        or not re.fullmatch(r"[A-Z]\d{2}", issue.text)
        or not re.fullmatch(r"PCF\d+", upper[-1].text)
        or not re.fullmatch(r"\d+", centre[-1].text)
        or any(
            abs(a.cx - b.cx) > 0.37 * h
            for a, b in zip(
                [*fields[:3], middle[0], *foot, middle[1]], [*values, issue], strict=True
            )
        )
        or any(not 1.31 < w.height / h < 2.3 for w in [*values, issue])
        or any(abs(q.cx - fields[-1].cx) > 0.37 * h for q in (upper[-1], centre[-1], issue))
        or len(
            [
                w
                for w in tail
                if headers[0].top <= w.cy <= foot[0].bottom and -13 < (w.cx - origin.cx) / h < 21
            ]
        )
        != 23
    ):
        return []
    return [
        hit("drawing_id", code, "Drawing number (components)", "layout"),
        hit("revision", issue, "Revision", "layout"),
    ]


def missing_fields(words, glyphs, aspect, hits):
    """Never overrule an existing number or a conflicting issue."""
    if any(v["key"] == "drawing_id" for v in hits):
        return
    tail = [v for v in words if v.left > 620 and v.cy > 781]
    if not 8 <= len(tail) <= 450:
        return
    tokens = {w.token for w in tail}
    options = []
    if {"DRAWING", "NUMBER"} <= tokens and any(w.token.endswith("SECTION") for w in tail):
        options.extend(section_reference(tail) or [])
    if {"DRAWING", "NUMBER", "ORIGINATOR", "VOLUME", "REVISION"} <= tokens:
        options.extend(_native_tables(tail))
        if not options and {"SCHEME", "LOCATION", "PCF", "STAGE"} <= tokens:
            options.extend(_centred_table(tail))
    if tokens & {"RHIF", "MODEL"}:
        options.extend(_other_tables(tail))
    if {"IDENTIFIER", "PROJECT", "ZONE", "LEVEL", "REVISION"} <= tokens:
        options.extend(_identifier_table(tail))
    if {"FIGURE", "REV", "FINAL"} <= tokens:
        options.extend(_figure_table(tail))
    if not options and tokens & {"ORIGINATOR", "OORRIIGGIINNAATTOORR"}:
        options = _glyph_copies(glyphs, aspect) or []
    if sum(v["key"] == "drawing_id" for v in options) != 1:
        return
    if len({v["value"] for v in [*options, *hits] if v["key"] == "revision"}) > 1:
        return
    for v in options:
        if not any(h["key"] == v["key"] for h in hits):
            yield v
