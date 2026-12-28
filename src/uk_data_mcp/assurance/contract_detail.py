"""Inspect legacy contract drawings which have an issue cell beside a slash reference."""

from __future__ import annotations

import re

from PIL import Image, ImageOps

from ..bridge_check import issue_cells as cells
from ..bridge_check import linework as line
from .ruled_scans import bands, profile
from .title_block import Word, hit, join

_REFERENCE = re.compile(r"[A-Z]{1,3}\d{5,8}/\d{1,2}/[A-Z]\d{1,5}/[A-Z]\d{1,3}/\d{2,4}")
_ROW = re.compile(
    r"(?:(Clear Span) )?([1-9]\d{2,4}(?:\.\d{1,3})?|[1-9]\d?[.]\d{1,3})(m)?(?: (Bottom Span|C/WAY|O/A))?",
    re.I,
)


def _repeat(image, rect, api, pattern):
    from .recognition import PAGE, tess_words

    crop = image.crop(rect)
    mask = line.ink(crop)
    bounds = mask.getbbox()
    if not bounds:
        return
    source = crop.crop(bounds)
    seen = list(cells.passes(image, rect, api))
    for ht in (23, 27, 32, 40, 48, 54):
        fitted = source.resize(
            (round(ht * source.width / source.height), ht), Image.Resampling.BICUBIC
        )
        words = tess_words(api, ImageOps.expand(fitted, 12, 255), PAGE, 7)
        if 1 <= len(words) <= 2:
            word = join(words, "")
            seen.append((word.text, word.confidence))
    good = [(v, q) for v, q in seen if pattern.fullmatch(v) and q >= 50]
    if (
        len(good) < 3
        or len({v for v, q in good}) != 1
        or max(q for v, q in good) < 75
        or sum(q >= 52 for v, q in good) < 2
    ):
        return
    value = good[0][0]
    # High-confidence alternatives are vetoes. A repeated narrow C may
    # be returned as two glyphs. Never collapse CC into an issue.
    if any(v != value and q >= 70 for v, q in seen):
        return
    return Word(value, *line.page_box(image.size, rect), max(q for v, q in good))


def title(image, api):
    headers = list(cells._frames(image))[:4]
    for n, (a, t, b, c, z) in enumerate(headers):
        if n >= 4:
            break
        if not (0.065 < (b - a) / image.width < 0.15 and z - t <= 130 and c - b < 80):
            continue
        # A long code can form a false rule midway through the text.
        # Check the start of the adjacent job row and its shared dividers.
        for lft, y, mid, r, _ in headers:
            if z < y < z + 32 and max(abs(a - lft), abs(b - mid), abs(c - r)) < 3:
                z = y
        number = cells.rows(image, (a + 4, t + 4, b - 4, z - 4))
        issue = cells.rows(image, (b + 4, t + 4, c - 4, z - 4))
        if len(number) != 2 or len(issue) != 2:
            continue
        if not cells.text(image, number[0], api, re.compile("DRAWINGNUMBER"), 80):
            continue
        if not cells.text(image, issue[0], api, re.compile("REV[.]?"), 80):
            continue
        serial = _repeat(image, number[1], api, _REFERENCE)
        if not serial:
            continue
        found = [hit("drawing_id", serial, "Drawing number (ruled contract sheet)", "ocr")]
        rev = _repeat(image, issue[1], api, re.compile("[A-HJ-NP-Z]"))
        if rev:
            found.append(hit("revision", rev, "Revision (ruled contract sheet)", "ocr"))
        return found


