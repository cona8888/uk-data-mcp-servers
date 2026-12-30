"""Read explicit record wording and keep visual stamp hints separate from status."""

from __future__ import annotations

import datetime
import math
import re
from collections import Counter

from PIL import Image, ImageFilter, ImageOps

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


def _explicit_pair(a, b):
    return (
        (a.text.upper(), b.text.upper()) in {("AS", "BUILT"), ("(AS", "BUILT)")}
        and 0 <= b.left - a.right < 1.3 * a.height
        and abs(a.cy - b.cy) < 0.45 * a.height
        and min(a.confidence or 0, b.confidence or 0) >= 70
    )


def _title_mark(mark):
    item = hit("document_type", mark, "As-built drawing title", "ocr", value="as-built")
    return {**item, "source_text": mark.text, "pass": "outline"}


def level_title(words):
    """An as-built levels title is evidence about levels, not a whole-asset sign-off."""
    if len(words) > 200 or status_warnings(words):
        return
    rows = lines([v for v in words if v.token and v.cx > 720 and v.cy > 665])
    for n, row in enumerate(rows[:-2]):
        if not (
            3 <= len(row) <= 5
            and _explicit_pair(*row[-2:])
            and row[-3].token
            in {"DECK", "MEMBRANE", "INVERT", "SLAB", "ROAD", "GROUND", "DRAINAGE"}
            and all(reliable(v, 87) for v in row)
        ):
            continue
        mark = join(row[-2:])
        h = mark.height
        if not 5 < h < 18 or any(b.left - a.right > h for a, b in zip(row, row[1:])):
            continue
        sub, foot = rows[n + 1 : n + 3]
        if not (
            len(sub) == 1
            and sub[0].token in {"LEVEL", "LEVELS"}
            and reliable(sub[0], 87)
            and 0.9 * h < sub[0].cy - mark.cy < 2.3 * h
            and abs(sub[0].cx - join(row).cx) < h
            and foot[0].token == "DRAWN"
            and 1.2 * h < foot[0].cy - sub[0].cy < 5 * h
        ):
            continue
        headings = [
            i
            for i in range(max(0, n - 5), n)
            if [v.token for v in rows[i]] == ["DRAWING", "TITLE"]
            and abs(rows[i][0].left - foot[0].left) < h
            and all(reliable(v, 75) for v in rows[i])
        ]
        if len(headings) != 1:
            continue
        text = join([v for line in rows[headings[0] + 1 : n + 1] for v in line])
        if re.search(
            r"\b(?:NOT|NO|EXCEPT|SUPERSEDED|CANCELLED|DRAFT|WITHDRAWN|FOR|VOID|PRELIMINARY|"
            r"REQUIRED|PROPOSED|INDICATIVE|EXAMPLE|CHECK|SUBMIT|BASED|VERIFY|REQUEST|NON|TO|OR)\b",
            text.text,
            re.I,
        ):
            continue
        return {**_title_mark(mark), "label": "As-built levels in drawing title", "pass": "detail"}


def stacked_title(words):
    """Require an isolated 'Drawing title / As built / Drawing' stack."""
    if len(words) > 100 or status_warnings(words):
        return
    rows = list(lines([w for w in words if w.token]))
    for head, pair, tail in zip(rows, rows[1:], rows[2:]):
        if not (
            [w.token for w in head] == ["DRAWING", "TITLE"]
            and len(pair) == 2
            and _explicit_pair(*pair)
            and [w.token for w in tail] == ["DRAWING"]
            and all(reliable(w, 85) for w in head + tail)
        ):
            continue
        mark = join(pair)
        below = tail[0]
        if (
            head[0].top > 850
            and 5 <= mark.height < 24
            and -6 < mark.left - head[-1].left < 58
            and abs(mark.left - below.left) < 6
            and 0.5 < below.height / mark.height < 1.6
            and 0 < mark.top - head[0].bottom < mark.height * 1.8
            and 0 < below.top - mark.bottom < mark.height * 1.6
            and not any(w.token and below.bottom < w.cy < below.bottom + 20 for w in words)
        ):
            return _title_mark(mark)


