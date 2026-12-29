"""Read reductions with a microfilm scale above the original sheet.

Keep the strip's inches, centimetres and reduction ratio out of the unit
notes. Read the number in its own cell. Never derive an issue from a suffix.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict

from PIL import Image, ImageFilter, ImageOps

from . import ruled_scans as rules
from .title_block import Word, hit, join


def frames(image):
    """Propose baselines of heavy strokes in the lower part of the frame."""
    x0, top = int(image.width * 0.21), int(image.height * 0.29)
    x1, end = int(image.width * 0.94), int(image.height * 0.94)
    part = image.crop((x0, top, x1, end))
    w = 1620
    h = round(part.height * w / part.width)
    mini = part.resize((w, h), Image.Resampling.BOX)
    scale = w / part.width
    core = mini.point(lambda v: 255 if v < 151 else 0).filter(ImageFilter.MinFilter(3))
    # Exclude solid areas from the angle search.
    points = []
    for m in re.finditer(rb"\xff+", core.tobytes()):
        if m.end() - m.start() < 7:
            points.append((m.start() % w, m.start() // w))
            if len(points) > 2800:
                return
    if not 25 <= len(points) <= 2800:
        return
    for angle, x, y, dist in baselines(points):
        yield angle, x0 + x / scale, top + y / scale, dist / scale


def baselines(points):
    """Rank local projections, then suppress near-duplicates before OCR."""
    bins = defaultdict(list)
    for x, y in points:
        bins[x // 34, y // 34].append((x, y))
    options = []
    for col, row in bins:
        if len(bins[col, row]) < 2:
            continue
        block = [
            p
            for i in range(col - 3, col + 4)
            for j in range(row - 3, row + 4)
            for p in bins.get((i, j), ())
        ]
        if not 29 <= len(block) <= 420:
            continue
        cx, cy = (col + 0.5) * 34, (row + 0.5) * 34
        for degrees in range(-45, 46, 3):
            rad = math.radians(degrees)
            c, s = math.cos(rad), math.sin(rad)
            mid = cx * s - cy * c
            bands = [[] for j in range(7)]
            for x, y in block:
                j = round((x * s - y * c - mid) / 8)
                if abs(j) <= 3:
                    bands[j + 3].append(x * c + y * s)
            for j in (1, 2, 3, 4, 5):
                q = bands[j - 1] + bands[j] + bands[j + 1]
                if len(q) < 23:
                    continue
                occupied = {int(px / 12) for px in q}
                if not 10 <= len(occupied) <= 21:
                    continue
                a, b = min(q), max(q)
                if b - a < 116:
                    continue
                d = (a + b) / 2
                e = mid + 8 * (j - 3)
                options.append(
                    (
                        (
                            len(occupied)
                            + min(16, len(q) / 7)
                            + (2 if abs(degrees) >= 6 else 0)
                            + min(3, len(bands[j]) / 9)
                        ),
                        degrees,
                        c * d + s * e,
                        s * d - c * e,
                        b - a,
                    )
                )
    chosen = []
    for score, angle, x, y, size in sorted(options, reverse=True):
        if any(abs(x - a) < 82 and abs(y - b) < 60 for a, b in chosen):
            continue
        chosen.append((x, y))
        yield angle, x, y, size
        if len(chosen) == 13:
            break


def _rect(image):
    # Long rules need paired, similarly positioned closing sides outside the lettering.
    w, h = image.size
    ink = image.point(lambda n: 255 if n < 180 else 0)
    body = ink.crop((int(0.22 * w), 0, int(0.78 * w), h))
    rows = rules.bands(rules.profile(body), 52, 3)
    if len(rows) > 16:
        return
    for (a0, a1), (b0, b1) in (
        (q, s) for q in rows if q[1] - q[0] < 11 for s in rows if s[1] - s[0] < 18
    ):
        t = (a0 + a1) // 2
        b = (b0 + b1) // 2 if b1 - b0 < 11 else b0 + 1
        if not 35 <= b - t <= 79 or abs(t + b - h) > 84:
            continue
        vert = ink.crop((0, t + 3, w, b - 3))
        bars = rules.bands(rules.profile(vert, True), 26, 2)
        if len(bars) > 28:
            continue
        for p, z in bars:
            if p < 3 or z > 0.30 * w or z - p > 16:
                continue
            for q, v in bars:
                if q < 0.70 * w or v > w - 2 or v - q > 18:
                    continue
                x = (p + z) // 2
                r = (q + v) // 2
                if not 4.2 * (b - t) < r - x < 6.4 * (b - t):
                    continue
                spans = []
                for a in (t, b):
                    band = ink.crop((x, a - 4, r, a + 5))
                    spans.append(sum(1 for n in rules.profile(band, True) if n > 4) / band.width)
                if min(spans) < 0.48:
                    continue
                density = tuple(
                    sum(1 for n in rules.profile(ink.crop((u - 3, t + 4, u + 4, b - 4))) if n > 4)
                    / (b - t - 8)
                    for u in (x, r)
                )
                if min(density) < 0.28 or max(density) < 0.6:
                    continue
                yield (
                    min(spans)
                    + min(density)
                    + min(
                        0.55,
                        sum(
                            profile > 75
                            for u in (x, r)
                            for profile in rules.profile(ink.crop((u - 2, t + 4, u + 3, b - 4)))
                        )
                        / (b - t - 8)
                        * 0.6,
                    ),
                    x,
                    t,
                    r,
                    b,
                )


def _faint_edges(mini):
    """Require two parallel edges and closing strokes near all four corners."""
    # Use two independently observed parallel edges, short closing strokes,
    # and a clear margin on both sides of the complete text.
    w, h = mini.size
    a = mini.point(lambda p: 255 if p < 218 else 0)
    rows = rules.profile(a.crop((int(w * 0.28), 0, int(w * 0.72), h)))
    bands = rules.bands(rows, 48, 2)
    edges = []
    for u, v in bands:
        if v - u >= 14:
            continue
        y = max(range(u, v), key=rows.__getitem__)
        if rows[y] < 116:
            continue
        edges.append(y)
    if len(edges) > 12:
        return
    for t in edges:
        for b in edges:
            if not (37 <= b - t <= 74 and abs(t + b - h) < 150):
                continue
            d = b - t
            bars = rules.profile(a.crop((0, t + 3, w, b - 3)), True)
            heights = rules.bands(bars, 11, 2)
            if len(heights) > 48:
                continue
            ends = []
            for i, j in heights:
                if j - i > 16 or i < 3 or j > w - 3 or 0.36 * w < i < 0.64 * w:
                    continue
                col = max(range(i, j), key=bars.__getitem__)
                # fragmented closing strokes at both vertical ends
                sides = [
                    rules.profile(a.crop((col - 3, v, col + 4, v + round(d * 0.28))))
                    for v in (t + 2, b - round(d * 0.28) - 2)
                ]
                if min(sum(p > 0 for p in sub) for sub in sides) < 1:
                    continue
                ends.append((col, sum(p > 0 for sub in sides for p in sub) / (0.56 * d)))
            for x, h1 in ends:
                for z, h2 in ends:
                    if not (4.95 * d < z - x < 5.53 * d and h1 + h2 > 0.79):
                        continue
                    spans = [
                        sum(v > 0 for v in rules.profile(a.crop((x, t0 - 3, z, t0 + 4)), True))
                        / (z - x)
                        for t0 in (t, b)
                    ]
                    if min(spans) < 0.74:
                        continue
                    yield (
                        min(rows[t], rows[b]) / 119
                        + sum(spans)
                        + 0.5 * (h1 + h2)
                        - abs((z - x) / d - 5.24) * 1.3,
                        x,
                        t,
                        z,
                        b,
                    )


def _windows(image, *, illustration=False, faint=False):
    for approx, cx, cy, width in frames(image):
        if not (274 if faint else 340) <= width <= (800 if faint else 770):
            continue
        x, t = round(cx) - 494, round(cy) - 358
        if x < 0 or t < 0 or x + 988 > image.width or t + 716 > image.height:
            continue
        src = image.crop((x, t, x + 988, t + 716))
        mini = src.resize((494, 358), Image.Resampling.BOX)
        options = []
        limit = 14 if faint else 10
        for angle in range(approx - limit, approx + limit + 1):
            tilted = mini.rotate(angle, fillcolor=255)
            if faint:
                options.extend((*parts, angle) for parts in _faint_edges(tilted))
                continue
            for score, a, b, c, e in _rect(tilted):
                if not 4.9 < (c - a) / (e - b) < (6.15 if illustration else 5.65):
                    continue
                options.append((score - 1.5 * abs((c - a) / (e - b) - 5.26), a, b, c, e, angle))
        if options:
            _, a, b, c, e, angle = max(options)
            box = (2 * a, 2 * b, 2 * c, 2 * e)
            crop = src.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255).crop(box)
            yield crop, angle, x, t, box


def _single_line(crop, *, illustration=False):
    w, h = crop.size
    core = crop.crop((int(0.028 * w), int(0.18 * h), int(0.972 * w), int(0.82 * h)))
    core = ImageOps.autocontrast(core)
    ink = core.point(lambda n: 255 if n < 146 else 0)
    rows = [(a, b) for a, b in rules.bands(rules.profile(ink), 24, 1) if b - a > 7]
    if len(rows) != 1:
        return
    t, b = rows[0]
    if b - t < 0.23 * h or b - t > 0.55 * h or abs(t + b - core.height) > 0.23 * h:
        return
    span = rules.bands(rules.profile(ink, True), 14, 1)
    allowance = (0.16 if illustration else 0.1) * w
    if not span or span[0][0] > 0.10 * w or span[-1][1] < core.width - allowance:
        return
    if illustration:
        # Reproductions can omit the closing stroke. A nearby title rule
        # can then close the frame. Keep the entire line for checking.
        return core.crop((0, 0, min(core.width, span[-1][1] + 6), core.height))
    return core


def _stamp_phrase(words, *, restored=False):
    # A phrase must fill its own framed line. Do not accept surrounding
    # words, a single token, options or a cropped negative prefix.
    if len(words) != 2:
        return
    text = [word.text.rstrip(".-") for word in words]
    if not restored:
        text = [s.upper() for s in text]
    if text not in (["AS", "CONSTRUCTED"], ["AS", "BUILT"]):
        return
    a, b = words
    low, high, threshold = (0.54, 1.5, 76) if restored else (0.43, 1.64, 64)
    if (
        a.left > 140
        or b.right < 860
        or a.right >= b.left
        or abs(a.cy - b.cy) > 184
        or not low * b.height < a.height < high * b.height
        or min(a.confidence, b.confidence) < threshold
    ):
        return
    return join(words, " ")


def stamp(image, api, *, illustration=False, faint=False):
    from .recognition import PAGE, _time_left, _TimeLimit, restore_box, tess_words

    w, h = image.size
    windows = _windows(image, illustration=True) if illustration else _windows(image)
    if faint:
        windows = _windows(image, faint=True)
    for crop, angle, x, t, box in windows:
        if _time_left(api.started) < 1:
            api.stopped = True
            raise _TimeLimit("Incomplete stamp search")
        line = _single_line(crop, illustration=True) if illustration else _single_line(crop)
        if line is None:
            continue
        votes = []
        excluded = {"NOT", "NO", "CANCELLED", "SUPERSEDED", "VOID", "DRAFT", "PROPOSED"}
        conflict = False
        for height, mode in ((70, 7), (98, 6), (61, 11), (85, 7)):
            attempt = line.resize(
                (round(line.width * height / line.height), height), Image.Resampling.LANCZOS
            )
            got = tess_words(api, ImageOps.expand(attempt, 16, fill=255), PAGE, mode)
            conflict |= any(w.token in excluded for w in got)
            if phrase := _stamp_phrase(got):
                votes.append(phrase)
        if (not votes or faint and len(votes) < 2) and not conflict:
            # Dots and fine gaps can divide a pale leading letter into
            # disconnected strokes. Require the whole phrase on two
            # different completions of those gaps, including both words.
            settings = (
                (206, 5, 0.9, 1),
                (216, 5, 1.07, 0.94),
                (206, 3, 1.07, 0.94),
                (216, 5, 1, 1.15),
            )
            if faint:
                settings = (
                    (216, 5, 0.94, 1),
                    (225, 5, 1.04, 1.16),
                    (225, 3, 1, 1.15),
                    (233, 5, 1, 1.15),
                    (206, 5, 1, 1.15),
                    (216, 5, 1.04, 1.16),
                )
            for shade, stroke, sx, sy in settings:
                ink = line.point(lambda v: 0 if v < shade else 255).filter(
                    ImageFilter.MinFilter(stroke)
                )
                patch = ink.resize(
                    (round(line.width * sx), round(line.height * sy)), Image.Resampling.LANCZOS
                )
                got = tess_words(api, ImageOps.expand(patch, 16, fill=255), PAGE, 7)
                conflict |= any(w.token in excluded for w in got)
                if phrase := _stamp_phrase(got, restored=True):
                    votes.append(phrase)
        if (
            conflict
            or len(votes) < 2
            or len({word.text.upper().rstrip(".-") for word in votes}) != 1
            or max(word.confidence for word in votes) < 75
        ):
            continue
        src = [1000 * x / w, 1000 * t / h, 1000 * (x + 988) / w, 1000 * (t + 716) / h]
        ref = [
            1000 * (x + box[0]) / w,
            1000 * (t + box[1]) / h,
            1000 * (x + box[2]) / w,
            1000 * (t + box[3]) / h,
        ]
        return {
            "key": "document_type",
            "value": "as-built",
            "label": "Framed record stamp",
            "source_text": votes[0].text,
            "method": "ocr",
            "bbox": restore_box(ref, src, (988, 716), angle),
            "confidence": min(v.confidence for v in votes),
            "separate_mark": True,
        }


def _row_pairs(area, rows, *, thin=False):
    good = [entry for entry in rows if entry[1] - entry[0] < 12]
    if len(good) > 20:
        return
    yield from zip(good, good[1:])
    # On some originals the number box has a faded or sloping lower edge.
    candidates = rules.bands(rules.profile(area), 28, 6)
    for a, t in good:
        if any(105 < k - t < 198 for k, _ in good):
            continue
        tail = [
            (c, d) for c, d in candidates if (134 if thin else 143) <= c - t <= 174 and d - c < 38
        ]
        if len(tail) == 1:
            yield (a, t), tail[0]
        elif thin and not tail:
            # The lower border on a reduced copy sometimes runs into the
            # scale strip. A lighter projection must find just one thin line.
            faint = [
                (x, y)
                for x, y in rules.bands(rules.profile(area), 60, 4)
                if 116 <= x - t <= 131 and 4 <= y - x <= 11
            ]
            if len(faint) == 1:
                yield (a, t), faint[0]


def _cells(im, *, border=False, thin=False):
    # Some scans include the complete sheet edge and no microfilm surround.
    if border:
        x0, y0 = round(0.72 * im.width), round(0.78 * im.height)
        crop = im.crop((x0, y0, im.width, im.height))
    else:
        x0, y0 = round(0.71 * im.width), round(0.753 * im.height)
        crop = im.crop((x0, y0, round(0.933 * im.width), round(0.945 * im.height)))
    ink = crop.point(lambda v: 255 if v < 175 else 0)
    # Last long, upright rule cutting the lower edge of a reduced sheet.
    if border:
        rails = rules.bands(rules.profile(ink, True), 83, 5)
    else:
        rails = rules.bands(rules.profile(ink.filter(ImageFilter.MaxFilter(5)), True), 53, 3)
    for p, rgt in rails[::-1][:6]:
        if not 0.51 * crop.width < p < (0.99 if border else 0.90) * crop.width or rgt - p > 26:
            continue
        x = (p + rgt) // 2
        sub = ink.crop((x - 415, 0, x - 14, crop.height))
        rows = rules.bands(rules.profile(sub), 122 if border and not thin else 94, 4)
        for (t0, t), (b, b1) in _row_pairs(sub, rows, thin=thin):
            if not 116 <= b - t <= 198:
                continue
            area = ink.crop((0, t + 5, x + 14, b - 5))
            cols = rules.bands(rules.profile(area, True), 124, 5)
            if len(cols) < 2:
                continue
            x1 = cols[-2][1]
            x2 = cols[-1][0]
            if abs(x2 - x) > 15 or not 315 < x2 - x1 < (570 if border else 533):
                continue
            cell = crop.crop((x1 + 8, t + 7, x2 - 8, b - 7))
            black = cell.point(lambda v: 255 if v < 168 else 0)
            lines = rules.bands(rules.profile(black), 8, 3)
            if border and len(lines) == 2:
                # A circular seal can overlap the end of the caption. Only
                # trim its row. Always read the entire number underneath.
                part = black.crop((0, 0, round(0.62 * black.width), lines[1][0]))
                left = rules.bands(rules.profile(part), 8, 3)
                if len(left) == 1:
                    lines = left + lines[1:]
            yield x0 + x1 + 8, y0 + t + 7, cell, lines


def _slash(ink, span):
    x, z = span
    img = ink.crop((x, 0, z, ink.height))
    if not (frame := img.getbbox()):
        return False
    _, t, _, b = frame
    if z - x > (b - t) * 0.52 or b - t < 18:
        return False
    centres = []
    for v in (0.18, 0.5, 0.82):
        y = round(t + (b - t) * v)
        q = img.crop((0, y - 1, img.width, y + 2)).getbbox()
        if not q or q[2] - q[0] > 0.74 * (z - x):
            return False
        centres.append((q[2] + q[0]) / 2)
    return centres[0] > centres[1] > centres[2] and centres[0] - centres[2] >= 0.29 * (z - x)


def _reading(api, im, scales, valid, *, readings=None):
    from .recognition import PAGE, tess_words

    votes = defaultdict(list)
    for k, sy, mode in scales:
        patch = im.resize((round(im.width * k), round(im.height * sy)), Image.Resampling.LANCZOS)
        words = tess_words(api, ImageOps.expand(patch, 14, fill=255), PAGE, mode)
        if not words:
            continue
        token = join(words, "")
        if not (
            len(token.text) == 1 and token.text.islower() and token.confidence < 65
        ) and re.fullmatch(valid, token.text.upper()):
            votes[token.text.upper()].append(token.confidence)
            if readings is not None and token.confidence >= 65:
                readings.add(token.text.upper())
    if valid.startswith("DRAWING") and sum(map(len, votes.values())) >= 2:
        return "DRAWING", 0
    if len(votes) != 1:
        return
    text, confidence = next(iter(votes.items()))
    if len(confidence) >= 2:
        return text, max(confidence)


def _segments(patch, *, thin=False):
    # Separate slash strokes by their geometry. Their neighbours can be
    # handwritten, so require the full character count for each OCR read.
    ink = patch.point(lambda v: 255 if v < 150 else 0)
    glyphs = [(a, b) for a, b in rules.bands(rules.profile(ink, True), 16) if b - a >= 4]
    if not 8 <= len(glyphs) <= 15 or any(b - a > 48 for a, b in glyphs):
        return
    cuts = [i for i, pair in enumerate(glyphs) if _slash(ink, pair)]
    if len(cuts) != 2:
        return
    u, v = cuts
    if not (2 <= u <= 5 and 2 <= v - u <= 4 and len(glyphs) > v + 2):
        return
    widths = sorted(b - a for a, b in glyphs[:u])
    ordinary = widths[u // 2]
    if thin:
        # A pale hand-written suffix can split into two or three islands.
        # Join them only when the actual ink follows two bars and one
        # diagonal across the gap. Require separate OCR below.
        light = patch.point(lambda v: 255 if v < 220 else 0)
        groups = rules.bands(rules.profile(light, True), 3, 2)
        if groups:
            a, b = groups[-1]
            start = next((j for j, g in enumerate(glyphs) if g[0] >= a), len(glyphs))
            if (
                v + 2 <= start < len(glyphs)
                and b >= glyphs[-1][1]
                and a - glyphs[start - 1][1] > 3
                and 1.25 * ordinary < b - a < 2.65 * ordinary
                and _diagonal(light.crop((a, 0, b, light.height)))
            ):
                glyphs[start:] = [(a, b)]
    # A wider hand-lettered suffix needs its own read. Ambiguous, damaged
    # and raised additions must not disappear into the numeric part.
    suffix = next(
        (i for i, (a, b) in enumerate(glyphs) if i > v + 1 and b - a > ordinary * 1.25), None
    )
    if suffix is None:
        # Preserve hand-written superscripts. Compare with a full-size
        # digit on the same baseline, excluding dust and low punctuation.
        p, q = glyphs[-1]
        a, b = glyphs[-2]
        prev = ink.crop((a, 0, b, ink.height)).getbbox()
        last = ink.crop((p, 0, q, ink.height)).getbbox()
        if prev and last:
            height = prev[3] - prev[1]
            if (
                p - b >= 0.35 * ordinary
                and 0.4 * height < last[3] - last[1] < 0.73 * height
                and last[1] < prev[1]
                and last[3] < prev[3] - 0.34 * height
            ):
                suffix = len(glyphs) - 1
        # A faint addition may survive the normal column threshold at
        # just one end. Require a single wider stroke group in the gap.
        faint = [
            (x, r)
            for x, r in rules.bands(rules.profile(ink, True), 4, 1)
            if x > b + 3 and r - x >= 4
        ]
        if (
            suffix is None
            and len(faint) == 1
            and faint[0][0] <= p < q <= faint[0][1]
            and ordinary * 1.3 < faint[0][1] - faint[0][0] < ordinary * 2
        ):
            glyphs[-1] = faint[0]
            suffix = len(glyphs) - 1
    if suffix is None or len(glyphs) - suffix > 2:
        return
    return glyphs, (
        (0, u, "[0-9]"),
        (u + 1, v, "[A-Z]"),
        (v + 1, suffix, "[0-9]"),
        (suffix, len(glyphs), "[A-Z]"),
    )


def _diagonal(ink):
    bounds = ink.getbbox()
    if not bounds:
        return
    im = ink.crop(bounds)
    w, h = im.size
    if not 14 <= h <= 48 or not 0.55 * h < w < 1.47 * h:
        return
    rows = [im.crop((0, round(h * k / 6), w, round(h * (k + 1) / 6))).getbbox() for k in range(6)]
    if not all(rows):
        return
    if any(a > 0.17 * w or b < 0.83 * w for a, _, b, _ in (rows[0], rows[-1])):
        return
    if any(b - a > 0.46 * w for a, _, b, _ in rows[1:-1]):
        return
    centres = [(a + b) / 2 for a, _, b, _ in rows[1:-1]]
    return all(x > y for x, y in zip(centres, centres[1:])) and centres[0] - centres[-1] > 0.38 * w


def _pale_suffix(api, segment):
    from .recognition import PAGE, tess_words

    ink = segment.point(lambda v: 255 if v < 220 else 0)
    if not _diagonal(ink):
        return
    core = ImageOps.expand(segment.crop(ink.getbbox()), 4, 255)
    votes = []
    for stroke in (5, 7):
        for threshold in (175, 220, 240):
            bold = core.point(lambda v: 255 if v > threshold else 0).filter(
                ImageFilter.MinFilter(stroke)
            )
            for ratio in (0.8, 1, 1.25):
                im = bold.resize((round(bold.width * ratio * 2), bold.height * 2))
                words = tess_words(api, ImageOps.expand(im, 16, 255), PAGE, 10)
                if len(words) != 1 or words[0].confidence < 62:
                    continue
                word = words[0]
                if word.text == "Z":
                    votes.append(word.confidence)
                elif word.text.isalnum() and len(word.text) == 1 and word.confidence >= 71:
                    return
    if len(votes) >= 2 and max(votes) >= 75:
        return "Z", max(votes)


def _tight_read(api, segment, expr):
    """Recheck a poorly spaced group with its own top and bottom margins."""
    from .recognition import PAGE, tess_words

    box = segment.point(lambda v: 255 if v < 180 else 0).getbbox()
    if not box or box[3] - box[1] < 15:
        return
    core = segment.crop(box)
    for stroke in (1, 3, 5) if expr == "[A-Z]{1}" else (1,):
        im = core if stroke == 1 else core.filter(ImageFilter.MinFilter(stroke))
        votes = defaultdict(list)
        scales = (
            (1, 1, 10),
            (1.4, 1.45, 10),
            (1.5, 1.6, 7),
            (1.85, 2.2, 7),
            (2, 2, 10),
            (1.6, 1.2, 7),
            (1.86, 1.3, 7),
        )
        if expr.startswith("[0-9]"):
            # Condensed stencil numerals lose their crossbars when shrunk.
            # Compare the unscaled core with widened, height-normalised reads.
            scales = ((1, 1, 10), (1.6, 1.2, 7), (1.7, 1.25, 7), (1.8, 1.25, 7), (1.86, 1.3, 7))
        for sx, sy, mode in scales:
            scaled = im.resize(
                (round(im.width * sx), round(im.height * sy)), Image.Resampling.LANCZOS
            )
            got = tess_words(api, ImageOps.expand(scaled, 14, fill=255), PAGE, mode)
            if got:
                token = join(got, "")
                if token.confidence >= 58 and re.fullmatch(expr, token.text.upper()):
                    votes[token.text.upper()].append(token.confidence)
        if len(votes) > 1:
            return
        if votes:
            text, scores = next(iter(votes.items()))
            if len(scores) >= 3 and max(scores) >= 74:
                return text, max(scores)


def _confirm_digit(api, patch, glyphs, value, readings):
    """Resolve a single ambiguous numeral with a third, isolated crop.

    Only consider a number seen in the original group AND agreed on by the
    tight group. Refuse competing isolated digits or any change of letter.
    """
    from .recognition import PAGE, tess_words

    if value not in readings or not value.isdecimal():
        return False
    diff = [i for i, char in enumerate(value) if any(s[i] != char for s in readings)]
    if len(diff) != 1:
        return False
    i = diff[0]
    a, b = glyphs[i]
    digit = patch.crop((a, 0, b, patch.height))
    ink = digit.point(lambda v: 255 if v < 180 else 0).getbbox()
    if not ink or ink[3] - ink[1] < 15:
        return False
    core = digit.crop(ink)
    scores = []
    for sx, sy, mode in ((1, 1, 10), (1.5, 1.5, 10), (2, 2, 10), (3.1, 3.4, 13), (1.3, 1.7, 13)):
        trial = core.resize(
            (round(sx * core.width), round(sy * core.height)), Image.Resampling.LANCZOS
        )
        words = tess_words(api, ImageOps.expand(trial, 14, fill=255), PAGE, mode)
        if not words:
            continue
        token = join(words, "")
        if token.confidence >= 65 and token.text.isdecimal():
            if token.text != value[i]:
                return False
            scores.append(token.confidence)
    return len(scores) >= 3 and max(scores) >= 85


def _stencil_pair(api, patch, glyphs, readings):
    """Check a disputed digit in a pair against the hole in the original ink.

    A tall closed counter distinguishes a zero from a six or eight. A lower
    counter can distinguish a six from a five. Nothing is guessed from these
    shapes alone. The original group, the filtered group and the isolated
    character must all have actually produced the same reading.
    """
    from . import film_details
    from .outline_evidence import _reads
    from .recognition import PAGE, tess_words

    if len(glyphs) != 2 or len(readings) < 2 or not all(re.fullmatch(r"\d\d", s) for s in readings):
        return
    changes = [i for i in range(2) if len({s[i] for s in readings}) > 1]
    if len(changes) != 1:
        return
    i = changes[0]
    options = {s[i] for s in readings}
    a, b = glyphs[i]
    glyph = patch.crop((a, 0, b, patch.height))
    box = glyph.point(lambda v: 255 if v < 180 else 0).getbbox()
    if not box:
        return
    core = glyph.crop(box)
    if not 23 <= core.height <= 42 or not 0.28 < core.width / core.height < 0.59:
        return
    if options <= {"0", "6", "8"} and "0" in options and film_details._counter(glyph, box) == "0":
        expected = "0"
        adjust = ImageFilter.MinFilter(3)
    elif (
        options == {"5", "6"} and film_details._counter(core.rotate(180), (0, 0, *core.size)) == "9"
    ):
        expected = "6"
        adjust = ImageFilter.MaxFilter(3)
    else:
        return
    pair = patch.crop((glyphs[0][0], 0, glyphs[1][1], patch.height))
    ink = pair.point(lambda v: 255 if v < 180 else 0).getbbox()
    votes = []
    for words in _reads((pair.crop(ink).filter(adjust), PAGE), api):
        if len(words) != 1:
            continue
        word = words[0]
        if word.confidence >= 80 and re.fullmatch("[0-9]{2}", word.text):
            if word.text not in readings or word.text[i] != expected:
                return
            votes.append(word)
    if len(votes) < 3 or max(v.confidence for v in votes) < 89:
        return
    isolated = []
    heavier = core.filter(ImageFilter.MinFilter(3))
    for h, ratio in (
        (31, 1.2),
        (41, 1.3),
        (37, 1.4),
        (58, 1.54),
        (46, 1.62),
        (43, 1.06),
        (52, 1.24),
    ):
        view = heavier.resize(
            (round(core.width * h * ratio / core.height), h), Image.Resampling.LANCZOS
        )
        words = tess_words(api, ImageOps.expand(view, 14, 255), PAGE, 10)
        if len(words) == 1 and words[0].confidence >= 78 and words[0].text.isdecimal():
            if words[0].text != expected:
                return
            isolated.append(words[0].confidence)
    if len(isolated) >= 2 and max(isolated) >= 85:
        return votes[0].text, min([v.confidence for v in votes] + isolated)


def number(image, api, *, border=False, thin=False):
    """Read a slash-delimited identifier from a single labelled number cell."""
    from .drawing import drawing_identifier

    cells = []
    for x, y, cell, lines in _cells(image, border=border, thin=thin):
        lines = [(a, b) for a, b in lines if b - a > 6 and (a < cell.height - 15 or b - a > 15)]
        if not 2 <= len(lines) <= 3:
            continue
        (a, b), (t, z) = lines[:2]
        if (
            t - b < 11
            or not 9 <= b - a < 24
            or not (20 if thin else 22) < z - t < 48
            or any(p < cell.height - 20 for p, _ in lines[2:])
        ):
            continue
        head = cell.crop((0, 0, round(0.62 * cell.width) if border else cell.width, b + 10))
        caption = _reading(api, head, [(v, 2, 7) for v in (1.4, 1.7, 2)], r"DRAWING[A-Z]{1,3}\.?")
        if not caption:
            wider = _reading(
                api, head, [(1.3, 2.1, 7), (1.2, 2.1, 6), (2.2, 2, 7)], r"DRAWING[A-Z]{1,3}\.?"
            )
            if not wider and thin:
                bounds = head.point(lambda v: 255 if v < 160 else 0).getbbox()
                if bounds:
                    wider = _reading(
                        api,
                        head.crop(bounds),
                        [(sx, 2, 7) for sx in (2, 2.8, 3.18, 3.6, 4)],
                        r"DRAWINGNO[.,-]?",
                    )
            if not wider:
                continue
        cells.append((x, y + t - 5, cell.crop((0, t - 5, cell.width, z + 5))))
    if len(cells) != 1:
        return
    x, y, patch = cells[0]
    if not (parts := _segments(patch, thin=thin)):
        return
    glyphs, blocks = parts
    tokens = []
    for first, last, expr in blocks:
        segment = patch.crop((glyphs[first][0], 0, glyphs[last - 1][1], patch.height))
        scales = [(v, 1.12, 7) for v in (1, 1.2, 1.5, 1.8, 2.1)]
        if len(tokens) == 1:
            scales.extend(((1.03, 1, 10), (0.94, 1.22, 10), (0.94, 1, 10), (0.85, 0.98, 10)))
        if len(tokens) == 2:
            scales = [(v, 1.12, 7) for v in (1, 1.2, 1.5, 1.8, 1.98)] + [(1, 1, 6), (0.87, 1, 7)]
        if len(tokens) == 3:
            scales = [(v, 1.12, 7) for v in (0.92, 1, 1.2)] + [
                (0.94, 1, 10),
                (0.93, 1.5, 7),
                (0.78, 1.14, 7),
            ]
        pattern = expr + "{" + str(last - first) + "}"
        readings = set()
        found = _reading(api, segment, scales, pattern, readings=readings)
        if thin and len(tokens) == 2 and pattern == "[0-9]{2}" and len(readings) > 1:
            if confirmed := _stencil_pair(api, patch, glyphs[first:last], readings):
                tokens.append(confirmed)
                continue
        if not found or thin and found[1] < 57:
            tighter = _tight_read(api, segment, pattern)
            if found and tighter and found[0] != tighter[0]:
                return
            found = tighter
        if (
            thin
            and not found
            and len(tokens) == 3
            and pattern == "[A-Z]{1}"
            and not readings - {"Z"}
        ):
            found = _pale_suffix(api, segment)
        if not found or found[1] < 57:
            return
        if readings - {found[0]} and not _confirm_digit(
            api, patch, glyphs[first:last], found[0], readings
        ):
            return
        tokens.append(found)
    value = "/".join(v for v, c in tokens[:3]) + tokens[-1][0]
    if not drawing_identifier(value):
        return
    ref = Word(
        value,
        (x + glyphs[0][0]) * 1000 / image.width,
        y * 1000 / image.height,
        (x + glyphs[-1][1]) * 1000 / image.width,
        (y + patch.height) * 1000 / image.height,
        min(v[1] for v in tokens),
    )
    return hit("drawing_id", ref, "Drawing number (microfilm)", "ocr")


def _header(words):
    tokens = {w.token for w in words}
    return (
        bool(tokens & {"MICROFILM", "MICROFILMING"})
        and "SCALE" in tokens
        and (len(tokens & {"DATE", "CENTIMETRES", "INCHES"}) >= 2)
        and bool(tokens & {"ROLL", "REEL"})
    )


def record_figure(words, hits):
    """Locate a numbered reproduction by its own title, never by a file name.

    This is a search cue only. A candidate status requires an independent
    framed, affirmative mark on the reproduced drawing as well.
    """
    from .title_block import lines

    if not {"drawing_id", "revision"} <= {v["key"] for v in hits}:
        return
    captions = [w for w in words if w.token == "DRAWINGTITLE" and w.left > 600 and w.cy > 540]
    if len(captions) != 1:
        return
    label = captions[0]
    panel = [w for w in words if w.left >= label.left - 5 and label.cy + 7 < w.cy < label.cy + 53]
    if not 5 <= len(panel) <= 14 or len(lines(panel)) != 1:
        return
    caption = join(lines(panel)[0])
    if re.fullmatch(
        r"FIGURE \d{1,3}(?:\.\d{1,3}){1,3} (?:[A-Z]{2,25} ){0,6}"
        r"(?:BRIDGE|VIADUCT|UNDERPASS|OVERBRIDGE|FOOTBRIDGE) AS[- ]BUILT DRAWING",
        caption.text.upper(),
    ) and not re.search(
        r"\b(?:NOT|NEVER|EXAMPLE|PROPOSED|UNVERIFIED|DRAFT|SUPERSEDED|VOID|CANCELLED|NO)\b",
        caption.text.upper(),
    ):
        return caption


def inspect_searchable(sheet, api, extra, warnings):
    """Read only a framed mark and a labelled cell on a checked search-layer scan."""
    warnings.extend(("check_frame_ocr", "check_missing_issue"))
    if ref := number(sheet, api, border=True):
        extra.append(ref)
    else:
        warnings.append("check_archive_number")
    if mark := stamp(sheet, api):
        extra.append(mark)
    return True


def inspect_raster(image, api, extra, figures, warnings):
    """Identify a reduced record in an image-only submission.

    A dark scale strip is a cheap filter, not evidence. Require a complete
    microfilming legend or a ruled, labelled drawing number below a blank
    surround. Restore positions after correcting the slope of the border.
    """
    from . import film_notes
    from .recognition import _original, _time_left, _TimeLimit, deskew, region, tess_words

    w, h = image.size
    if not 1.08 <= w / h <= 1.56 or not 3200 <= w <= 8600 or _time_left(api.started) < 5:
        return False
    view = ImageOps.autocontrast(image.convert("L"))
    top = view.resize((500, 360), Image.Resampling.BOX).crop((0, 0, 500, 60))
    rows = top.resize((1, 60), Image.Resampling.BOX).tobytes()
    peak = min(rows)
    empty = peak == 255 and w / h < 1.3
    if not empty and (peak > 238 or not 15 < rows.index(peak) < 56):
        return False
    angle = deskew(view, full_page=True)
    if angle:
        view = view.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)
    if not empty:
        pos = (225, 12, 723, 91)
        if not any(
            _header(tess_words(api, region(view, pos, edge), pos, 11)) for edge in (3555, 4400)
        ):
            return False
    border = w / h < 1.31
    identifier = mark = None
    sizes = (4500, 5000, 4800, 5100, 5200, 4600) if border else (5000, 4350, 5100, 5250, 5600, 6100)
    for edge in sizes:
        height = round(h * edge / w)
        if edge * height > 27_000_000 or _time_left(api.started) < 2.5:
            break
        with view.resize((edge, height), Image.Resampling.LANCZOS) as sheet:
            if not identifier and edge != 4350:
                identifier = number(sheet, api, border=border, thin=True)
            if not mark and (not empty or identifier) and edge not in (5100, 5250):
                mark = stamp(sheet, api)
                if not mark and not border and edge == 5000 and _time_left(api.started) > 4:
                    mark = stamp(sheet, api, faint=True)
        if identifier and mark:
            break
    if empty and not identifier:
        # Where the scale strip has been cropped, require an intact
        # DRAWING caption in the lower right and a scale above it.
        rect = (800, 891, 995, 958)
        labels = tess_words(api, region(view, rect, 4350), rect, 11)
        if not {"SCALE", "DRAWING"} <= {w.token for w in labels}:
            return False
        with view.resize((5000, round(5000 * h / w)), Image.Resampling.LANCZOS) as sheet:
            mark = stamp(sheet, api)
        if not mark:
            return False
    warnings.extend(("check_frame_ocr", "check_missing_issue"))
    if not identifier:
        warnings.append("check_archive_number")
    for entry in (identifier, mark):
        if entry:
            if angle:
                _original(entry, (w, h), angle)
            extra.append(entry)
    if not border:
        try:
            from .dimensions import MAX_PER_PAGE

            with view.resize((5600, round(h * 5600 / w)), Image.Resampling.LANCZOS) as sheet:
                for item in film_notes.read(sheet, api):
                    if len(figures) >= MAX_PER_PAGE:
                        warnings.append("check_dimension_limit")
                        break
                    if angle:
                        _original(item, (w, h), angle)
                    figures.append(item)
        except _TimeLimit:
            api.stopped = True
            warnings.append("ocr_detail_limit")
        except (ValueError, OverflowError, IndexError):
            warnings.append("check_dimension_unreadable")
    return True


def inspect(page, api, extra, figures, warnings):
    """Use only after the PDF worker has checked this page's image budget."""
    import pypdfium2 as pdf

    from ..bridge_check.raster import render_checked_page
    from . import film_notes
    from .dimensions import MAX_PER_PAGE
    from .recognition import _time_left, _TimeLimit, region, tess_words

    w, h = page.get_size()
    if not 1.38 <= w / h <= 1.55 or pdf.raw.FPDFPage_CountObjects(page) != 1:
        return False
    image = next(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]), None)
    if image is None or min(image.get_px_size()) < 4000:
        return False
    pos = (225, 12, 723, 91)
    head = tess_words(api, ImageOps.autocontrast(region(page, pos, 3555)), pos, 11)
    if not _header(head):
        return False
    warnings.append("check_frame_ocr")
    # Suffixes on the reduced drawing are not separate issue identifiers.
    warnings.append("check_missing_issue")
    with render_checked_page(page) as sheet:
        if ref := number(sheet, api):
            extra.append(ref)
        else:
            warnings.append("check_archive_number")
        mark = stamp(sheet, api)
        if not mark and sheet.width > 5000 and _time_left(api.started) >= 3:
            # A second pixel grid can restore thin frame edges. Retain the
            # same geometry, phrase and agreement requirements at both sizes.
            with sheet.resize(
                (5000, round(5000 * sheet.height / sheet.width)), Image.Resampling.LANCZOS
            ) as reduced:
                mark = stamp(reduced, api)
        if mark:
            extra.append(mark)
        try:
            for figure in film_notes.read(sheet, api):
                if len(figures) >= MAX_PER_PAGE:
                    warnings.append("check_dimension_limit")
                    break
                figures.append(figure)
        except _TimeLimit:
            # A completed, isolated mark and number are independent of notes.
            # Do not launch any further OCR or hide the incomplete search.
            api.stopped = True
            warnings.append("ocr_detail_limit")
        except (ValueError, IndexError, OverflowError):
            warnings.append("check_dimension_unreadable")
    return True