def _note(image, api):
    from .recognition import tess_words
    from .title_block import bbox

    region = (852, 92, 996, 218)
    patch = image.crop([round(v * d / 1000) for v, d in zip(region, image.size * 2, strict=True)])
    evidence = []
    for height in (patch.height, round(1.25 * patch.height), round(0.88 * patch.height)):
        values = tess_words(
            api, patch.resize((round(patch.width * height / patch.height), height)), region, 6
        )
        for i in range(len(values) - 3):
            phrase = values[i : i + 4]
            if [w.token for w in phrase] != ["ALL", "DIMENSIONS", "IN", "MM"]:
                continue
            if phrase[-1].text not in {"mm", "[mm]"}:
                continue
            if max(abs(w.cy - phrase[0].cy) for w in phrase) > 2.1 or any(
                w.confidence < 74 for w in phrase
            ):
                continue
            tail = [w.token for w in values[i + 4 : i + 6]]
            if tail[:1] != ["UNO"] and tail != ["UNLESS", "STATED"]:
                continue
            evidence.append(join(phrase))
            break
    if len(evidence) >= 2 and max(v.cy for v in evidence) - min(v.cy for v in evidence) < 1.8:
        source = max(evidence, key=lambda v: v.confidence)
        return {
            "unit": "mm",
            "raw": source.text,
            "bbox": bbox(source),
            "method": "ocr",
            "confidence": source.confidence,
        }


def _wing(values):
    """A filled head grows from the witness and ends abruptly at the shaft."""
    if len(values) < 24:
        return
    # The crop is 19 pixels high. The stroke is one or two pixels.
    body = values[20:24]
    if max(body) > 40 or min(body) < 10 or max(values[1:5]) > 44:
        return
    high = max(values[7:19])
    if not 51 <= high <= 115:
        return
    wide = [j for j, v in enumerate(values[6:20], 6) if v >= max(48, high - 14)]
    if (
        wide[-1] - wide[0] + 1 != len(wide)
        or not 3 <= len(wide) <= 10
        or wide[-1] < 10
        or wide[0] < 6
        or max(values[2 : wide[0]]) > high
        or max(values[wide[-1] + 1 :]) > high - 11
    ):
        return
    if any(values[i] - values[i + 1] > 15 for i in range(4, wide[-1])):
        return
    return wide[-1], high


def _segments(image):
    """Split a long stroke at successive facing heads, including intermediate supports."""
    seen = set()
    for y, x, b in line.strokes(image):
        if b - x < 58 or y < 10 or y + 10 >= image.height:
            continue
        left, right = max(0, x - 26), min(image.width, b + 26)
        values = profile(line.ink(image.crop((left, y - 9, right, y + 10))), True)
        # Allow one broken witness near a narrow gap. It still has to
        # coincide with the tapered arrow on this shaft.
        witnesses = bands(values, 128)
        # A short end tick may extend only a few pixels beyond the
        # shaft. It still needs a full triangular head facing its mate.
        if witnesses and witnesses[-1][1] < b - left - 10:
            end = b - left
            if (
                70 <= values[end - 1] <= 111
                and max(values[end : end + 1], default=255) <= 80
                and max(values[end + 1 : end + 4], default=255) <= 15
            ):
                witnesses.append((end - 1, end))
        if not 2 <= len(witnesses) <= 64:
            continue
        # A short outward head on either end of a long line can sit
        # next to an inward pair for a different chain. Require
        # symmetric ticks at the ends of the continuous stroke.
        if 120 < b - x < 2500 and x > left + 1 and b < right and len(witnesses) >= 5:
            begin, end = x - left, b - left
            if (
                max(values[begin - 2 : begin]) >= 120
                and values[end - 1] >= 120
                and (u := _wing(values[begin : begin + 24]))
                and (v := _wing(values[end - 25 : end - 1][::-1]))
                and abs(u[0] - v[0]) <= 3
                and abs(u[1] - v[1]) <= 16
                and (x, b - 1, y) not in seen
            ):
                # Only the lower, explicitly captioned span is eligible.
                if _row(image, x, b - 1, y, -1) and _row(image, x, b - 1, y, 1):
                    seen.add((x, b - 1, y))
                    yield (x, b - 1, y)
        start = None
        for i, j in witnesses:
            if j - i > 6:
                start = None
                continue
            towards_left = _wing(values[max(0, i - 24) : i][::-1])
            towards_right = _wing(values[j : j + 24])
            if towards_left and start:
                a, old = start
                box = (a + left, i + left, y)
                if (
                    66 <= i - a <= 3300
                    and abs(old[0] - towards_left[0]) <= 3
                    and abs(old[1] - towards_left[1]) <= 16
                    and box not in seen
                ):
                    seen.add(box)
                    yield box
            if towards_left or towards_right:
                start = (j, towards_right) if towards_right else None


