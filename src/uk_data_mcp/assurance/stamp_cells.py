"""Find candidate cells before OCR. Geometry alone cannot assign a drawing status."""

from __future__ import annotations

import re

from PIL import Image

from .title_block import bbox, join, lines, reliable

NEGATIVE = {
    "NOT",
    "NO",
    "NON",
    "REQUIRED",
    "PROPOSED",
    "OBSOLETE",
    "PRELIMINARY",
    "EXAMPLE",
    "CANCELLED",
    "TENDER",
    "VOID",
    "WITHDRAWN",
    "SUPERSEDED",
    "DRAFT",
    "REJECTED",
}


def _bands(values, gap):
    start = end = None
    for i, active in enumerate(values):
        if not active:
            continue
        if end is None or i - end > gap:
            if end is not None:
                yield start, end + 1
            start = i
        end = i
    if end is not None:
        yield start, end + 1


def _edges(img, rect, y1, y2, centre):
    # The left and right borders must span the full height of this cell.
    x, y, r, b = rect
    core = img.crop((0, y1, img.width, y2))
    v = core.point(lambda p: 255 if p < 148 else 0).resize((img.width, 1), Image.Resampling.BOX)
    edges = [
        (x + a * (r - x) / img.width, x + c * (r - x) / img.width)
        for a, c in _bands([p > 211 for p in v.tobytes()], 1)
        if c - a <= img.width * 0.04
    ]
    ls = [e for e in edges if e[1] < centre.left]
    rs = [e for e in edges if e[0] > centre.right]
    if not ls or not rs:
        return
    left = ls[-1][1]
    right = rs[0][0]
    if right - left < 76 or abs((right + left) * 0.5 - centre.cx) > 0.08 * (right - left):
        return
    return left, right


def _basis(words, bottom, left, right):
    # Only quote an actual statement, including the verb "supplied".
    # Do not infer what was supplied or who was responsible.
    rows = lines([v for v in words if left < v.cx < right and 0 < v.cy - bottom < 37])
    if len(rows) < 2 or not rows[1]:
        return
    seq = rows[0] + rows[1][:1]
    if re.fullmatch(
        r"THIS ASBUILT DRAWING IS BASED ON INFORMATION SUPPLIED", " ".join(w.token for w in seq)
    ) and all(reliable(w, 80) for w in seq):
        span = join(seq)
        return {"basis": "supplied_information", "raw": span.text, "bbox": bbox(span)}


def inset_title(img, rect, words, rules):
    """Find a centred two-line AS BUILT / DRAWING inside a closed title cell.

    A title printed in a report illustration does not confirm the presence
    of a stamp. Leave the mark and title as separate kinds of evidence.
    """
    if not words or len(words) > 140 or not 3 <= len(rules) <= 20:
        return
    x, y, r, b = rect
    scale = (b - y) / img.height
    if any(
        w.token in NEGATIVE - {"NO"} or w.text in {"□", "☐", "☑", "[", "]", "[]"} for w in words
    ):
        return
    for idx, (_, a) in enumerate(rules[:-2]):
        z, _ = rules[idx + 1]
        top, bottom = y + a * scale, y + z * scale
        if not 24 < bottom - top < 0.55 * (b - y):
            continue
        inside = [w for w in words if top < w.cy < bottom and x < w.cx < r]
        parts = sorted(
            [w for w in inside if w.token in {"AS", "BUILT", "DRAWING"}], key=lambda v: v.left
        )
        if (
            len(parts) != 3
            or {w.token for w in parts} != {"AS", "BUILT", "DRAWING"}
            or not all(reliable(w, 87) for w in parts)
        ):
            continue
        first, last = [v for v in parts if v.token != "DRAWING"]
        if first.token != "AS":
            continue
        caption = next(w for w in parts if w.token == "DRAWING")
        mark = join([first, last])
        h = mark.height
        if not (
            5 < h < 16
            and 0 < last.left - first.right < h
            and abs(last.cy - first.cy) < 0.25 * h
            and 0.85 * h < caption.cy - mark.cy < 2.2 * h
            and abs(caption.cx - mark.cx) < h
            and caption.bottom < bottom - h
        ):
            continue
        edges = _edges(img, rect, a, z, mark)
        if not edges:
            continue
        left, right = edges
        if any(
            w.token
            and left < w.cx < right
            and w not in parts
            and not (
                w.cx < left + 0.22 * (right - left)
                and w.height < h * 0.65
                and w.bottom < first.cy
                and w.token not in NEGATIVE
            )
            for w in inside
        ):
            continue
        return join([first, last, caption])


