"""Separated slash codes, aligned scale and status fields on older drawings."""

from __future__ import annotations

import re
from itertools import groupby

from .title_block import drawing_number, hit, join, lines, reliable, revision, status_warnings

_SLASH_SERIAL = re.compile(r"[1-9][0-9]{2,7}/[A-Z]{1,3}/[A-Z]{2,6}[0-9]{1,4}")


def conflicting_run(value, words):
    """Detect a different reading in a single component, including a short z versus 2."""
    if value.count("-") < 5:
        return False
    parts = value.split("-")
    for w in words:
        if not reliable(w, 35) or not drawing_number(w.text):
            continue
        other = w.text.split("-")
        if len(other) != len(parts):
            continue
        diffs = [(x, y) for x, y in zip(parts, other) if x != y]
        if len(diffs) == 1:
            x, y = diffs[0]
            if reliable(w, 72) or re.fullmatch(r"\d+[a-z]", x) or re.fullmatch(r"\d+[a-z]", y):
                return True
    return False


def _component(image, count, index):
    """Locate a field by its two printed hyphens. Demand two tall digits
    and a separate letter on the same baseline at lower-case height.
    """
    ink = image.point(lambda v: 255 if v < 107 else 0)
    bounds = ink.getbbox()
    if not bounds or not 0 < index < count - 1:
        return
    x, top, right, base = bounds
    h = base - top
    if not 17 <= h <= 74 or min(x, top, image.width - right, image.height - base) < 0.2 * h:
        return
    cuts = []
    for i in range(x, right):
        box = ink.crop((i, top, i + 1, base)).getbbox()
        if box and 0.32 * h < box[1] and box[3] < 0.81 * h:
            cuts.append(i)
    spans = []
    for _, group in groupby(enumerate(cuts), key=lambda pair: pair[1] - pair[0]):
        run = [v for _, v in group]
        if len(run) > 0.23 * h:
            spans.append((run[0], run[-1] + 1))
    if len(spans) != count - 1 or any(b - a > 0.75 * h for a, b in spans):
        return
    start, stop = spans[index - 1][1], spans[index][0]
    if not 1.7 * h < stop - start < 2.5 * h:
        return
    mask = ink.crop((start, top, stop, base))
    glyphs = []
    for on, group in groupby(enumerate(mask.getprojection()[0]), key=lambda t: t[1]):
        if on:
            cols = [n for n, _ in group]
            glyphs.append(mask.crop((cols[0], 0, cols[-1] + 1, h)).getbbox())
    if len(glyphs) != 3:
        return
    if not all(0.37 * h < r - a < 0.82 * h and b >= h * 0.9 for a, t, r, b in glyphs):
        return
    if max(g[1] for g in glyphs[:2]) > 0.12 * h or not 0.19 * h < glyphs[-1][1] < 0.39 * h:
        return
    margin = round(0.045 * h)
    return image.crop(
        (
            start - margin,
            max(0, top - round(0.65 * h)),
            stop + margin,
            min(image.height, base + round(0.65 * h)),
        )
    )


def lower_case(value, views, read):
    """Check a single disputed 2/z in a multi-part scanned number.

    Never replace digits by syntax. Require the full alternative on two
    views and confirm the separated field against the character heights.
    """
    parts = value.split("-")
    if len(parts) < 6 or not all(re.fullmatch("[A-Z0-9_]+", s) for s in parts):
        return
    alternatives = []
    for _, words in views:
        if len(words) != 1 or not reliable(words[0], 35):
            return
        other = words[0].text.split("-")
        if len(other) != len(parts):
            return
        diff = [i for i, (a, b) in enumerate(zip(parts, other)) if a != b]
        if len(diff) != 1:
            return
        n = diff[0]
        if not re.fullmatch(r"\d{2}2", parts[n]) or other[n] not in (
            parts[n][:-1] + "z",
            parts[n] + "z",
        ):
            return
        if len(other[n]) == 3:
            alternatives.append(words[0])
    if len(alternatives) < 2 or len({w.text for w in alternatives}) != 1:
        return
    expected = alternatives[0].text.split("-")
    n = next(i for i, group in enumerate(expected) if group.endswith("z"))
    results = []
    for image, _ in views:
        if not (crop := _component(image, len(parts), n)):
            return
        line = read(crop)
        if len(line) != 1 or not reliable(line[0], 65) or line[0].text != expected[n]:
            return
        results.append(line[0].confidence)
    if sum(v >= 80 for v in results) >= 2:
        return min(alternatives, key=lambda v: v.confidence)


