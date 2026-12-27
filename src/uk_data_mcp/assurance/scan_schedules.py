"""Read complete conditional kerb notes and the standard row of a pipe table.

The overview selects crops only. Keep the condition or table role in each
candidate, and require matching evidence from two close reads.
"""

from __future__ import annotations

import re

from PIL import Image, ImageOps

from .dimensions import _candidate, _segments
from .ruled_scans import bands, profile, rules
from .scan_notes import _QUALIFIERS, _repeat
from .title_block import Word, join, lines


def _kerb_targets(words):
    """Include nearby copies of the same detail whose 'mortar' is smudged."""
    notes = [w for w in words if w.token == "MORTAR" and w.confidence >= 30]
    if not 1 <= len(notes) <= 20 or not any(w.token in {"KERB", "KERBS"} for w in words):
        return
    seen = []
    for w in [*notes, *[v for v in words if re.fullmatch(r"[1-9]\d?\)", v.text)]]:
        x, y = round(w.cx), round(w.cy)
        if w.token != "MORTAR":
            if not any(abs(v.cy - y) < 16 and abs(v.cx - x) < 270 for v in notes):
                continue
            x -= 15
            y -= 8
        if any(abs(x - a) < 23 and abs(y - b) < 8 for a, b in seen):
            continue
        if 44 <= x <= 957 and 17 <= y <= 978:
            seen.append((x, y))
            yield x - 43, y - 17, x + 42, y + 21
        if len(seen) >= 8:
            return


def _kerb(words, rect):
    if not 11 <= len(words) <= 55:
        return
    x, t, r, b = rect
    rows = list(_segments(words))
    for row in rows:
        if len(row) != 5 or [v.text.lower() for v in row[1:]] != [
            "thick",
            "mortar",
            "(if",
            "kerbs",
        ]:
            continue
        fig = row[0]
        h = fig.height
        if not (m := re.fullmatch(r"([1-9]\d{0,2})mm", fig.text, re.I)) or not 2 < h < 10:
            continue
        if (
            min(fig.left - x, r - row[-1].right, fig.top - t) < 3
            or abs(row[2].cx - (x + r) / 2) > 12
        ):
            continue
        tail = [
            s
            for s in rows
            if abs(s[0].left - fig.left) < 1.3 * h and 0.85 * h < s[0].cy - fig.cy < 2.5 * h
        ]
        if len(tail) != 1:
            continue
        ref = join([*row, *tail[0]])
        phrase = join(tail[0]).text
        note = re.fullmatch(r"are dry laid (?:[-–] )?see note ([1-9]\d?)\)", phrase, re.I)
        if not note or ref.confidence < 85 or ref.bottom > b - 2:
            continue
        if any(
            w.token in _QUALIFIERS
            and fig.left - 3 * h < w.cx < row[-1].right + h
            and fig.cy - 1.6 * h < w.cy < ref.bottom + h
            for w in words
        ):
            continue
        result = _candidate(
            "thickness", "Mortar if kerbs are dry laid", fig, m[1], "mm", "value", "ocr", ref=ref
        )
        if result:
            return {
                **result,
                "context": f"Conditional on dry laying. Check note {note[1]} and the kerb detail.",
            }


def _ring(ink):
    """Check the crossed ring and projecting diagonal used for diameter.

    A slashed zero inside a number must never be discarded as a prefix.
    """
    if ink.height < 20 or not 0.57 < ink.width / ink.height < 0.80:
        return False
    grid = ink.resize((7, 7), Image.Resampling.BOX)
    dark = (
        (1, 1),
        (3, 1),
        (5, 1),
        (0, 3),
        (6, 3),
        (1, 5),
        (3, 5),
        (5, 5),
        (2, 4),
        (3, 3),
        (4, 2),
        (1, 6),
        (5, 0),
    )
    light = ((3, 0), (3, 6), (2, 2), (4, 4), (1, 3), (5, 3))
    return min(grid.getpixel(p) for p in dark) >= 115 and max(grid.getpixel(p) for p in light) < 83


