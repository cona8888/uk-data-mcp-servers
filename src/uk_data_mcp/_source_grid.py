"""Validate further complete, two-row drawing numbers on source PDFs.

Treat the heading rows as part of the evidence. Read only the current
revision cell. Never infer a separator inside a component or consult a
CAD filename, project code alone, or title history.
"""

from __future__ import annotations

import re

from .assurance import sheet_reference
from .assurance.title_block import Word, bbox, drawing_number, join, lines

_PROJECT = re.compile(r"H[AE][0-9]{6}")
_ISSUE = re.compile(r"[A-Z]\d{2}(?:\.\d{1,2})?", re.ASCII)


def _spells(words, text):
    return [w.text.upper() for w in words] == text.split()


def _centred(part, heading, h):
    return abs(part.cx - heading.cx) < 0.58 * h


def _aligned(parts, headings, h):
    return len(parts) == len(headings) and all(
        abs(v.left - w.left) < 0.85 * h for v, w in zip(parts, headings, strict=True)
    )


def _number(first, last):
    if len(first) != 3 or len(last) != 4:
        return
    patterns = (
        _PROJECT,
        r"[A-Z0-9]{2,6}",
        r"[A-Z0-9_]{2,12}",
        r"[A-Z0-9][A-Z0-9_]{1,22}",
        r"DR",
        r"[A-Z]{1,3}",
        r"[0-9]{4,7}",
    )
    parts = [*first, *last]
    if all(re.fullmatch(rule, v.text) for rule, v in zip(patterns, parts, strict=True)):
        code = join(parts, "-")
        if drawing_number(code.text):
            return code


def _side(area, revision, drawings, h):
    """A separate project reference may be empty. Check any printed repeat."""
    # The caption below the frame can state the complete component with
    # internal separators. Require both representations to agree character by character.
    x = revision.left - h * 0.48
    group = [w for w in area if w.cy < drawings[0].cy + h * 10]
    left = lines([w for w in group if w.cx < x], tolerance=0.35)
    right = lines([w for w in group if w.cx >= x], tolerance=0.35)
    if len(left) != 5 or len(right) not in (3, 4) or right[-2] != [revision] or len(right[-1]) != 1:
        return
    heading, upper, first, last, lower = left
    if not (
        _spells(heading, "DRAWING NUMBER")
        and _spells(lower, "LOCATION TYPE ROLE NUMBER")
        and len(first) == 3
        and all(w.right < x for r in left for w in r)
    ):
        return
    issue = right[-1][0]
    if not (
        -0.45 * h < issue.left - revision.left < 1.95 * h
        and 1.1 * h < issue.cy - revision.cy < 4 * h
        and abs(issue.cy - last[-1].cy) < h
        and 1.35 * h < issue.height < 2.5 * h
    ):
        return
    if _spells(upper, "PROJECT ORIGINATOR VOLUME") and _spells(right[0], "PROJECT REF. NO."):
        if len(drawings) != 1 or len(last) != 4 or not _aligned(first, upper, h):
            return
        if len(right) == 4 and (len(right[1]) != 1 or right[1][0].text != first[0].text):
            return
    elif _spells(upper, "HE PIN ORIGINATOR VOLUME") and _spells(right[0], "DESIGN STAGE"):
        if (
            len(drawings) != 2
            or len(right) != 4
            or len(right[1]) != 1
            or not re.fullmatch(r"[0-9]", right[1][0].text)
            or not 5 <= len(last) <= 9
            or not _aligned(first, [upper[0], *upper[2:]], h)
        ):
            return
        foot = [w for w in area if abs(w.cy - drawings[1].cy) < 0.45 * h]
        foot.sort(key=lambda w: w.left)
        if (
            len(foot) != 4
            or foot[0].text != first[1].text
            or not _spells(foot[1:3], "DRAWING NUMBER:")
            or not foot[3].text.startswith(first[0].text + "-")
        ):
            return
        # Keep the *printed* component. Underscores must be present in the footer.
        parts = foot[3].text.split("-")
        if len(parts) != 7 or parts[3].split("_") != [w.text for w in last[:-3]]:
            return
        last = [join(last[:-3], "_"), *last[-3:]]
    else:
        return
    code = _number(first, last)
    if (
        not code
        or not _aligned(last, lower, h)
        or len(drawings) == 2
        and code.text != foot[-1].text
    ):
        return
    return code, issue