def framed(img, rect, words, rules):
    """Identify a whole mark inside a ruled cell, even if the outline is unclear."""
    if not words or len(words) > 520:
        return
    x, y, r, b = rect
    scale = (b - y) / img.height
    rows = lines(words)
    bars = [(y + scale * (start + end) / 2, start, end) for start, end in rules]
    for row in rows:
        for first, last in zip(row, row[1:]):
            if (first.token, last.token) != (
                "AS",
                "BUILT",
            ) or last.left - first.right > first.height:
                continue
            pair = join([first, last])
            height = pair.height
            if not 5.5 < height < 45 or not reliable(pair, 35):
                continue
            above = [v for v in bars if 0 < pair.top - v[0] < height * 0.86]
            below = [v for v in bars if 0 < v[0] - pair.bottom < height * 0.86]
            if len(above) != 1 or len(below) != 1:
                continue
            top, _, a = above[0]
            bottom, z, _ = below[0]
            if not 1.12 * height < bottom - top < 2.4 * height or not 0 < a < z < img.height:
                continue
            edges = _edges(img, rect, a, z, pair)
            if not edges:
                continue
            left, right = edges
            local = [
                v
                for v in words
                if left < v.cx < right and top < v.cy < bottom and v not in (first, last)
            ]
            if any(v.text in {"□", "☐", "○", "[", "]", "[]"} or v.token in NEGATIVE for v in local):
                continue
            if any(
                v.token in NEGATIVE
                and left < v.cx < right
                and top - height < v.cy < bottom + 0.5 * height
                for v in words
            ):
                continue
            note = _basis(words, bottom, left, right)
            if note:
                if height < 12 or local:
                    continue
            elif not (
                len(local) == 1
                and re.fullmatch(r"ST[AEO]TUS", local[0].token)
                and reliable(local[0], 50)
                and local[0].cx < left + (right - left) * 0.17
                and local[0].right < pair.left - height
                and any(
                    w.token == "REVISIONS"
                    and reliable(w, 85)
                    and 0 < top - w.cy < 3 * height
                    and left < w.cx < right
                    for w in words
                )
            ):
                continue
            # Only trim the four detected rules, never words in the cell.
            pad = min(1.35, height * 0.07)
            yield ((left + 1, y + scale * a + pad, right - 1, y + scale * z - pad), pair, note)


def overprints(img, rect):
    """Locate large mid-tone lettering behind dark lines and above a project title."""
    x, y, r, b = rect
    width, height = img.size
    mid = img.point(lambda n: 255 if 70 < n < 206 else 0)
    horizontal = mid.resize((1, height), Image.Resampling.BOX).tobytes()
    for a, z in _bands([n > 28 for n in horizontal], max(1, round(height * 0.006))):
        h = (z - a) * (b - y) / height
        if not 16 <= h <= 48 or a <= 2 or z >= height - 2:
            continue
        stripe = mid.crop((0, a, width, z))
        vertical = stripe.resize((width, 1), Image.Resampling.BOX).tobytes()
        blocks = [
            (i, j)
            for i, j in _bands([v > 75 for v in vertical], max(1, round(width * 0.016)))
            if j - i > 0.028 * width
        ]
        if not blocks:
            continue
        lft = blocks[0][0]
        rt = blocks[-1][1]
        if not (2.55 < (rt - lft) / (z - a) < 5.9 and 0.35 * width < rt - lft < 0.84 * width):
            continue
        if min(lft, width - rt) < 0.04 * width:
            continue
        left = x + (r - x) * lft / width
        right = x + (r - x) * rt / width
        # Avoid an overprint candidate on a row of dark text.
        raw = img.crop((lft, a, rt, z))
        if sum(raw.histogram()[:65]) > 0.14 * raw.width * raw.height:
            continue
        yield (
            left - 0.13 * h,
            y + (b - y) * a / height - 0.09 * h,
            right + 0.14 * h,
            y + (b - y) * z / height + 0.1 * h,
        )


def issue_row(words):
    """Use history only to decide where to look for an independent overprint."""
    if not {"REVISIONS", "DESCRIPTION"} <= {w.token for w in words}:
        return
    for row in lines(words):
        for a, b, c in zip(row, row[1:], row[2:]):
            if (a.token, b.token, c.token) == ("AS", "BUILT", "ISSUE") and all(
                reliable(w, 85) for w in (a, b, c)
            ):
                if not any(w.token in NEGATIVE for w in row):
                    return join([a, b, c])


def rotated_title(words):
    """A complete drawing title on a rotated inset. A note in isolation is insufficient."""
    heads = {v.token for v in words if reliable(v, 80)}
    if not {"DATE", "SCALE", "DRAWN", "REFERENCE"} <= heads or heads & (NEGATIVE - {"NO"}):
        return
    for row in lines(words):
        if (
            len(row) >= 3
            and row[0].token == "AS"
            and row[1].token in {"CONSTRUCTED", "BUILT"}
            and row[2].token in {"DETAIL", "DETAILS", "PLAN", "DRAWING"}
            and all(reliable(v, 90) for v in row[:3])
            and not any(v.left - row[2].right < row[2].height * 1.5 for v in row[3:])
        ):
            name = join(row[:3])
            if any(
                v.token == "NO"
                and name.left - 3 * name.height < v.cx < name.right + name.height
                and abs(v.cy - name.cy) < 2 * name.height
                for v in words
            ):
                continue
            if not any(
                v.token == "DATE"
                and 1.25 * name.height < name.cy - v.cy < 7.4 * name.height
                and -name.height * 2 < name.left - v.right < name.height * 4
                for v in words
            ):
                continue
            if not any(
                v.token == "REFERENCE"
                and 0 < v.cy - name.cy < 5 * name.height
                and name.left - 2 * name.height < v.cx < name.right
                for v in words
            ):
                continue
            return name
