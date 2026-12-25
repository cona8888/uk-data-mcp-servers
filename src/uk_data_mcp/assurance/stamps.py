"""Locate possible oval office stamps on scan footers without assigning a record status."""

from __future__ import annotations

import datetime
import math
import re
from collections import Counter

from PIL import Image, ImageFilter

from .title_block import bbox, hit, join, lines, reliable, status_warnings


def dated_stamp(words):
    """A detached signed panel can coexist with an earlier approval status."""
    if status_warnings(words):
        return
    for row in lines(words):
        for a, b in zip(row, row[1:]):
            if (
                a.text.upper() != "AS"
                or b.text.upper() != "BUILT"
                or not 0 <= b.left - a.right < a.height
            ):
                continue
            heading = join([a, b])
            if not reliable(heading, 90) or not 7 <= heading.height <= 26:
                continue
            left, right = heading.left - 42, heading.right + 45
            near = [v for v in words if left < v.cx < right and -30 < v.cy - heading.cy < 57]
            if any(
                v.token
                in {
                    "NOT",
                    "NO",
                    "PROPOSED",
                    "PRELIMINARY",
                    "DRAFT",
                    "REQUIRED",
                    "CANCELLED",
                    "SUPERSEDED",
                    "OBSOLETE",
                    "SUBMIT",
                    "VOID",
                    "WITHDRAWN",
                    "REVIEW",
                    "REQUEST",
                    "FOR",
                }
                or (v not in (a, b) and abs(v.cy - a.cy) < 0.6 * heading.height and v.token)
                for v in near
            ):
                continue

            def unique(pattern):
                found = [
                    v
                    for v in near
                    if v.top > heading.bottom
                    and reliable(v, 85)
                    and re.fullmatch(pattern, v.text, re.I)
                ]
                return found[0] if len(found) == 1 else None

            date, when, by, company = map(
                unique, (r"date:?", r"\d\d?/\d\d?/\d{4}", r"by:?", r"company:?")
            )
            if not (date and when and by and company):
                continue
            if not (
                abs(date.cy - when.cy) < 3
                and date.right < heading.cx < when.left
                and abs(by.left - date.left) < 16
                and abs(company.left - date.left) < 12
                and 5 < by.cy - date.cy < 20
                and 5 < company.cy - by.cy < 20
            ):
                continue
            try:
                datetime.datetime.strptime(when.text, "%d/%m/%Y")
            except ValueError:
                continue
            item = hit("document_type", heading, "Dated as-built stamp", "ocr", value="as-built")
            return {**item, "source_text": heading.text, "pass": "stamp", "separate_mark": True}


def amendment_hint(words):
    """An amendment may be historic. Never classify the drawing from this."""
    for row in lines(words):
        for a, b in zip(row, row[1:]):
            if (
                a.text.upper() == "AS"
                and b.text.upper().rstrip(".") == "CONSTRUCTED"
                and reliable(a, 85)
                and reliable(b, 65)
                and 0 <= b.left - a.right < a.height
                and not any(
                    v.token and v not in (a, b) and a.left - 12 < v.cx < b.right + 15 for v in row
                )
            ):
                return {
                    "method": "ocr",
                    "review_required": True,
                    "confidence": min(a.confidence, b.confidence),
                    "label": "Possible as-constructed amendment, check current revision",
                    "bbox": bbox(join([a, b])),
                }


def oval_hint(foot):
    box = stamp_shape(foot)
    if not box:
        return
    left, t, r, b = box
    return {
        "method": "ocr",
        "confidence": None,
        "review_required": True,
        "label": "Possible oval stamp, check curved lettering",
        "bbox": [
            round(left * 1000 / foot.width),
            round(705 + t * 295 / foot.height),
            round(r * 1000 / foot.width),
            round(705 + b * 295 / foot.height),
        ],
        "pass": "stamp",
    }


def ovals(foot):
    """Look for broken outlines with clear space on either side of the ink.

    Use long, enclosed white runs to propose cross-sections through the
    middle of an oval. Test the perimeter before reading any lettering.
    This is only a visual pointer. An oval can denote many kinds of stamp.
    """
    width, height = foot.size
    if min(width, height) < 80 or width * height > 1_500_000:
        return
    dark = foot.point(lambda p: 255 if p < 160 else 0)
    pixels = dark.tobytes()
    counts = Counter()
    for y in range(25, height - 25):
        row = pixels[y * width : (y + 1) * width]
        for m in re.finditer(rb"\xff(\0{76,189})\xff", row):
            left, r = m.span(1)
            if left < 9 or r > width - 9:
                continue
            counts[(round((left + r) / 8), round(y / 9), round((r - left) / 8))] += 1
    if not counts or len(counts) > 6500:
        return
    spread = dark.filter(ImageFilter.MaxFilter(5)).load()
    arc = [(math.cos(i * math.pi / 24), math.sin(i * math.pi / 24)) for i in range(48)]
    seen = []
    best = []
    for (a, b, c), n in counts.most_common(80):
        x, cy, rx = 4 * a, 9 * b, 4 * c
        if n < 2 or not rx + 6 < x < width - rx - 6:
            continue
        if any(abs(x - u) < 8 and abs(cy - v) < 6 and abs(rx - z) < 6 for u, v, z in seen):
            continue
        seen.append((x, cy, rx))

        def score(y, ra, rb, k):
            return sum(
                bool(spread[round(x + sx * ra * k), round(y + sy * rb * k)]) for sx, sy in arc
            )

        for ra in (rx, rx + 3):
            if x - ra * 1.12 < 0 or x + ra * 1.12 >= width - 1:
                continue
            for aspect in (0.58, 0.63, 0.68, 0.73, 0.78):
                rb = round(ra * aspect)
                for offset in (-12, -8, -4, 0, 4, 8, 12):
                    y = cy + offset
                    if y - rb * 1.12 < 0 or y + rb * 1.12 >= height - 1:
                        continue
                    strength = score(y, ra, rb, 1)
                    if strength < 31:
                        continue
                    outside = score(y, ra, rb, 1.12)
                    if outside > 17:
                        continue
                    best.append((strength - outside * 0.6, x, y, ra, rb))
    accepted = []
    for strength, x, y, ra, rb in sorted(best, reverse=True):
        if strength < 26 or any(abs(x - u) < ra and abs(y - v) < rb for u, v in accepted):
            continue
        accepted.append((x, y))
        yield (x - ra, y - rb, x + ra, y + rb)
        if len(accepted) >= 2:
            break


def stamp_shape(foot):
    """Inscribed oval, with a middle row separated from curved top and bottom rows."""
    for box in ovals(foot):
        im = foot.crop(box).resize((200, 115), Image.Resampling.BILINEAR)

        def ink(rect):
            band = im.crop(rect)
            return sum(band.histogram()[:189]) / (band.width * band.height)

        top = ink((47, 4, 153, 30))
        middle = ink((32, 49, 168, 63))
        base = ink((40, 85, 160, 103))
        gap = max(ink((33, 37, 167, 45)), ink((33, 70, 167, 78)))
        if (
            0.045 < min(top, middle, base)
            and max(top, middle, base) < 0.48
            and gap < min(middle * 0.4, 0.07)
        ):
            return box
