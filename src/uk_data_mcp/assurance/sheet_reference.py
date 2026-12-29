"""Distinguish an individually labelled sheet from an application set."""

from __future__ import annotations

import re
from contextlib import closing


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


def missing_fields(words, glyphs, aspect, hits):
    """Never overrule an existing number or a conflicting issue."""
    if any(v["key"] == "drawing_id" for v in hits):
        return
    tail = [v for v in words if v.left > 620 and v.cy > 781]
    if not 8 <= len(tail) <= 450:
        return
    tokens = {w.token for w in tail}
    options = []
    if {"DRAWING", "NUMBER", "ORIGINATOR", "VOLUME", "REVISION"} <= tokens:
        options.extend(_native_tables(tail))
    if tokens & {"RHIF", "MODEL"}:
        options.extend(_other_tables(tail))
    if not options and tokens & {"ORIGINATOR", "OORRIIGGIINNAATTOORR"}:
        options = _glyph_copies(glyphs, aspect) or []
    if sum(v["key"] == "drawing_id" for v in options) != 1:
        return
    if len({v["value"] for v in [*options, *hits] if v["key"] == "revision"}) > 1:
        return
    for v in options:
        if not any(h["key"] == v["key"] for h in hits):
            yield v