def bilingual_number(words):
    """Locate a legacy bilingual cell even if the number has a broken font map."""
    if not 10 <= len(words) < 600:
        return
    foot = [v for v in words if v.left > 480 and v.cy > 820]
    if not {"RHIF", "LLUNIAD", "DRAWING", "NO", "REV", "SHEET", "SCALES"} <= {
        v.token for v in foot
    }:
        return
    rows = lines(foot)
    labels = []
    for row in rows:
        for left, right in zip(row, row[1:]):
            if (left.token, right.token) in {
                ("RHIF", "LLUNIAD"),
                ("DRAWING", "NO"),
            } and 0 < right.left - left.right < left.height:
                labels.append(join([left, right]))
    revs = [v for v in foot if v.token == "REV"]
    if len(labels) != 2 or len(revs) != 1:
        return
    a, b = sorted(labels, key=lambda v: v.cy)
    rev = revs[0]
    h = b.height
    if not (
        a.text.upper().startswith("RHIF")
        and b.text.upper().startswith("DRAWING")
        and abs(a.left - b.left) < 0.25 * h
        and 0.92 * h < b.cy - a.cy < 1.8 * h
        and 6 < h < 17
        and 0.38 * h < rev.height < 0.85 * h
        and abs(a.cy - rev.cy) < 0.5 * h
        and 5 * h < rev.left - b.right < 15 * h
        and all(abs(v.cx - rev.cx) > h or v.top <= rev.bottom for v in foot)
    ):
        return
    rect = (b.right + 0.68 * h, rev.cy - 0.55 * h, rev.left - 0.88 * h, b.bottom + 0.23 * h)
    if max(rect) > 1000 or any(
        v.left > rect[0]
        and v.right < rect[2]
        and a.top < v.cy < b.bottom
        and drawing_number(v.text)
        for v in foot
    ):
        return
    return rect


def read_bilingual(rect, check):
    reads = []
    for edge in (3500, 4900):
        row = check(rect, edge, 7)
        if len(row) != 1:
            return
        code = row[0]
        if not (
            re.fullmatch(r"[1-9]\d{2,6}/[A-Z]{1,4}/\d{1,4}[A-Z]?", code.text)
            and reliable(code, 85)
            and code.left > rect[0] + 1
            and code.right < rect[2] - 1
        ):
            return
        reads.append(code)
    a, b = reads
    if a.text == b.text and abs(a.cx - b.cx) < 1.8 and abs(a.cy - b.cy) < 1.8:
        return hit(
            "drawing_id",
            min(reads, key=lambda v: v.confidence),
            "Drawing number (bilingual title)",
            "ocr",
        )


def adjacent_revision(item, check):
    """Require the REV heading and its single printed character on two crops."""
    if not (
        re.fullmatch(r"\d{3,7}/[A-Z]{1,4}/\d{2,6}", item["value"])
        and item.get("confidence", 0) >= 83
        and item.get("label") == "Drawing number"
    ):
        return
    x, y, r, b = item["bbox"]
    h = b - y
    if not 7 < h < 18 or x < 650 or y < 800 or r + 2.14 * h > 1000 or b + 1.38 * h > 1000:
        return
    outer = (x - 5.6 * h, y - 2.37 * h, r + 2.14 * h, b + 1.38 * h)
    refs = []
    for edge in (4550, 4900):
        panel = check(outer, edge, 6)
        if status_warnings(panel):
            return
        revs = [
            v
            for v in panel
            if v.token == "REV"
            and reliable(v, 82)
            and 0.5 * h < v.cx - r < 1.6 * h
            and -0.6 * h < v.cy - y < 0.3 * h
        ]
        if len(revs) != 1:
            return
        refs.extend(revs)
    if abs(refs[0].cx - refs[1].cx) > 1.2 or not any(
        v.text == item["value"] and reliable(v, 83) for v in panel
    ):
        return
    if not any(
        v.token == "DRAWING"
        and reliable(v, 82)
        and v.right < x
        and abs(v.cy - (y + b) / 2) < 0.5 * h
        for v in panel
    ):
        return
    cx = refs[0].cx
    cell = (cx - 0.46 * h, y + 0.08 * h, cx + 0.46 * h, b + 0.08 * h)
    seen = []
    for edge in (3500, 4900):
        row = check(cell, edge, 7)
        if (
            len(row) != 1
            or not reliable(row[0], 89)
            or not re.fullmatch("[A-HJ-NP-Z]", row[0].text)
        ):
            return
        seen.extend(row)
    a, b = seen
    if (
        a.text == b.text
        and revision(a.text)
        and abs(a.cx - b.cx) < 1.2
        and abs(a.cy - b.cy) < 1.5
        and all(abs(v.cx - cx) < 0.22 * h and 0.62 * h < v.height < 1.1 * h for v in seen)
    ):
        return hit(
            "revision", min(seen, key=lambda v: v.confidence), "Revision (adjacent cell)", "ocr"
        )


