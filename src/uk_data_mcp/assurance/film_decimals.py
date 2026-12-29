"""Raised decimal points on hand-lettered, ruled metre dimensions.

Only for checked microfilm frames. An OCR token such as '60m' cannot tell
'6·0m' from '60m'. Require a discrete ink component, a ruled dimension and
separate agreement on both digits and the trailing digit with its unit.
"""

from __future__ import annotations

import re
from collections import defaultdict

from PIL import Image, ImageOps

from .ruled_scans import bands, profile
from .title_block import bbox, join


def _ticks(image, box, y):
    """Locate a pair of slashed ticks even where the fine line has faded."""
    a, t, b, e = box
    h = e - t
    x = max(0, a - 20 * h)
    strip = image.crop((x, y - 4, min(image.width, b + 20 * h), y + 5))
    ink = strip.point(lambda v: 255 if v < 165 else 0)
    trace = profile(ink, True)
    ticks = []
    for start, r in bands(trace, 128, 2):
        if not 5 <= r - start <= 12 or max(trace[start:r]) < 185:
            continue
        # Ink shifts to the left below the rule. Reject plain uprights.
        for dy in (0, 1, -1):
            above = ink.crop((start, 1 + dy, r, 3 + dy)).getbbox()
            below = ink.crop((start, 6 + dy, r, 8 + dy)).getbbox()
            if above and below and above[0] + above[2] >= below[0] + below[2] + 2:
                ticks.append((start + r) // 2)
                break
    for left, right in zip(ticks, ticks[1:]):
        if not x + left + 0.5 * h <= a < b <= x + right - 0.5 * h:
            continue
        if abs(a + b - 2 * x - left - right) > 0.26 * (right - left):
            continue
        if sum(v >= 24 for v in trace[left:right]) >= 0.83 * (right - left):
            return (x + left, y - 3, x + right, y + 3)


def _sites(image, glyphs):
    from .film_notes import _bounded_rule
    from .scan_callouts import _rule

    # Pair two cap-height characters with a shorter, wider lower-case m.
    bins = defaultdict(list)
    for x, y, u, b in glyphs:
        if 8 <= b - y <= 36 and 3 <= u - x <= 44:
            bins[x // 48, b // 18].append((x, y, u, b))

    def near(x, b):
        area = [
            bins.get((i, j), ())
            for i in range(x // 48 - 1, x // 48 + 2)
            for j in range(b // 18 - 1, b // 18 + 2)
        ]
        if sum(map(len, area)) <= 48:
            for items in area:
                yield from items

    budget = 96
    for a, t, r, b in glyphs:
        h = b - t
        if not 13 <= h <= 29 or not 0.32 * h < r - a < 1.28 * h:
            continue
        for x, y, q, z in near(r, b):
            if not (
                0 < x - r < 0.69 * h
                and abs(t - y) < 0.24 * h
                and abs(z - b) < 0.22 * h
                and 0.46 * h < q - x < 1.3 * h
            ):
                continue
            for u, top, v, base in near(q, b):
                if not (
                    -0.39 * h < u - q < 0.4 * h
                    and 0.1 * h < top - y < 0.45 * h
                    and abs(base - z) < 0.23 * h
                    and 0.65 * h < v - u < 1.68 * h
                ):
                    continue
                budget -= 1
                if budget < 0:
                    return
                rect = a, min(t, y), v, max(b, base, z)
                if a < 2 * h or v + 2 * h >= image.width or rect[3] + 2 * h >= image.height:
                    continue
                rule = _rule(image, rect)
                if not rule or rule[1] < 155 or not 2 <= rule[0] - rect[3] <= 6:
                    continue
                # Exclude e.g. a third digit, a sign, trailing text or an
                # adjacent second 'm'. Allow a small full stop at the baseline.
                left = image.crop((a - round(0.6 * h), rect[1], a, rect[3]))
                right = image.crop((v, rect[1], v + round(0.45 * h), rect[3] - round(0.25 * h)))
                if min(left.getextrema()[0], right.getextrema()[0]) < 128:
                    continue
                line = _bounded_rule(image, rect, compact=True) or _ticks(image, rect, rule[0])
                if line:
                    yield rect, line


def _parts(patch):
    """Separate the raised dot from a hyphen, mark on the baseline or dust."""
    ink = patch.point(lambda v: 255 if v < 148 else 0)
    parts = []
    for a, b in bands(profile(ink, True), 7):
        rect = ink.crop((a, 0, b, ink.height)).getbbox()
        parts.append((a, rect[1], b, rect[3]))
    h = ink.height - 2
    if len(parts) == 5:
        a, t, b, z = parts.pop()
        if z - t > 0.25 * h or b - a > 0.25 * h or t < 0.74 * h:
            return
    if len(parts) != 4:
        return
    first, (a, t, b, z), last, unit = parts
    if not (
        2 <= b - a <= 0.26 * h
        and 2 <= z - t <= 0.24 * h
        and 0.6 <= (b - a) / (z - t) <= 1.5
        and 0.37 * h <= (t + z) / 2 - 1 <= 0.65 * h
        and ink.crop((a, t, b, z)).histogram()[255] >= max(5, 0.5 * (b - a) * (z - t))
    ):
        return
    if (
        any(r[3] - r[1] < 0.77 * h for r in (first, last))
        or not 0.48 * h <= unit[3] - unit[1] <= 0.88 * h
    ):
        return
    return first[0], last[0], last[2], unit[2]


def _read(api, patch):
    from .recognition import PAGE, tess_words

    def vote(crop, mode, expression):
        for scale in (0.78, 1.0, 1.2):
            bigger = crop.resize(
                (round(crop.width * 3 * scale), crop.height * 3), Image.Resampling.LANCZOS
            )
            words = tess_words(api, ImageOps.expand(bigger, 17, 255), PAGE, mode)
            if words:
                token = join(words, "")
                m = re.fullmatch(expression, token.text)
                if m and token.confidence >= 70:
                    yield "".join(m.groups()), token.confidence

    votes = defaultdict(list)
    for slant in (0.19, 0.36, 0.55, 0.65, 0.70):
        p = patch.transform(
            (patch.width + round(patch.height * slant), patch.height),
            Image.Transform.AFFINE,
            (1, -slant, 0, 0, 1, 0),
            Image.Resampling.BICUBIC,
            fillcolor=255,
        )
        parts = _parts(p)
        if not parts:
            continue
        start, x, r, u = parts
        digits = dict(
            sorted(vote(p.crop((start - 1, 0, r + 1, p.height)), 13, r"([0-9])[.·-]?([0-9])"))
        )
        units = dict(sorted(vote(p.crop((x - 1, 0, u + 1, p.height)), 7, r"([0-9O])m")))
        if len(digits) > 1 or len({k.replace("O", "0") for k in units}) > 1:
            return
        if not digits or not units:
            continue
        number, conf = next(iter(digits.items()))
        if number[1] not in {k.replace("O", "0") for k in units}:
            return
        votes[number].append(min(conf, max(units.values())))
    if len(votes) == 1:
        number, scores = next(iter(votes.items()))
        if len(scores) >= 2 and max(scores) >= 79:
            return number, sorted(scores, reverse=True)[1]


def read(image, api, glyphs):
    from .dimensions import _candidate
    from .film_notes import _word
    from .recognition import _time_left, _TimeLimit

    for i, (rect, line) in enumerate(dict.fromkeys(_sites(image, glyphs))):
        if i >= 5:
            break
        if _time_left(api.started) < 1:
            raise _TimeLimit("Microfilm detail deferred")
        a, t, u, b = rect
        value = _read(api, image.crop((a - 4, t - 1, u + 2, b + 1)))
        if not value:
            continue
        digits, conf = value
        word = _word("·".join(digits) + "m", image, rect, conf)
        result = _candidate(
            "unassigned",
            "Raised decimal between dimension marks",
            word,
            ".".join(digits),
            "m",
            "value",
            "ocr",
        )
        if result:
            result["line_bbox"] = bbox(_word("", image, line, conf))
            result["context"] = (
                "Check the raised decimal point, metre unit and feature on the original."
            )
            yield result