def _ruled(area, revision, h):
    """Explicit hyphens in two rows, with a suitability row underneath."""
    rows = lines(area, tolerance=0.35)
    if len(rows) != 7:
        return
    title, high, first, last, low, labels, values = rows
    if (
        not _spells(title, "DRAWING NUMBER")
        or not _spells(high, "PROJECT | ORIGINATOR | VOLUME |")
        or not _spells(low, "LOCATION | TYPE | ROLE | NUMBER")
        or not _spells(labels, "SUITABILITY SUITABILITY DESCRIPTION REVISION")
        or not 3 <= len(values) <= 10
        or labels[-1] != revision
        or not re.fullmatch(r"S[0-9]", values[0].text)
        or not _centred(values[-1], revision, h)
        or not 1.35 * h < values[-1].cy - revision.cy < 2.8 * h
        or any(v.right >= revision.left for v in values[:-1])
    ):
        return
    if len(first) != 6 or not _spells(first[1::2], "- - -") or len(last) not in (3, 7):
        return
    if not all(_centred(v, w, h) for v, w in zip(first, high, strict=True)):
        return
    if len(last) == 3:
        location, pair, serial = last
        match = re.fullmatch(r"-(DR)-([A-Z]{1,2})-", pair.text)
        if (
            not match
            or not _centred(location, low[0], h)
            or not _centred(serial, low[-1], h)
            or abs(pair.left - low[1].cx) > 0.48 * h
            or abs(pair.right - low[5].cx) > 0.48 * h
            or not pair.left < low[2].cx < low[3].cx < low[4].cx < pair.right
        ):
            return
        last = [
            location,
            Word(match[1], pair.left, pair.top, low[3].cx, pair.bottom),
            Word(match[2], low[3].cx, pair.top, pair.right, pair.bottom),
            serial,
        ]
    else:
        if not _spells(last[1::2], "- - -") or not all(
            _centred(v, w, h) for v, w in zip(last, low, strict=True)
        ):
            return
        last = last[::2]
    if code := _number(first[::2], last):
        return code, values[-1]


def _inline(area, revision, h):
    """An issue beside a sheet count can sit below both number rows."""
    rows = lines(area, tolerance=0.4)
    if len(rows) != 8:
        return
    title, high, first, last, low, upper, values, bottom = rows
    if (
        not _spells(title, "DRAWING NUMBER")
        or not _spells(high, "PROJECT ORIGINATOR VOLUME")
        or not _spells(low, "LOCATION TYPE ROLE NUMBER")
        or not _spells(upper, "ORIGINAL PROJECT")
        or not _spells(bottom, "SIZE: REF. NO:")
        or len(values) != 10
        or not _spells(values[4:5], "SHEET:")
        or values[-2] != revision
        or not re.fullmatch(
            r"A[0-4] SCALE: 1:\d{1,6} \d{4,10} SHEET: \d{1,3} OF \d{1,3} REV: [A-Z]\d{2}",
            join(values).text.upper(),
            re.ASCII,
        )
        or len(first) != 6
        or len(last) != 7
        or not _spells(first[1::2], "- - -")
        or not _spells(last[1::2], "- - -")
    ):
        return
    if not (
        1 <= int(values[5].text) <= int(values[7].text)
        and 0 < values[-1].left - revision.right < 1.25 * h
        and all(
            abs(v.cx - heading.cx) < h * 2.12
            for v, heading in zip(
                [first[2], first[4], *last[2::2]], [*high[1:], *low[1:]], strict=True
            )
        )
    ):
        return
    if code := _number(first[::2], last[::2]):
        return code, values[-1]


def read(words, drawings, labels):
    if not 1 <= len(drawings) <= 2 or len(words) > 900 or sheet_reference.different_file(words):
        return
    drawings = sorted(drawings, key=lambda v: v.cy)
    anchor = drawings[0]
    h = anchor.height
    if (
        anchor.text.upper() != "DRAWING NUMBER"
        or anchor.left < 700
        or anchor.cy < 850
        or not 2 < h < 8
    ):
        return
    issues = [w for k, w in labels if k == "revision" and w.cy > anchor.cy - h]
    if len(issues) != 1 or issues[0].left < anchor.right + 10 * h:
        return
    rev = issues[0]
    area = [w for w in words if w.right >= anchor.left - 0.4 * h and w.cy >= anchor.cy - 0.6 * h]
    if not 17 < len(area) < 85 or any(w.left < anchor.left - h for w in area):
        return
    if any(
        a.right > b.left + 0.08 * h
        for row in lines(area, tolerance=0.35)
        for a, b in zip(row, row[1:])
    ):
        return
    if rev.text.upper() == "REVISION" and 3 * h < rev.cy - anchor.cy < 6 * h:
        found = _side(area, rev, drawings, h)
    elif len(drawings) == 1 and rev.cy - anchor.cy > 9 * h:
        found = _inline(area, rev, h) if rev.text.upper() == "REV:" else _ruled(area, rev, h)
    else:
        return
    if not found:
        return
    code, issue = found
    # Only accept two clean, separated data rows. A tiny decimal suffix,
    # competing code or additional issue outside the last cell warrants review.
    if not (3.4 * h < code.height < 6.2 * h and 1.15 * h < issue.height < 2.75 * h):
        return
    if not _ISSUE.fullmatch(issue.text) or not (code.right < issue.left or code.bottom < issue.top):
        return
    if any(
        w != issue and w != rev and w.left >= rev.left - h and w.cy >= rev.cy - 0.5 * h
        for w in area
    ):
        return
    if any(
        re.match(r"H[AE][0-9]{6}[-_]", w.text, re.I) and w.text.removesuffix(".dwg") != code.text
        for w in area
    ):
        return
    return {
        "drawing_id": {"value": code.text, "bbox": bbox(code), "source": "component_cells"},
        "revision": {"value": issue.text, "bbox": bbox(issue)},
    }
