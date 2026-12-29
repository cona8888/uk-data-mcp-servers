"""Cross-check inclined handwriting against ruled details on verified microfilm."""

from __future__ import annotations

import re

from PIL import Image, ImageDraw, ImageOps

from . import film_notes
from .dimensions import _candidate
from .ruled_scans import bands, profile
from .title_block import bbox, join


def _counter(image, rect):
    """Check the enclosed space inside a numeral at two ink thresholds."""
    patch = image.crop(rect)
    h = patch.height
    if not (12 <= h <= 38 and 5 <= patch.width <= 40):
        return
    results = []
    for threshold in (132, 166):
        mask = ImageOps.expand(patch.point(lambda v: 255 if v < threshold else 0), 1, fill=0)
        ImageDraw.floodfill(mask, (0, 0), 255)
        holes = ImageOps.invert(mask)
        box = holes.getbbox()
        if not box or holes.histogram()[255] < 0.08 * patch.width * h:
            return
        _, t, _, b = box
        if len(bands(profile(holes), 1)) != 1 or t > h * 0.31:
            return
        if b - t > h * 0.54 and b > 0.70 * h:
            results.append("0")
        elif 0.25 * h < b - t < 0.51 * h and b <= 0.66 * h:
            results.append("9")
        else:
            return
    if len(set(results)) == 1:
        return results[0]


def _inclined(api, image, entry):
    """Require separate numeric and unit-bearing reads plus visible digit shapes.

    A closed zero can be mistaken for an eight, or the upper loop of a nine
    for a three. Only count readings consistent with intact counters. Nothing
    is substituted into the number. Keep disagreements on other digits.
    """
    (a, t, u, b), m1, _, digits = entry
    h = b - t
    if not (
        2 <= len(digits) <= 4
        and m1[2] - m1[0] > 0.78 * h
        and a > h
        and t > 4
        and b + 4 < image.height
        and u + h < image.width
    ):
        return
    shapes = [_counter(image, rect) for rect in digits]
    if not any(shapes):
        return
    valid = []
    for use_unit in (True, False):
        crop = (a - 2, t - 1, u + 2, b + 1) if use_unit else (a - 2, t - 2, m1[0], b + 1)
        pattern = r"([1-9]\d{1,3})" + (r"mm[.,]?" if use_unit else "")
        votes = []
        for stretch, slant in ((0.92, 0.18), (0.98, 0.30), (1.14, 0.24), (1.1, 0.30)):
            words = film_notes._read(api, image, crop, stretch, slant)
            if not words:
                continue
            token = join(words, "")
            if token.confidence < 60:
                continue
            if match := re.fullmatch(pattern, token.text, re.I):
                number = match[1]
                if len(number) != len(digits):
                    return
                if any(s and v != s for s, v in zip(shapes, number)):
                    continue
                votes.append((number, token.confidence))
        if len(votes) < 2 or max(v[1] for v in votes) < 80:
            return
        valid.extend(votes)
    if len({n for n, _ in valid}) == 1:
        return valid[0][0], min(c for _, c in valid)


def _tilted(image, rect):
    """Follow a slightly skewed dimension line between visible arrowheads."""
    from .scan_callouts import _rule

    a, t, u, b = rect
    h = b - t
    if not 13 <= h <= 27 or not (rule := _rule(image, rect)):
        return
    y, _ = rule
    left, right = max(0, a - 24 * h), min(u + 24 * h, image.width)
    strip = image.crop((left, y - 32, right, y + 33))
    for slope in (0.01, -0.01, 0.02, -0.02):
        part = strip.transform(
            strip.size,
            Image.Transform.AFFINE,
            (1, 0, 0, slope, 1, -slope * (a + u - 2 * left) / 2),
            Image.Resampling.BICUBIC,
            fillcolor=255,
        )
        ink = part.point(lambda v: 255 if v < 150 else 0)
        score = profile(ink.crop((a - left - h, 25, u - left + h, 39)))
        if max(score) < 214:
            continue
        row = 25 + score.index(max(score))
        trace = profile(ink.crop((0, row - 3, ink.width, row + 4)), True)
        for x, r in bands(trace, 25, 5):
            if not 10 < x < a - left - h < u - left + h < r < ink.width - 10 or r - x < 8 * h:
                continue
            if sum(v >= 25 for v in trace[x:r]) < 0.94 * (r - x):
                continue
            heads = [(i, j) for i, j in bands(trace[x:r], 114, 3) if 0.26 * h < j - i < 2 * h]
            if len(heads) != 2 or heads[0][0] > 0.72 * h or r - x - heads[-1][1] > 0.72 * h:
                continue
            if all(
                max(profile(ink.crop((col - 9, row - h, col + 9, row + h + 1)), True)) > 178
                for col in (x, r)
            ):
                dy = round(abs(slope) * (r - x)) + 2
                return (x + left, y - dy, r + left, y + dy)


