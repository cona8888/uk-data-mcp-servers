"""Read arrowed dimensions in scan pixels. Positions never establish a measurement."""

from __future__ import annotations

import re
from decimal import Decimal

from PIL import Image, ImageFilter, ImageOps

from ..assurance.dimensions import MAX_PER_PAGE, unit_notes
from ..assurance.recognition import PAGE, _turned_box, tess_words
from ..assurance.ruled_scans import bands, profile
from . import notes

# Limit both CPU spent locating candidate figures and the number of OCR tiles.
# Only exact readings repeated on independent image treatments are returned.
MAX_STRIPS = 4000
MAX_CROPS = 42
_STROKE = re.compile(rb"\xff{60,}")
_VALUE = re.compile(
    r"(?:[1-9][0-9]{2,5}(?:mm)?|(?:[1-9][0-9]{0,2}(?:\.[0-9]{1,3})?|0\.[0-9]{1,3})m)"
)


def page_box(size, box, turn=0):
    x, y, r, b = box
    w, h = size
    result = [1000 * x // w, 1000 * y // h, -(-1000 * r // w), -(-1000 * b // h)]
    if turn == 180:
        a, t, z, e = result
        return [1000 - z, 1000 - e, 1000 - a, 1000 - t]
    return _turned_box(result, turn) if turn else result


def ink(image):
    return image.point(lambda n: 255 if n < 156 else 0)


def strokes(image):
    """Long horizontal runs with a clear upper boundary, indexed by scan line."""
    w, h = image.size
    data = ink(image).tobytes()
    inspected = 0
    for index, match in enumerate(_STROKE.finditer(data)):
        if index >= 120_000:
            raise ValueError("Linework limit")
        y, a = divmod(match.start(), w)
        b = a + match.end() - match.start()
        if b > w or not 36 < y < h - 8:
            continue
        if data[match.start() - w : match.end() - w].count(255) < 0.90 * (b - a):
            inspected += 1
            if inspected > MAX_STRIPS:
                raise ValueError("Linework limit")
            yield y, a, b


def arrows(image, y, a, b):
    """Witness lines alone are insufficient. Check opposing arrowheads as well."""
    patch = image.crop((a, y - 6, b, y + 8)).point(lambda v: 255 if v < 162 else 0)
    values = profile(patch, True)
    crosses = bands(values, 193)
    if not 2 <= len(crosses) <= 80:
        return
    # Exclude the witness from the width of a touching arrowhead.
    broad = bands(bytes(0 if n >= 193 else n for n in values), 73)
    if len(broad) > 120:
        return
    wings = [(x, t) for x, t in broad if 4 <= t - x <= 32]
    left = None
    for x, t in crosses:
        if t - x > 9:
            left = None
            continue
        end = next(((j, k) for j, k in reversed(wings) if x - 16 <= k <= x), None)
        start = next(((j, k) for j, k in wings if t <= j <= t + 16), None)
        if end and left:
            left_edge, s, e = left
            j, k = end
            if (
                51 <= x - left_edge <= 0.82 * image.width
                and j > e
                and abs((e - s) - (k - j)) <= 5
                and abs((e - left_edge) - (x - j)) <= 5
            ):
                yield y, a + left_edge, a + x
        # An incidental intersection (e.g. a leader) cannot end or start a span.
        if start or end:
            left = (t, *start) if start else None


def caption(image, y, left_edge, r):
    """Isolate the entire centred token above this arrow pair, including decimal points."""
    centre = (left_edge + r) // 2
    half = min(118, (r - left_edge) // 2 - 2)
    up = min(y, 69)
    strip = ink(image.crop((centre - half, y - up, centre + half, y - 1)))
    # A leader can stop immediately above a digit. Thin strokes alone
    # should not merge a centred number with the line of text above.
    values = profile(strip)
    for threshold, gap in ((3, 1), (4, 0)):
        rows = bands(values, threshold, gap)
        while rows and rows[-1][0] >= strip.height - 4:
            rows.pop()
        if rows and rows[-1][1] - rows[-1][0] <= 41:
            break
    else:
        return
    a, b = rows[-1]
    h = b - a
    gap = strip.height - b
    if not 10 <= h <= 41 or not 0.08 * h < gap < h * 0.99:
        return
    columns = bands(profile(strip.crop((0, a, 2 * half, b)), True), 12, int(h * 0.56))
    best = [
        (s, t) for s, t in columns if abs((s + t) / 2 - half) < h * 0.45 and h < t - s < 6.4 * h
    ]
    if len(best) != 1:
        return
    s, t = best[0]
    if s < 3 or t > 2 * half - 3:
        return
    # A leading digit, sign or qualifier cannot be safely discarded.
    if any(
        right <= s and s - right < 1.1 * h or left >= t and left - t < 1.1 * h
        for left, right in columns
    ):
        return
    return centre - half + s, y - up + a, centre - half + t, y - up + b


def votes(image, box, engine):
    x, t, r, b = box
    source = image.crop((x - 2, t - 1, r + 2, b + 1))
    for height, factor, treatment in (
        (36, 1, None),
        (44, 1.13, ImageFilter.UnsharpMask(1.8, 150, 3)),
        (54, 0.94, ImageFilter.GaussianBlur(1.26)),
    ):
        width = round(height * factor * source.width / source.height)
        part = source.resize((width, height), Image.Resampling.LANCZOS)
        if treatment:
            part = part.filter(treatment)
        ws = tess_words(engine, ImageOps.expand(part, 12, 255), PAGE, 7)
        if len(ws) == 1 or (len(ws) == 2 and ws[1].text in {"m", "mm"}):
            yield "".join(w.text for w in ws), min(w.confidence for w in ws)
        else:
            yield "", 0


def agreed(reads):
    words = list(reads)
    if len(words) < 3 or len({v for v, _ in words}) != 1:
        return
    token = words[0][0]
    if (
        _VALUE.fullmatch(token)
        and min(v for _, v in words) >= 65
        and max(v for _, v in words) >= 89
    ):
        return token


def punctuation(image, box, token):
    """A dot disappearing from all three reads can multiply a value by ten."""
    mask = ink(image.crop(box))
    pieces = bands(profile(mask, True), 5)
    stops = []
    for index, (x, r) in enumerate(pieces):
        if not 0 < index < len(pieces) - 1:
            continue
        mark = mask.crop((x, 0, r, mask.height)).getbbox()
        if mark and mark[1] >= 0.6 * mask.height and r - x < 0.4 * mask.height:
            stops.append(index)
    if "." in token:
        return len(pieces) == len(token) and stops == [token.index(".")]
    return not stops


def _leaders(view, y, a, b):
    """A short outside leader crosses two closely spaced witnesses at one end."""
    if not 80 <= b - a <= 225 or y + 45 >= view.height:
        return
    values = profile(ink(view.crop((a, y - 6, b, y + 8))), True)
    posts = bands(values, 193)
    if len(posts) != 2:
        return
    (start, s), (u, v) = posts
    if start > 6 or not 3 <= u - s <= 30 or v > 0.35 * (b - a):
        return
    if max(values[v : v + 15], default=0) < 112 or max(values[v + 20 :], default=0) > 100:
        return
    last = b - 1
    first = a + v + max(8, (b - a - v) // 4)
    box = caption(view, y, first, last)
    if box:
        yield y, first, last


def _caption_word(view, y, box, engine):
    """Keep only complete supplied component names, never infer the measured property."""
    x, t, r, b = box
    h = b - t
    cx = (x + r) // 2
    patch = view.crop((cx - 2 * h, y + 4, cx + 2 * h, y + round(h * 1.85)))
    words = tess_words(engine, patch, (0, 0, *patch.size), 7)
    return (
        len(words) == 1
        and words[0].token in {"SLAB", "DECK", "WALL", "SURFACING"}
        and words[0].confidence >= 86
        and abs(words[0].cx - 2 * h) < 0.35 * h
    )


def mm(token, note):
    """An explicit suffix applies to this figure alone. Never borrow from nearby text."""
    if not _VALUE.fullmatch(token):
        return
    if token.endswith("mm"):
        value = int(token[:-2])
    elif token.endswith("m"):
        value = int(Decimal(token[:-1]) * 1000)
    elif note and note["unit"] == "mm":
        value = int(token)
    else:
        return
    if 0 < value < 1_000_000:
        return str(value)


def _read_notes(image, engine, rect, factor):
    box = tuple(round(v * d / 1000) for v, d in zip(rect, image.size * 2, strict=True))
    part = image.crop(box)
    if factor != 1:
        part = part.resize(tuple(round(d * factor) for d in part.size), Image.Resampling.LANCZOS)
    words = tess_words(engine, part, rect, 6)
    return unit_notes(words, "ocr")


def note_for_page(image, engine, turn, evidence=False):
    """Read the upper column and the foot separately. Withhold if the units conflict."""
    above = notes.upper(image, engine)
    if above and above["unit"] != "mm":
        return
    found = []
    for rect in ((480, 796, 996, 950), (4, 796, 510, 950)):
        for factor in (1, 1.18):
            found.extend((factor, n) for n in _read_notes(image, engine, rect, factor))
    if found and {n["unit"] for _, n in found} != {"mm"}:
        return
    if above:
        note = {"unit": "mm", "bbox": page_box(image.size, above["box"], turn)}
        if evidence:
            note.update(raw=above["raw"], confidence=above["confidence"], method="ocr")
        return note
    for factor, n in found:
        if not re.fullmatch(
            r"ALL DIMENSIONS (?:ARE )?IN (?:MILLIMETRES|MILLIMETERS|MM)[.,]?", n["raw"], re.I
        ):
            continue
        if any(
            factor != scale
            and m["raw"].upper() == n["raw"].upper()
            and all(abs(x - y) <= 3 for x, y in zip(m["bbox"], n["bbox"], strict=True))
            for scale, m in found
        ):
            note = {"unit": "mm", "bbox": page_box((1000, 1000), n["bbox"], turn)}
            if evidence:
                note.update(raw=n["raw"], confidence=n["confidence"], method="ocr")
            return note


def callouts(image, engine, turn, issues, *, evidence=False):
    """Yield only unassigned review leads. Do not infer a width, span, level or condition."""
    count = found = 0
    note = None
    checked_units = False
    seen = []
    for vertical in (False, True):
        view = image.transpose(Image.Transpose.ROTATE_270) if vertical else image
        angle = (turn + 270) % 360 if vertical else turn
        for y, a, b in strokes(view):
            candidates = [(left_edge, r, False) for _, left_edge, r in arrows(view, y, a, b)]
            if not candidates:
                candidates = [(left_edge, r, True) for _, left_edge, r in _leaders(view, y, a, b)]
            for left_edge, r, leader in candidates:
                box = caption(view, y, left_edge, r)
                if not box:
                    continue
                if any(
                    angle == old_angle
                    and all(abs(x - y) <= 2 for x, y in zip(box, old, strict=True))
                    for old_angle, old in seen
                ):
                    continue
                count += 1
                if count > MAX_CROPS or found >= MAX_PER_PAGE:
                    issues.append("check_dimension_limit")
                    return
                reads = list(votes(view, box, engine))
                token = agreed(reads)
                if not token or not punctuation(view, box, token):
                    continue
                if leader and not _caption_word(view, y, box, engine):
                    continue
                inline = token.endswith("m")
                if not inline and not checked_units:
                    note = note_for_page(image, engine, turn, evidence)
                    checked_units = True
                value = mm(token, note)
                if value is None:
                    if "check_dimension_unit" not in issues:
                        issues.append("check_dimension_unit")
                    continue
                found += 1
                seen.append((angle, box))
                details = {}
                if evidence:
                    details["confidence"] = min(q for _, q in reads)
                    if not inline:
                        details["unit_note"] = note
                        details["confidence"] = min(details["confidence"], note["confidence"])
                yield {
                    **details,
                    "kind": "unassigned",
                    "method": "ocr",
                    "printed": token,
                    "value_mm": value,
                    "bbox": page_box(view.size, box, angle),
                    "line_bbox": page_box(
                        view.size, (a if leader else left_edge, y - 3, r, y + 4), angle
                    ),
                    "line_type": "leader" if leader else "opposing_arrows",
                    "unit_bbox": page_box(view.size, box, angle) if inline else note["bbox"],
                    **({"unit_rotate_ccw": turn} if turn and not inline else {}),
                    "unit_basis": "printed_suffix" if inline else "general_note",
                    "rotate_ccw": angle,
                }