def _standard_pipe(im, rect, read):
    """One ruled cell between a matching header and the following options."""
    words = read(im, rect, 11)
    if not 4 <= len(words) <= 24:
        return
    headings = [join(row) for row in lines(words) if join(row).text.upper() == "STANDARD PIPE SIZE"]
    if len(headings) != 1:
        return
    heading = headings[0]
    if heading.confidence < 45:
        return
    x, t, r, b = rect
    sx, sy = (r - x) / im.width, (b - t) / im.height
    dividers = rules(im, fraction=0.89)
    if len(dividers) < 3:
        return
    upper, lower = dividers[1:3]
    if not (
        t + dividers[0] * sy < heading.top < heading.bottom < t + upper * sy
        and 1.1 * heading.height < (lower - upper) * sy < 2.8 * heading.height
        and lower - upper > 18
    ):
        return
    values = [w for w in words if t + upper * sy < w.cy < t + lower * sy]
    if len(values) != 1 or abs(values[0].cx - heading.cx) > 0.42 * heading.height:
        return
    area = im.crop((0, upper + 4, im.width, lower - 4))
    ink = area.point(lambda v: 255 if v < 146 else 0)
    if not (box := ink.getbbox()):
        return
    groups = bands(profile(ink, True), 10)
    if not 5 <= len(groups) <= 7:
        return
    lo, hi = groups[0]
    ring = ink.crop((lo, 0, hi, ink.height))
    if not _ring(ring.crop(ring.getbbox())) or groups[1][0] - hi < 3:
        return
    a, y, c, d = box
    if (
        a < 10
        or c > im.width - 10
        or y < 1
        or d >= area.height
        or abs((a + c) * sx / 2 + x - heading.cx) > 3
    ):
        return
    suffix = ImageOps.expand(area.crop((hi, 0, c + 9, area.height)), 12, 255)
    found = read(suffix, (0, 0, 1000, 1000), 7)
    if len(found) != 1 or found[0].confidence < 88:
        return
    if not (m := re.fullmatch(r"([1-9]\d{1,3})mm", found[0].text, re.I)):
        return
    if len(groups) != len(m[1]) + 3 or not re.fullmatch(
        r"[Øø⌀∅]?" + re.escape(found[0].text), values[0].text, re.I
    ):
        return
    fig = Word(
        "Ø" + found[0].text,
        x + a * sx,
        t + (upper + 4 + y) * sy,
        x + c * sx,
        t + (upper + 4 + d) * sy,
        found[0].confidence,
    )
    result = _candidate(
        "diameter", "Standard pipe size", fig, m[1], "mm", "value", "ocr", ref=heading
    )
    if result:
        return {
            **result,
            "context": "Standard table entry only. Verify the installed option on the asset record.",
        }


def confirmed(overview, render, read, enhance):
    for rect in _kerb_targets(overview):
        first = _kerb(read(enhance(render(rect, 5200)), rect, 11), rect)
        if first:
            second = _kerb(read(enhance(render(rect, 6600)), rect, 11), rect)
            if second and first["context"] == second["context"] and _repeat(first, second):
                yield first

    if not any(w.token == "STANDARD" for w in overview):
        return
    headers = [
        join(row) for row in _segments(overview) if join(row).text.upper() == "STANDARD PIPE SIZE"
    ]
    if len(headers) != 1 or headers[0].confidence < 80:
        return
    heading = headers[0]
    x, y = round(heading.cx), round(heading.cy)
    if not (8 <= heading.height <= 12 and 80 <= x <= 920 and 16 <= y <= 951):
        return
    rect = (x - 80, y - 16, x + 80, y + 49)
    first = _standard_pipe(enhance(render(rect, 3800)), rect, read)
    if first:
        second = _standard_pipe(enhance(render(rect, 4600)), rect, read)
        if second and _repeat(first, second):
            yield first