def suitability_description(words):
    """An explicit current suitability field. Never infer a record from A6 alone."""
    if not 7 <= len(words) <= 320 or status_warnings(words):
        return
    if any(w.token in {"DRAFT", "PROPOSED", "SUPERSEDED"} for w in words):
        return
    labels = [
        w
        for w in words
        if w.token == "SUITABILITY" and w.left > 760 and w.top > 830 and reliable(w, 82)
    ]
    if len(labels) != 1:
        return
    a = labels[0]
    h = a.height
    if not 2 < h < 9:
        return
    top = sorted(
        (w for w in words if w.left >= a.left - 1 and abs(w.cy - a.cy) < 0.48 * h),
        key=lambda w: w.left,
    )
    if [w.text.upper() for w in top] != ["SUITABILITY", "&", "DESCRIPTION"]:
        return
    row = sorted(
        (w for w in words if w.cx >= a.left - 1.2 * h and 0.58 * h < w.cy - a.cy < 2.3 * h),
        key=lambda w: w.left,
    )
    if [w.text.upper() for w in row] != ["A6", "-", "AS", "BUILT"]:
        return
    if (
        not _explicit_pair(*row[2:])
        or max(w.cy for w in row) - min(w.cy for w in row) > 0.47 * h
        or not all(reliable(w, 70) for w in top + row)
        or not (a.left <= row[0].cx <= a.right and top[2].left <= row[-1].cx <= top[2].right)
        or any(not 0 <= b.left - a.right < 1.5 * h for a, b in zip(row, row[1:]))
    ):
        return
    mark = join(row[2:])
    return {
        **hit("document_type", mark, "Suitability & description", "ocr", value="as-built"),
        "source_text": mark.text,
    }


def classification(words):
    """Read a boxed classification with its paper and revision headings."""
    if len(words) > 180 or status_warnings(words):
        return
    labels = [w for w in words if w.token == "CLASSIFICATION" and w.top > 830 and reliable(w, 83)]
    if len(labels) != 1:
        return
    label = labels[0]
    sides = [
        v
        for v in words
        if v.token == "PAPER"
        and reliable(v, 85)
        and 12 < v.left - label.right < 63
        and abs(v.cy - label.cy) < 3
    ]
    if len(sides) != 1 or not any(
        w.token == "REVISION"
        and reliable(w, 60)
        and w.left > sides[0].left
        and 4 < w.cy - label.cy < 35
        for w in words
    ):
        return
    cell = sorted(
        (
            w
            for w in words
            if label.left - 5 <= w.cx < sides[0].left
            and label.bottom < w.cy < label.bottom + min(15, 5 * label.height)
            and w.token
        ),
        key=lambda w: w.left,
    )
    if len(cell) != 2 or not _explicit_pair(*cell):
        return
    mark = join(cell)
    if (
        mark.left > label.left + 1
        and mark.right < sides[0].left - 2
        and mark.height >= 2.2
        and reliable(mark, 78)
        and not any(
            w.token and label.right < w.cx < sides[0].left and abs(w.cy - label.cy) < label.height
            for w in words
        )
    ):
        item = hit("document_type", mark, "Classification", "ocr", value="as-built")
        return {**item, "source_text": mark.text, "pass": "outline"}


