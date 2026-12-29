"""Small, repeated pipe callouts on a scanned long section.

Look for a stack above the profile table. Read the middle row on its own
at two independent resolutions and check the surrounding annotation.
Never report the adjacent chainage, pipe identifier or invert level.
"""

from __future__ import annotations

import re
from statistics import median

from PIL import ImageChops, ImageOps

from . import dimensions as dim
from .title_block import join

_RUN = re.compile(rb"\x01(?:\x00{0,6}\x01)+")
_DIAMETER = re.compile(r"([1-9]\d{1,3})mm DIAMETER PIPE", re.I)


def _bands(im):
    w, h = im.size
    if not (1900 <= w <= 2150 and 1050 <= h <= 1800):
        return []
    # Connect rows of black text across tiny voids at this resolution.
    spread = ImageChops.darker(ImageChops.offset(im, 0, 1), ImageChops.offset(im, 0, -1))
    pixels = ImageChops.darker(im, spread).point([int(v <= 184) for v in range(256)]).tobytes()
    prev = []
    boxes = []
    for y in range(int(h * 0.03), int(h * 0.94)):
        row = pixels[y * w : (y + 1) * w]
        active = []
        for m in _RUN.finditer(row):
            a, b = m.span()
            if not (
                64 < b - a < 162
                and w * 0.025 < a < b < w * 0.98
                and row.count(1, a, b) >= (b - a) * 0.26
            ):
                continue
            near = [q for q in prev if abs(q[0] - a) + abs(q[1] - b) < 26]
            if near:
                band = near[0]
                band[0] = min(a, band[0])
                band[1] = max(b, band[1])
                band[-1] = y
            else:
                band = [a, b, y, y]
                boxes.append(band)
                if len(boxes) > 1800:
                    return []
            active.append(band)
        prev = active
    return [q for q in boxes if q[3] - q[2] >= 2]


def _centres(bands):
    if len(bands) > 320:
        return
    for q in bands:
        w, h, y = q[1] - q[0], q[3] - q[2], median(q[2:])
        if not (4 <= h <= 9 and 12 < w / h < 20 and 72 < w < 128):
            continue
        above = any(
            -0.14 * w < j[0] - q[0] < 0.25 * w
            and 6.5 < y - median(j[2:]) < 15
            and 0.92 * w < j[1] - q[0] < 1.66 * w
            for j in bands
        )
        below = any(
            abs(j[0] - q[0]) < 5
            and 6.5 < median(j[2:]) - y < 15
            and 0.78 * w < j[1] - j[0] < 1.18 * w
            for j in bands
        )
        if above and below:
            yield q


def _row(seq):
    if (
        len(seq) == 3
        and all((v.confidence or 0) >= 87 for v in seq)
        and _DIAMETER.fullmatch(join(seq).text)
    ):
        return seq


def _pair(left, right, context):
    if not (_row(left or []) and _row(right or [])) or not all(
        v.text == z.text and abs(v.cx - z.cx) < 1 and abs(v.cy - z.cy) < 1
        for v, z in zip(left, right)
    ):
        return
    row = min((left, right), key=lambda words: join(words).confidence)
    label = join(row)
    h = label.height
    around = [w for w in context if abs(label.cy - w.cy) < 2.8 * h]
    # The words above identify the crossing. The complete, repeated middle
    # line provides both the unit and the semantic role. Keep all qualifiers.
    if not any(
        (w.confidence or 0) >= 75
        and label.cy - 2.4 * h < w.cy < label.cy - 0.65 * h
        and (w.token in {"CHAINAGE", "PIPE"} or w.text == "@" or w.text.startswith("CU_"))
        for w in around
    ) or not any(
        w.token == "INVERT"
        and (w.confidence or 0) >= 80
        and 0.65 * h < w.cy - label.cy < 2.4 * h
        and abs(w.left - label.left) < h
        for w in around
    ):
        return
    if any(
        w.token
        in {"MIN", "MAX", "MINIMUM", "MAXIMUM", "TBC", "VOID", "NOT", "APPROX", "OR", "NOMINAL"}
        or re.search("[<>≤≥±≈~]", w.text)
        for w in around
    ):
        return
    same = [w for w in around if abs(w.cy - label.cy) < 0.48 * h]
    if (
        len(same) != 3
        or join(same).text != label.text
        or any((w.confidence or 0) < 80 for w in same)
    ):
        return
    fig = row[0]
    item = dim._candidate(
        "diameter", "Pipe diameter on profile", fig, fig.text[:-2], "mm", "value", "ocr", ref=label
    )
    if item:
        return {
            **item,
            "raw": label.text,
            "pass": "detail",
            "context": "Verify the crossing, chainage and profile. The invert level is separate.",
        }


def read(source, overview, api):
    from .recognition import _TimeLimit, region, tess_words

    w, h = overview.size
    clusters = list(_centres(_bands(overview)))
    if not 2 <= len(clusters) <= 18:
        return

    def check(rect, edge, mode):
        im = region(source, rect, edge)
        x, t, u, b = rect
        dx, dy = (u - x) * 13 / im.width, (b - t) * 13 / im.height
        return tess_words(api, ImageOps.expand(im, 13, 255), (x - dx, t - dy, u + dx, b + dy), mode)

    for a, b, y, z in clusters:
        line = (1000 * (a - 4) / w, 1000 * (y - 1.9) / h, 1000 * (b + 3) / w, 1000 * (z + 1.6) / h)
        panel = (line[0], 1000 * (y - 13) / h, 1000 * (b + 22) / w, 1000 * (z + 12.8) / h)
        try:
            left = _row(check(line, 6500, 7))
            if left and (right := _row(check(line, 8750, 7))):
                for scale in (5650, 7090):
                    if item := _pair(left, right, check(panel, scale, 6)):
                        yield item
                        break
        except _TimeLimit:
            return