def wrapped_code(item, words, check):
    """A continuation in the drawing cell must recur intact in the title.

    Return the original hit for unrelated layouts. Withhold a suspected
    fragment when the separator or full spelling cannot be confirmed.
    """
    if (
        item["key"] != "drawing_id"
        or item["label"] != "Drawing number"
        or not re.fullmatch(r"[A-Z]{2,8}\d[A-Z0-9]{0,4}/\d{1,4}", item["value"])
    ):
        return item
    x, t, r, b = item["bbox"]
    h = b - t
    if not (x > 650 and t > 810 and 5 <= h <= 22):
        return item
    rest = [
        v
        for v in words
        if abs(v.cx - (r + x) / 2) < 0.28 * h
        and 0.72 * h < v.cy - (t + b) / 2 < 1.5 * h
        and re.fullmatch("[A-Z]{3,10}", v.text)
    ]
    if not rest or not any(
        v.token == "PAGE" and 0 < v.left - r < 3 * h and 0 < t - v.cy < 2 * h for v in words
    ):
        return item
    if len(rest) != 1 or rest[0].confidence < 83:
        return
    expected = item["value"] + "/" + rest[0].text
    area = (max(0, x - 250), max(0, t - 135), min(1000, r + 12), t - h)
    for edge in (5200, 5600):
        repeat = [v for v in check(area, edge) if v.text == expected and v.confidence >= 70]
        if len(repeat) != 1:
            return
    return {
        **item,
        "label": "Drawing number (wrapped and confirmed)",
        "value": expected,
        "bbox": [x, t, r, round(rest[0].bottom)],
    }


def faded_locator(words):
    """A dark serial can survive when the field names disappear on a scan."""
    candidates = [
        v for v in words if v.cy >= 815 and v.cx >= 844 and _SLASH_SERIAL.fullmatch(v.text)
    ]
    if len(candidates) != 1:
        return
    v = candidates[0]
    if not any(
        re.fullmatch("[A-Z]", w.text) and 7 < w.left - v.right < 75 and abs(w.cy - v.cy) < 3
        for w in words
    ):
        return
    x, y = round(v.cx), round(v.cy)
    return max(0, x - 72), max(0, y - 76), min(1000, x + 88), min(1000, y + 38)


def _faded_fields(words):
    codes = [v for v in words if _SLASH_SERIAL.fullmatch(v.text)]
    if len(codes) != 1:
        return
    v = codes[0]
    row = sorted((w for w in words if abs(w.cy - v.cy) < v.height * 0.45), key=lambda w: w.cx)
    if len(row) != 2 or row[0] is not v:
        return
    rev = row[1]
    if not (
        re.fullmatch("[A-HJ-NP-Z]", rev.text)
        and 7 < rev.left - v.right < 75
        and 0.75 * v.height < rev.height < 1.4 * v.height
        and reliable(rev, 74)
    ):
        return
    headings = sorted(
        (w for w in words if 0.75 * v.height < v.cy - w.cy < 2.2 * v.height and w.cx > v.left - 4),
        key=lambda w: w.cx,
    )
    if (
        [w.token for w in headings] != ["DRAWING", "NO", "REV"]
        or not reliable(join(headings), 80)
        or max(w.cy for w in headings) - min(w.cy for w in headings) > 2.5
        or abs(headings[0].left - v.left) > 6
        or abs(headings[2].cx - rev.cx) > 6
    ):
        return
    return v, rev


def faded_title(first, second):
    """Use independently legible revision fields even if the serial is ambiguous."""
    a, b = _faded_fields(first), _faded_fields(second)
    if not a or not b:
        return []
    if any(abs(w.cx - v.cx) > 3 or abs(w.cy - v.cy) > 3 for w, v in zip(a, b, strict=True)):
        return []
    hits = []
    for i, (key, label) in enumerate((("drawing_id", "Drawing number"), ("revision", "Revision"))):
        left, right = a[i], b[i]
        if left.text != right.text or not reliable(join([left, right]), 70):
            continue
        if max(left.confidence or 0, right.confidence or 0) < 80:
            continue
        if i == 0 and (
            not drawing_number(left.text) or not re.search(r"[A-HJ-NP-Z][0-9]{2,4}$", left.text)
        ):
            continue
        value = min((left, right), key=lambda w: w.confidence or 0)
        hits.append(hit(key, value, label, "ocr"))
    return hits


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
    if h["key"] != "drawing_id" or h["method"] != "ocr":
        return False
    x, y, r, b = h["bbox"]
    if h["label"] == "Drawing number":
        # A PIN directly under Project is not the complete number when
        # other columns of the component table carry the rest of the code.
        if re.fullmatch(r"[A-Z]{1,5}\d{4,9}", h["value"]):
            heads = {w.token for w in words if x - 10 < w.cx < r + 95 and y - 25 < w.cy < y + 2}
            if {"PROJECT", "ORIGINATOR"} <= heads and any(
                3 < w.left - r < 64
                and abs(w.cy - (y + b) / 2) < 0.65 * (b - y)
                and re.fullmatch(r"[A-Z]{2,6}", w.text)
                for w in words
            ):
                return True
        # A notes column may cite a different drawing. Prefer abstention
        # when a second drawing label heads the actual footer to its right.
        if x < 750 and any(
            w.token == "DRAWING" and w.left > max(785, r + 55) and y - 35 < w.cy < y + 85
            for w in words
        ):
            return True
    if "/" in h["value"]:
        return False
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