def outlined_title(words):
    """Match explicit as-built wording within a self-contained drawing-title row.

    CAD exports can encode every character as a path. Require the heading,
    a separate drawing-number row and surrounding issue context. A caller
    must also confirm the same words in a second rendering.
    """
    if len(words) > 160 or status_warnings(words):
        return

    def matching(token):
        return [w for w in words if w.token == token and reliable(w, 80)]

    drawings = matching("DRAWING")
    titles = matching("TITLE")
    numbers = matching("NUMBER")
    if not (drawings and titles and numbers):
        return
    for row in lines(words):
        for a, b in zip(row, row[1:]):
            if not _explicit_pair(a, b):
                continue
            mark = join([a, b])
            if not 5 <= mark.height <= 23 or mark.top < 836:
                continue
            label = [
                t
                for t in titles
                if 8 < mark.left - t.left < 110
                and -15 < t.cy - mark.cy < 12
                and any(abs(v.left - t.left) < 4 and 3 < t.cy - v.cy < 19 for v in drawings)
            ]
            if len(label) != 1:
                continue
            title = label[0]
            if not any(
                n.left > title.left + 52
                and 6 < n.cy - mark.cy < 75
                and any(abs(v.cy - n.cy) < 16 and -3 < n.left - v.left < 48 for v in drawings)
                for n in numbers
            ):
                continue
            nearby = [v for v in words if v.left >= title.left - 32 and -28 < v.cy - mark.cy < 32]
            if any(
                v.token
                in {
                    "NOT",
                    "NO",
                    "FOR",
                    "VOID",
                    "CANCELLED",
                    "ISSUED",
                    "DRAFT",
                    "PRELIMINARY",
                    "PROPOSED",
                    "SUBMIT",
                    "REQUESTED",
                    "REQUIRED",
                    "SUPERSEDED",
                    "WITHDRAWN",
                    "FUTURE",
                    "EXAMPLE",
                    "SAMPLE",
                    "OPTION",
                    "OBSOLETE",
                    "REFERENCE",
                    "SURVEY",
                    "UNVERIFIED",
                    "DESIGN",
                    "ONLY",
                    "TO",
                    "BY",
                    "APPROVAL",
                }
                for v in nearby
            ):
                continue
            if any(
                w.token and w.left >= mark.right and abs(w.cy - mark.cy) < 0.75 * mark.height
                for w in nearby
            ):
                continue
            prefix = [
                w
                for w in nearby
                if w.left > title.right
                and w.right <= mark.left
                and abs(w.cy - mark.cy) < 0.75 * mark.height
                and w.token
            ]
            if prefix and (
                len(prefix) > 2
                or any(
                    not re.fullmatch(r"[A-Z0-9]{1,4}", v.text) or not reliable(v, 85)
                    for v in prefix
                )
            ):
                continue
            return _title_mark(mark)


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
        "shape": "oval",
        "bbox": [
            round(left * 1000 / foot.width),
            round(705 + t * 295 / foot.height),
            round(r * 1000 / foot.width),
            round(705 + b * 295 / foot.height),
        ],
        "pass": "stamp",
    }


def lower_arc(image):
    """Show the lower rim of an oval as a strip, for human inspection only.

    Step along normals to the ellipse to preserve the direction of the
    lettering. The resampled strip has no coordinates or status of its own.
    """
    width, height = image.size
    if min(width, height) < 20 or not 1.07 < width / height < 2.3:
        return
    out_w, out_h = 560, 58

    def sample(x, radius):
        angle = (x * 2 / out_w - 1) * 1.40
        sx, cy = math.sin(angle), math.cos(angle)
        nx = sx * height / width
        along = height * (radius - 1) / (2 * math.hypot(nx, cy))
        return (width * (1 + sx) / 2 + along * nx, height * (1 + cy) / 2 + along * cy)

    mesh = []
    for x in range(0, out_w, 5):
        points = (
            sample(x, 0.53),
            sample(x, 0.95),
            sample(x + 5, 0.95),
            sample(x + 5, 0.53),
        )
        mesh.append(((x, 0, x + 5, out_h), tuple(c for point in points for c in point)))
    strip = image.transform(
        (out_w, out_h), Image.Transform.MESH, mesh, Image.Resampling.BICUBIC, fillcolor=255
    )
    return ImageOps.expand(strip, 8, fill=255)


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