def _row(image, a, b, y, side):
    radius = min(148, (b - a) // 2 - 6)
    mid = (a + b) // 2
    if y < 38 or y + 39 >= image.height:
        return
    lower = y - 37 if side < 0 else y + 2
    mask = line.ink(image.crop((mid - radius, lower, mid + radius, lower + 35)))
    rows = bands(profile(mask), max(4, round(255 * 3 / mask.width)), 1)
    rows = [(x, r) for x, r in rows if r - x >= 4]
    if len(rows) != 1:
        return
    t, z = rows[0]
    if not 13 <= z - t <= 26 or not 1 <= (35 - z if side < 0 else t) <= 12:
        return
    columns = bands(profile(mask.crop((0, t, mask.width, z)), True), 17)
    columns = [
        (i, j)
        for i, j in columns
        if not (
            j - i <= 2
            and (i < radius * 0.26 or j > radius * 1.74)
            and min(profile(mask.crop((i, 0, j, mask.height)), True)) >= 230
        )
    ]
    if not columns:
        return
    x, r = columns[0][0], columns[-1][1]
    if x < 2 or r > mask.width - 2 or abs((r + x) / 2 - radius) > 10:
        return
    return (mid - radius + x, lower + t, mid - radius + r, lower + z)


def _separate_rule(image, box):
    """Suppress a thin, lighter centre line only in a local OCR copy.

    Track the same column through the white margins above and below the
    ink. Keep dark lettering. Never fill gaps or synthesise punctuation.
    """
    x, y, b, z = box
    patch = image.crop((x - 2, y - 1, b + 2, z + 1))
    if y < 6 or z + 6 >= image.height or b - x < 16:
        return patch, False
    strip = image.crop((x - 2, y - 6, b + 2, z + 6))
    cross = []
    for start, end in bands(profile(line.ink(strip), True), 173):
        if end - start > 2 or start <= 1 or end >= strip.width - 1:
            continue
        edges = [
            [strip.getpixel((u, v)) for v in range(6)]
            + [strip.getpixel((u, v)) for v in range(strip.height - 6, strip.height)]
            for u in range(start, end)
        ]
        if any(
            sum(65 <= n < 185 for n in col[:6]) >= 3 and sum(65 <= n < 185 for n in col[6:]) >= 3
            for col in edges
        ):
            cross.append((start, end))
    if len(cross) != 1:
        return patch, False
    a, r = cross[0]
    for i in range(a - 1, r + 1):
        for j in range(patch.height):
            if patch.getpixel((i, j)) >= 55:
                patch.putpixel((i, j), 255)
    return patch, True


def _read(image, box, api):
    from .recognition import PAGE, tess_words

    def read(crop, ht):
        part = crop.resize((round(ht * crop.width / crop.height), ht), Image.Resampling.LANCZOS)
        return tess_words(api, ImageOps.expand(part, 10, 255), PAGE, 7)

    x, y, b, z = box
    crop = image.crop((x - 2, y - 1, b + 2, z + 1))
    cleaned = False
    original = []
    reads = []
    for ht in (30, 39, 48):
        words = read(crop, ht)
        if not reads and (
            not 1 <= len(words) <= 4
            or not _ROW.fullmatch(join(words).text)
            or join(words).confidence < 65
        ):
            crop, cleaned = _separate_rule(image, box)
            if cleaned:
                original.extend(words)
                words = read(crop, ht)
        if not 1 <= len(words) <= 4:
            return
        v = join(words)
        if not (_ROW.fullmatch(v.text) or v.text == "BEAM C/C"):
            return
        reads.append(v)
    if (
        len({v.text for v in reads}) != 1
        or min(v.confidence for v in reads) < 65
        or max(v.confidence for v in reads) < 87
    ):
        return
    result = reads[0].text
    if cleaned:
        x, y, b, z = box
        old = read(image.crop((x - 2, y - 1, b + 2, z + 1)), 39)
        for v in [*original, *old]:
            if v.confidence >= 65 and re.search(r"\d", v.text) and v.text not in result.split():
                return
    return result, min(v.confidence for v in reads)


def _beam(image, box, api):
    """One figure centred immediately over the verified beam-spacing caption."""
    x, t, b, _ = box
    if t < 40:
        return
    mid = (x + b) // 2
    strip = line.ink(image.crop((mid - 92, t - 38, mid + 92, t - 1)))
    mark = strip.crop((0, 0, strip.width, strip.height - 3)).getbbox()
    if mark is None:
        return
    lft, top, r, bot = mark
    if not (
        13 <= bot - top <= 26
        and 32 < r - lft <= 92
        and 4 <= 38 - bot < 16
        and abs(lft + r - 184) <= 9
    ):
        return
    fig = (mid - 92 + lft, t - 38 + top, mid - 92 + r, t - 38 + bot)
    value = _read(image, fig, api)
    if value and re.fullmatch(r"[1-9]\d{2,4}", value[0]):
        return fig, value


def inspect(image, api, hits, figures, warnings):
    from .dimensions import MAX_PER_PAGE, _candidate

    if not 5800 <= image.width <= 6001 or not 1.3 < image.width / image.height < 1.55:
        return
    found = title(image, api)
    if not found:
        return
    hits.extend(found)
    warnings.append("check_frame_ocr")
    note = _note(image, api)
    if not note:
        return
    for a, b, y in sorted(_segments(image), key=lambda q: q[0] - q[1])[:75]:
        boxes = [v for side in (-1, 1) if (v := _row(image, a, b, y, side))]
        if not boxes:
            continue
        box = boxes[-1]
        result = _read(image, box, api)
        if not result:
            continue
        value, score = result
        if len(boxes) == 2:
            # Two close chains can share the scan window. Use only an
            # explicit caption adjacent to the lower shaft.
            if not value.endswith(" Bottom Span") or box[1] - y > 11:
                continue
        beam = None
        if value == "BEAM C/C":
            beam = _beam(image, box, api)
            if not beam:
                continue
            box, (value, other) = beam
            score = min(score, other)
        match = _ROW.fullmatch(value)
        if not match:
            continue
        label, num, unit, end = match.groups()
        if (
            unit
            and (label or end not in (None, "Bottom Span") or "." not in num)
            or not unit
            and ("." in num or end == "Bottom Span")
            or label
            and end
        ):
            continue
        crop, _ = _separate_rule(image, box)
        ink_box = (2, 1, crop.width - 2, crop.height - 1)
        if end and unit:
            # Locate the gap between the metre value and the text.
            groups = bands(profile(line.ink(crop), True), 5)
            if len(groups) <= len(num) + 1:
                continue
            right = groups[len(num)][1]
            if groups[len(num) + 1][0] - right < 6:
                continue
            ink_box = (2, 1, right, crop.height - 1)
        if not line.punctuation(crop, ink_box, num + (unit or "")):
            continue
        if len(figures) >= MAX_PER_PAGE:
            warnings.append("check_dimension_limit")
            return
        kind = (
            "span" if label or end == "Bottom Span" else "width" if end == "C/WAY" else "unassigned"
        )
        fig = Word(value, *line.page_box(image.size, box), score)
        item = _candidate(
            kind,
            "Beam centres" if beam else label or end or "Dimension between arrows",
            fig,
            num,
            "m" if unit else "mm",
            "value" if unit else "sheet_note",
            "ocr",
            ref=Word("BEAM C/C", *line.page_box(image.size, boxes[0]), score)
            if beam
            else fig
            if kind != "unassigned"
            else None,
            note=None if unit else note,
        )
        if item:
            item.update(
                line_bbox=line.page_box(image.size, (a, y - 3, b, y + 4)),
                line_type="opposing_arrows",
                context="Check the issue, dimension line and units on the contract drawing.",
            )
            figures.append(item)