def _heading(api, image, horizontal):
    from .recognition import tess_words

    a, t, u, b = horizontal
    h = b - t
    rect = (
        max(0, a - 22 * h),
        b + 12 * h,
        min(image.width, u + 32 * h),
        min(image.height, b + 32 * h),
    )
    if rect[3] <= rect[1] + 2 * h:
        return
    patch = image.crop(rect)
    votes = []
    for scale in (1, 0.76):
        words = tess_words(
            api,
            patch.resize(
                (round(patch.width * scale), round(patch.height * scale)), Image.Resampling.LANCZOS
            ),
            rect,
            11,
        )
        names = [
            join((z, w))
            for z, w in zip(words, words[1:])
            if z.token in ("GULLY", "GULLEY")
            and w.token == "POT"
            and abs(z.cy - w.cy) < 0.5 * h
            and 0 < w.left - z.right < 3 * h
            and 0 < z.height < 4 * h
            and abs(w.cx - a) < 10 * h
            and min(z.confidence, w.confidence) >= 72
        ]
        if len(names) != 1:
            return
        votes.extend(names)
    if abs(votes[0].cx - votes[1].cx) < h and abs(votes[0].cy - votes[1].cy) < h:
        return join(votes)


def _crossing(image, across, down):
    """Two independently traced lines on one detail must actually intersect."""
    x, t, r, b = across
    a, y, u, z = down
    vertical = (y + z) / 2
    cross = image.height - (a + u) / 2
    return (
        x + 0.21 * (r - x) < vertical < r - 0.21 * (r - x)
        and image.height - u < t < b < image.height - a
        and cross < t
    )


def paired(api, image, vertical, horizontal, turned):
    """Classify a width and depth only when the feature and both lines agree."""
    pairs = []
    for across in horizontal:
        rect = across[0]
        if not (line := film_notes._bounded_rule(image, rect)):
            continue
        for down in turned:
            y = down[0][3]
            if not line[0] < y < line[2]:
                continue
            rule = film_notes._bounded_rule(vertical, down[0]) or _tilted(vertical, down[0])
            if rule and _crossing(image, line, rule):
                pairs.append((across, line, down, rule))
    if len(pairs) != 1:
        return
    across, line, down, rule = pairs[0]
    if not (title := _heading(api, image, across[0])):
        return
    from .recognition import _turned_box

    label = film_notes._word(
        "Gully pot", image, (title.left, title.top, title.right, title.bottom), title.confidence
    )
    checked = []
    for entry, sheet, limits, kind in [
        (across, image, line, "width"),
        (down, vertical, rule, "depth"),
    ]:
        if not (value := _inclined(api, sheet, entry)):
            return
        n, score = value
        word = film_notes._word(n + "mm", sheet, entry[0], score)
        result = _candidate(kind, "Gully pot " + kind, word, n, "mm", "value", "ocr", ref=label)
        if not result:
            return
        result["line_bbox"] = bbox(film_notes._word("", sheet, limits, score))
        result["context"] = (
            "Check the two crossing dimension lines and the gully detail on the original."
        )
        if kind == "depth":
            for key in ("bbox", "line_bbox"):
                result[key] = _turned_box(result[key], 270)
            result["rotate_ccw"] = 270
        checked.append(result)
    yield from checked
