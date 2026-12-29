"""Explicit millimetre suffixes in microfilmed notes. No units inferred."""

from __future__ import annotations

import re
from collections import defaultdict

from PIL import Image, ImageOps

from .title_block import Word, join


def pairs(glyphs):
    # Two similarly sized lower-case m letters, following taller digits.
    buckets = defaultdict(list)
    for x, t, r, b in glyphs:
        if 3 <= r - x <= 43 and 9 <= b - t <= 39:
            buckets[x // 40, b // 12].append((x, t, r, b))

    def near(x, b):
        for i in range(x // 40 - 1, x // 40 + 2):
            for j in range(b // 12 - 1, b // 12 + 2):
                yield from buckets.get((i, j), ())[:60]

    for x, t, r, b in glyphs:
        h, w = b - t, r - x
        if not (10 <= h <= 28 and 0.46 * h <= w <= 1.92 * h):
            continue
        matches = [
            (q, u, v, z)
            for q, u, v, z in near(r, b)
            if q > x
            and -0.28 * h <= q - r <= 0.43 * h
            and abs(t - u) <= 0.29 * h
            and abs(z - b) <= 0.225 * h
            and 0.72 * w <= v - q <= 1.39 * w
            and 0.7 * h <= z - u <= 1.42 * h
        ]
        if len(matches) != 1:
            continue
        q, u, v, z = matches[0]
        digits = []
        start = x
        for _ in range(5):
            left = [
                (a, c, e, f)
                for a, c, e, f in near(start, b)
                if a < start
                and -0.30 * h <= start - e <= 0.60 * h
                and 1.03 * h <= f - c <= 2.26 * h
                and c <= t + 1
                and abs(f - b) < 0.46 * h
                and e - a <= 2.75 * h
            ]
            if not left:
                break
            p = min(left, key=lambda m: (abs(start - m[2]), abs(b - m[3])))
            digits.append(p)
            start = p[0]
        if not 1 <= len(digits) <= 4 or x - start < 0.84 * w:
            continue
        if any(abs(a[1] - digits[0][1]) > 0.39 * h for a in digits):
            continue
        yield (
            (start, min(a[1] for a in digits), v, max(z, b, max(a[3] for a in digits))),
            (x, t, r, b),
            (q, u, v, z),
            digits[::-1],
        )


def score(entry):
    """Prioritise even suffixes with aligned, taller, narrower numerals."""
    (a, t, u, b), m1, m2, digits = entry
    dx, mt, md, mb = m1
    w = md - dx
    kh = mb - mt
    tops = sum(y for x, y, r, z in digits) / len(digits)
    d = sum(z - y for x, y, r, z in digits) / len(digits)
    if (
        len(digits) == 1
        and dx - a < 0.92 * w
        or (mt - tops) / d < 0.095
        or d < 15
        or kh < 0.49 * d
        or min(md - dx, m2[2] - m2[0]) < min(r - x for x, y, r, z in digits) * 0.95
        and len(digits) > 1
    ):
        return -1
    base = (
        2 * (len(digits) >= 2 or 1.18 * d <= dx - a <= 1.60 * d)
        + int(0.49 < kh / w < 1)
        + int(
            all((r - x) <= w * 0.92 for x, y, r, z in digits)
            or (len(digits) == 1 and dx - a >= 1.18 * d)
        )
    )
    return (
        base
        + 2 * min(1, w / kh)
        + min(1, d / 25)
        - 0.8 * abs(m2[2] - m2[0] - w) / w
        - 0.6 * abs(m2[3] - mb) / kh
        - 3 * abs(0.72 - kh / d)
    )


def _prefix(image, box):
    """Keep a slim leading digit. Reject cropped strokes and decimal points."""
    a, t, u, b = box
    h = b - t
    start = a - round(h * 0.55)
    if start < 0 or b + 4 >= image.height or u + 8 >= image.width or t < 4:
        return
    ink = image.crop((start, t, a, b)).point(lambda v: 255 if v < 160 else 0)
    # Retain a detached upright stroke next to the candidate. A tiny
    # speck across a blank column may belong to the preceding word.
    cols = ink.getprojection()[0]
    gap = next((i + 1 for i in range(len(cols) - 4, 0, -1) if not cols[i] and not cols[i - 1]), 0)
    if gap and sum(cols[gap:]) >= 0.14 * h:
        ink = ink.crop((gap - 1, 0, ink.width, h))
        start += gap - 1
    edge = ink.getbbox()
    if edge:
        x, y, r, z = edge
        if z - y >= 0.60 * h:
            if x == 0 or r - x > 0.45 * h:
                return
            if y == 0 and z == h and r - x <= 0.15 * h:
                # A line extending outside both edges of the note.
                strip = image.crop((start + x, t - 4, start + r, b + 4)).point(
                    lambda v: 255 if v < 160 else 0
                )
                if not all(strip.crop((0, i, strip.width, i + 1)).getbbox() for i in (0, h + 7)):
                    return
            elif r - x >= 0.1 * h:
                a = start + x
            elif y >= 2 or z < h - 1:
                return
        elif z >= 0.80 * h and x > 1 or (y > 0.24 * h and z < 0.69 * h and x > 0):
            return
    return a, t, u, b


def _read(api, image, rect, stretch, slant, mode=7):
    from .recognition import PAGE, tess_words

    patch = image.crop(rect)
    patch = patch.transform(
        (patch.width + round(patch.height * slant), patch.height),
        Image.Transform.AFFINE,
        (1, -slant, 0, 0, 1, 0),
        Image.Resampling.BICUBIC,
        fillcolor=255,
    )
    patch = patch.resize(
        (round(patch.width * stretch * 2), patch.height * 2), Image.Resampling.LANCZOS
    )
    return tess_words(api, ImageOps.expand(patch, 15, fill=255), PAGE, mode)


def _agreed(attempts):
    readings = defaultdict(list)
    for words in attempts:
        if not words:
            continue
        token = join(words, "")
        match = re.fullmatch(r"([1-9][0-9]{1,3})mm\.?", token.text, re.I)
        if match:
            readings[match[1]].append(token.confidence)
    if len(readings) != 1:
        return
    n, votes = next(iter(readings.items()))
    strong = sorted((v for v in votes if v >= 61), reverse=True)
    if len(strong) >= 2 and strong[0] >= 74:
        return n, strong[1]


def _word(value, image, rect, confidence):
    a, t, u, b = rect
    return Word(
        value,
        a * 1000 / image.width,
        t * 1000 / image.height,
        u * 1000 / image.width,
        b * 1000 / image.height,
        confidence,
    )


def _caption(api, image, box, n, scales, *, narrow=False):
    """False rejects the figure. None leaves it unassigned for manual review."""
    a, t, u, b = box
    after = (a - 3, t - 2, min(u + 230, image.width), b + 3)
    prefix = n + "MM"
    titles = []
    for scale in scales[:3]:
        words = _read(api, image, after, *scale)
        raw = "".join(w.text.upper() for w in words)
        # In condensed upright text a 3 or 5 may look like a 7. Require
        # agreement between the full note and isolated number reads.
        if narrow and re.match("[0-9]+MM", raw) and not raw.startswith(prefix):
            return False
        text = raw.replace(".", "")
        if not text.startswith(prefix):
            continue
        suffix = text[len(prefix) :]
        if re.match(r"[-–—~±×X][0-9]", suffix):
            return False
        if suffix.startswith("DIA"):
            titles.append(("diameter", "Dia.", after))
        elif suffix.startswith("PAVINGSLAB"):
            titles.append(("thickness", "Paving slab", after))
        elif suffix.startswith("WEARINGCOURSE"):
            titles.append(("thickness", "Wearing course", after))
        elif re.match("RE[GQ]ULATINGCOURSE", suffix):
            titles.append(("thickness", "Regulating course", after))
        elif suffix.startswith("CLASS"):
            lower = (*after[:3], min(b + 29, image.height))
            two = _read(api, image, lower, *scale, 6)
            block = "".join(w.token for w in two)
            if block.startswith(prefix) and "CONCRETESURROUND" in block:
                titles.append(("thickness", "Concrete surround", lower))
    if len(titles) >= 2 and len(set(titles)) == 1:
        return titles[0]
    if titles or narrow:
        return
    before = (max(0, a - 162), t - 2, a - 3, b + 2)
    prev = [_read(api, image, before, *scale) for scale in scales[:3]]
    if sum(bool(re.search("HEIGHT=$", "".join(w.text.upper() for w in seq))) for seq in prev) >= 2:
        return "height", "Height", before


def _bounded_rule(image, box, *, compact=False):
    """Return the ink between two extension lines, without assigning a feature.

    A label can be off centre on a narrow detail. Require a thin connected
    stroke below the entire annotation, arrow strokes near both ends and a
    transverse rule through each end. No distances are derived from the ink.
    """
    from .ruled_scans import bands, profile
    from .scan_callouts import _rule

    a, t, b, z = box
    h = z - t
    if a < 2 * h or b + 2 * h > image.width or z + 2 * h > image.height:
        return
    rule = _rule(image, box)
    if not rule or rule[1] < (175 if compact else 184):
        return
    y, _ = rule
    left = max(0, a - 24 * h)
    strip = image.crop((left, y - 3, min(image.width, b + 24 * h), y + 4))
    ink = strip.point(lambda v: 255 if v < 150 else 0)
    trace = profile(ink, True)
    for lo, hi in bands(trace, 25, 4):
        if lo < 10 or hi > strip.width - 10 or hi - lo < (4 if compact else 6) * h:
            continue
        x, r = lo + left, hi + left
        if not x + 0.40 * h <= a < b <= r - 0.40 * h:
            continue
        if sum(v >= 25 for v in trace[lo:hi]) < 0.95 * (hi - lo):
            continue
        arrows = [
            (u, v)
            for u, v in bands(trace[lo:hi], 120, 4 if compact else 1)
            if 0.38 * h <= v - u < 2.9 * h
        ]
        if len(arrows) != 2 or arrows[0][0] > 0.65 * h or hi - lo - arrows[1][1] > 0.65 * h:
            continue
        for end in (x, r):
            bar = image.crop((end - 9, y - h, end + 9, y + h + 1)).point(
                lambda v: 255 if v < 150 else 0
            )
            if max(profile(bar, True)) < 158:
                break
        else:
            return (x, y - 2, r, y + 2)


def _extract(image, api, entry):
    from .dimensions import _candidate

    box, (x, t, r, b), _, digits = entry
    rect = _prefix(image, box)
    if not rect:
        return
    a, y, u, z = rect
    italic = (r - x) > 0.79 * (z - y)
    # De-slant italic notes. Preserve upright narrow stencils.
    scales = (
        ((1.3, 0.18), (1, 0.32), (1.15, 0.43), (0.9, 0.29), (1.4, 0.4))
        if italic
        else ((1.2, 0), (1.5, 0), (1.75, 0), (2, 0), (1, 0))
    )
    crop = (a - 1, y, u + 3, z + 2)
    reads = []
    for scale in scales:
        words = _read(api, image, crop, *scale)
        reads.append(words)
        if len(reads) == 2 and not any(
            re.search(r"[0-9]mm", "".join(w.text for w in attempt), re.I) for attempt in reads
        ):
            return
    # Vary the vertical margin as well as the stroke slant. Nearby
    # lettering can cross the nominal cap height on a hand-drawn note.
    for scale in scales[:3]:
        reads.append(_read(api, image, (a - 3, y - 3, u + 3, z + 2), *scale))
    value = _agreed(reads)
    if not value:
        return
    n, conf = value
    if conf < 76 and not italic:
        return
    aspect = (x - a) / (len(n) * (z - y))
    narrow = not italic and aspect < 0.44
    if len(n) < len(digits) + (a < box[0]) or not 0.29 < aspect < 0.92:
        return
    desc = _caption(api, image, rect, n, scales, narrow=narrow)
    if desc is False:
        return
    if narrow and not desc:
        return
    rule = None if desc else _bounded_rule(image, rect)
    if not (desc or rule):
        return
    kind, label, ref = desc or ("unassigned", "Dimension between arrows", None)
    figure = _word(n + "mm", image, rect, conf)
    result = _candidate(
        kind,
        label,
        figure,
        n,
        "mm",
        "value",
        "ocr",
        ref=_word(label, image, ref, conf) if ref else None,
    )
    if result:
        if rule:
            from .title_block import bbox

            result["line_bbox"] = bbox(_word("", image, rule, conf))
        result["context"] = (
            "Microfilm note. Verify the entire leader, qualifiers and feature on the original."
        )
        return result


def _glyphs(image):
    from .scan_callouts import _fragments

    x, y = int(image.width * 0.11), int(image.height * 0.103)
    rect = (x, y, int(image.width * 0.88), int(image.height * 0.82))
    with image.crop(rect) as sub:
        return [(x + left, y + t, x + r, y + z) for left, t, r, z in _fragments(sub)]


def read(image, api):
    """Read selected notes on an already checked, bounded greyscale sheet."""
    from . import film_decimals, film_details
    from .recognition import _time_left, _TimeLimit, _turned_box

    if _time_left(api.started) < 4.5:
        raise _TimeLimit("Microfilm detail deferred")
    glyphs = _glyphs(image)
    if len(glyphs) > 14000:
        raise ValueError("Too many microfilm components")
    yield from film_decimals.read(image, api, glyphs)
    horizontal = []
    readings = []
    for vertical, limit in ((False, 17), (True, 3)):
        if vertical:
            glyphs = [(image.height - b, x, image.height - t, r) for x, t, r, b in glyphs]
        options = sorted((score(p), p) for p in pairs(glyphs))
        candidates = [p for quality, p in reversed(options[-limit:]) if quality >= 4.4]
        if not vertical:
            horizontal = candidates
        if not candidates:
            continue
        rotated = image.transpose(Image.Transpose.ROTATE_270) if vertical else None
        try:
            if vertical and _time_left(api.started) > 2.5:
                checked = list(film_details.paired(api, image, rotated, horizontal, candidates))
                if checked:
                    same = [item for item in readings if item["bbox"] == checked[0]["bbox"]]
                    if not same or all(
                        item["kind"] == "unassigned" and item["value_mm"] == checked[0]["value_mm"]
                        for item in same
                    ):
                        readings = [item for item in readings if item not in same]
                        readings.extend(checked)
            for entry in candidates:
                if _time_left(api.started) < 1:
                    raise _TimeLimit("Microfilm detail deferred")
                reading = _extract(rotated or image, api, entry)
                if not reading:
                    continue
                if vertical:
                    for key in ("bbox", "label_bbox", "line_bbox"):
                        if key in reading:
                            reading[key] = _turned_box(reading[key], 270)
                    reading["rotate_ccw"] = 270
                if not any(item["bbox"] == reading["bbox"] for item in readings):
                    readings.append(reading)
        finally:
            if rotated:
                rotated.close()
    yield from readings
