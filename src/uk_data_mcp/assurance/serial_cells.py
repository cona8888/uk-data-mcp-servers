"""Confirm a single-line scanned drawing number from its individually ruled fields.

Do not replace characters in whole-line OCR. Locate the printed hyphens and
read each non-empty component independently. A revision is a separate cell.
"""

from __future__ import annotations

import re
from collections import Counter

import numpy as np
from PIL import Image, ImageOps

from .title_block import Word, drawing_number, hit

_PATTERNS = (
    r"[A-Z]{2}\d{5,8}",
    r"[A-Z]{2,5}",
    r"[A-Z]{2,5}",
    r"[A-Z0-9_]{2,24}",
    r"DR",
    r"[A-Z]{1,3}",
    r"\d{4,7}",
)
_PREFIX = re.compile(r"[A-Z]{2}\d{5,8}-.+")


def _runs(mask):
    return np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2).tolist()


def _read(patch, api, height, mode=7):
    from .recognition import tess_words

    if patch.size == 0 or not patch.any():
        return "", 0
    j, i = np.nonzero(patch)
    tight = patch[j.min() : j.max() + 1, i.min() : i.max() + 1]
    img = Image.fromarray(np.where(tight, 0, 255).astype(np.uint8))
    width = round(img.width * height / img.height)
    if not 2 <= width <= 1300:
        return "", 0
    img = ImageOps.expand(img.resize((width, height), Image.Resampling.BICUBIC), 16, 255)
    cells = tess_words(api, img, (0, 0, 1000, 1000), mode)
    if not 1 <= len(cells) <= 3:
        return "", 0
    return "".join(w.text for w in sorted(cells, key=lambda w: w.left)), min(
        w.confidence for w in cells
    )


def _z_stroke(ink):
    """A Z needs two straight bars and one descending diagonal. Reject 2 and 7."""
    rows, cols = ink.shape
    if not 12 <= rows <= 70 or not 0.56 < cols / rows < 1.04:
        return False
    pad = max(2, round(rows * 0.17))
    if min(ink[:pad].sum(1).max(), ink[-pad:].sum(1).max()) < 0.78 * cols:
        return False
    centres = []
    for row in ink[pad:-pad]:
        runs = _runs(row)
        if len(runs) != 1 or runs[0][1] - runs[0][0] > cols * 0.38:
            return False
        centres.append((sum(runs[0]) / 2) / cols)
    return bool(
        centres[0] > 0.67
        and centres[-1] < 0.36
        and all(-0.04 <= a - b < 0.23 for a, b in zip(centres, centres[1:]))
        and max(
            abs(t - y) for t, y in zip(centres, np.linspace(centres[0], centres[-1], len(centres)))
        )
        < 0.105
    )


def _repeated_letter(patch, baseline):
    """Do not guess the count or position of an underscore within repeated Zs."""
    rows = patch[:baseline]
    spans = _runs(rows.any(axis=0))
    if not 2 <= len(spans) <= 22 or not all(_z_stroke(rows[:, start:r]) for start, r in spans):
        return
    if max(r - start for start, r in spans) - min(r - start for start, r in spans) > 2:
        return
    underscores = _runs(patch[baseline:].any(axis=0))
    marks = []
    for a, b in underscores:
        matches = [
            i
            for i, ((_, r), (start, _)) in enumerate(zip(spans, spans[1:]), 1)
            if 0.53 < (b - a) / baseline < 1.05 and abs(a - r) < 3 and abs(b - start) < 3
        ]
        if len(matches) != 1 or matches[0] in marks:
            return
        marks.extend(matches)
    if any(
        not (
            0.51 < (start - r) / baseline < 1.17 if i in marks else 0 <= start - r < 0.29 * baseline
        )
        for i, ((_, r), (start, _)) in enumerate(zip(spans, spans[1:]), 1)
    ):
        return
    return "".join(("_" if i in marks else "") + "Z" for i in range(len(spans)))


def _component(patch, baseline, idx, api):
    pattern = _PATTERNS[idx]
    if idx in {3, 5} and (value := _repeated_letter(patch, baseline)):
        # Only accept a closed shape test supported by another independently
        # printed component. Cross-check both runs after reading the row.
        if re.fullmatch(pattern, value):
            return value, None
    readings = [_read(patch, api, height) for height in ((50, 56) if idx == 3 else (33, 46))]
    if min(c for _, c in readings) < 75 or readings[0][0] != readings[1][0]:
        readings.append(_read(patch, api, 32, 8))
    votes = Counter(v for v, c in readings if c >= 65 and re.fullmatch(pattern, v))
    if len(votes) != 1:
        return
    ((value, count),) = votes.items()
    scores = [s for v, s in readings if v == value]
    if count >= 2 and max(scores) >= 75 and not any(v != value and s >= 80 for v, s in readings):
        return value, sorted(scores)[-2]


def _code(ink, api):
    """Six mid-height dashes. Underscores are ink below the body of the letters."""
    lines = [(a, b) for a, b in _runs(ink.any(axis=1)) if b - a > 6]
    if len(lines) != 1:
        return
    y, b = lines[0]
    h = b - y
    if not 12 <= h <= 65:
        return
    base = ink[y:b]
    groups = _runs(base.any(axis=0))
    if not 17 <= len(groups) <= 78:
        return
    dashes = []
    for i, j in groups:
        a = np.flatnonzero(base[:, i:j].any(axis=1))
        if 0.18 < (j - i) / h < 0.53 and 0.40 < a[0] / h < 0.8 and a[-1] - a[0] + 1 < h * 0.26:
            dashes.append((i, j))
    if len(dashes) != 6:
        return
    fields = []
    for idx, (left, right) in enumerate(
        zip([0] + [j for _, j in dashes], [i for i, _ in dashes] + [ink.shape[1]])
    ):
        part = _component(ink[y:, left:right], h, idx, api)
        if not part:
            return
        fields.append(part)
    values = [v for v, _ in fields]
    shapes = [i for i, (_, score) in enumerate(fields) if score is None]
    if shapes and (shapes != [3, 5] or "_" not in values[3] or len(values[5]) < 2):
        return
    code = "-".join(values)
    if not drawing_number(code):
        return
    return code, min(s for _, s in fields if s is not None), (groups[0][0], y, groups[-1][1], b)


def _walls(mask, left, right):
    spans = _runs(mask.all(axis=0))
    starts = [b for a, b in spans if b <= left]
    ends = [a for a, b in spans if a >= right]
    if starts and ends:
        return starts[-1], ends[0]


def _above_rule(stripe):
    rule = np.flatnonzero(stripe.mean(1) > 0.94)
    if not rule.size:
        return
    edge = rule[0]
    # At a slightly skewed table border a partial row of pixels can
    # precede the first solid rule. Require clear paper above it.
    while edge and edge >= rule[0] - 1 and stripe[edge - 1].any():
        edge -= 1
    if edge > 2 and not stripe[edge - 1].any():
        return stripe[:edge]


def _revision(source, api, words, code):
    headings = [
        w for w in words if w.token == "REVISION" and w.cx > code.cx and 3 < code.cy - w.cy < 120
    ]
    if len(headings) != 1:
        return
    head = headings[0]
    sx, sy = source.width / 1000, source.height / 1000
    t = round((head.bottom + 0.4) * sy)
    img = (
        np.asarray(source.crop((0, t, source.width, min(source.height, t + round(sy * 24))))) < 138
    )
    borders = _walls(img[: round(sy * 6)], head.left * sx, head.right * sx)
    if not borders or not 13 * sx < borders[1] - borders[0] < 59 * sx:
        return
    left, right = borders
    stripe = _above_rule(img[:, left:right])
    if stripe is None:
        return
    rows = _runs(stripe.any(1))
    if len(rows) != 1:
        return
    start, end = rows[0]
    if not 11 <= end - start <= 40:
        return
    line = stripe[start:end]
    chars = _runs(line.any(0))
    if len(chars) not in (1, 3):
        return
    parts, scores = [], []
    for idx, (a, b) in enumerate(chars):
        if not 0.21 < (b - a) / (end - start) < 1.09:
            return
        pattern = r"[A-Z]" if len(chars) == 3 and idx == 0 else r"\d"
        readings = [_read(line[:, a:b], api, s, 10) for s in (22, 30, 38)]
        votes = Counter(v for v, c in readings if c >= 70 and re.fullmatch(pattern, v))
        if len(votes) != 1:
            return
        ((value, count),) = votes.items()
        if count < 2 or any(v != value and c >= 82 for v, c in readings):
            return
        scores.append(sorted(c for v, c in readings if v == value)[-2])
        parts.append(value)
    value = "".join(parts)
    if len(parts) == 3 and not any(_read(line, api, s)[0] == value for s in (24, 29, 31, 45)):
        return
    rev = Word(
        value,
        (left + chars[0][0]) / sx,
        (t + start) / sy,
        (left + chars[-1][1]) / sx,
        (t + end) / sy,
        min(scores),
    )
    return hit("revision", rev, "Revision", "ocr")


def issue_below(source, api, words, mark):
    """Check a compact revision beneath an independently verified status panel."""
    headings = [
        w
        for w in words
        if w.token == "REVISION"
        and (w.confidence or 0) >= 85
        and 1 < w.cx - mark["bbox"][0] < 45
        and 10 < w.cy - mark["bbox"][3] < 61
    ]
    if len(headings) != 1:
        return
    head = headings[0]
    h = head.height
    if not 2 <= h <= 6 or not 3 < (head.right - head.left) / h < 5:
        return
    near = [
        w
        for w in words
        if abs(w.cx - head.cx) < (head.right - head.left) * 0.64
        and 0.2 * h < w.cy - head.bottom < 2.7 * h
    ]
    if len(near) != 1 or len(near[0].text) != 3 or abs(near[0].cx - head.cx) > h * 0.5:
        return
    sx, sy = source.width / 1000, source.height / 1000
    left, top, right, bottom = map(
        round,
        (
            (head.left - 3) * sx,
            (head.bottom + 0.65) * sy,
            (head.right + 3) * sx,
            (head.bottom + 2.63 * h) * sy,
        ),
    )
    if right > source.width or bottom > source.height:
        return
    patch = np.array(source.crop((left, top, right, bottom))) < 140
    rows, cols = _runs(patch.any(1)), _runs(patch.any(0))
    if len(rows) != 1 or len(cols) != 3 or not 0 < rows[0][0] < rows[0][1] < patch.shape[0]:
        return
    a, b = rows[0]
    if b - a < 11 or cols[0][0] == 0 or cols[-1][1] >= patch.shape[1]:
        return
    reads = [_read(patch, api, z) for z in (42, 64)]
    value = reads[0][0]
    if not re.fullmatch(r"[A-Z]\d{2}", value) or any(v != value or c < 80 for v, c in reads):
        return
    if re.fullmatch(r"[A-Z]\d{2}", near[0].text) and near[0].text != value:
        return
    for letter, (i, j) in zip(value, cols):
        pair = [_read(patch[:, i:j], api, z, 10) for z in (48, 56)]
        if any(v != letter or c < 76 for v, c in pair):
            return
        reads.extend(pair)
    w = Word(
        value,
        (left + cols[0][0]) / sx,
        (top + a) / sy,
        (left + cols[-1][1]) / sx,
        (top + b) / sy,
        min(c for _, c in reads),
    )
    return hit("revision", w, "Revision", "ocr")


def read(source, api, words, hits, issues):
    """A broad OCR line points to the cell. Disagreements require a reviewer."""
    if source.mode != "L" or min(source.size) < 1800 or len(words) > 196:
        return []
    titles = [
        w
        for w in words
        if w.token == "DRAWING"
        and w.cx > 765
        and w.cy > 893
        and any(
            z.token == "NUMBER" and 0 < z.left - w.right < 4 and abs(w.cy - z.cy) < 1.5
            for z in words
        )
    ]
    if len(titles) != 1:
        return []
    head = titles[0]
    candidates = [
        w
        for w in words
        if w.left > head.left - 2
        and 4 < w.cy - head.cy < 17
        and 4 < w.height < 13
        and w.text.count("-") == 6
        and _PREFIX.fullmatch(w.text)
    ]
    if len(candidates) != 1:
        return []
    fig = candidates[0]
    sx, sy = source.width / 1000, source.height / 1000
    t, b = round((fig.cy - fig.height * 0.36) * sy), round((fig.cy + fig.height * 0.36) * sy)
    boundaries = _walls(
        np.array(source.crop((0, t, source.width, b))) < 140, fig.left * sx, fig.right * sx
    )
    if not boundaries:
        return []
    left, right = boundaries
    if abs(left / sx - head.left) > 7 or not 90 < (right - left) / sx < 258:
        return []
    t = round((head.bottom + 0.4) * sy)
    patch = (
        np.array(source.crop((left, t, right, min(source.height, round((fig.bottom + 13) * sy)))))
        < 140
    )
    stripe = _above_rule(patch)
    if stripe is None:
        return []
    values = _code(stripe, api)
    if not values:
        return []
    code, confidence, (x, y, r, b) = values
    if (
        code.rsplit("-", 1)[1] != fig.text.rsplit("-", 1)[1]
        or code.split("-")[0] != fig.text.split("-")[0]
        or confidence < 66
    ):
        return []
    for w in words:
        if w.top > fig.bottom and w.cx > fig.cx and w.text.lower().endswith(".dwg"):
            ref = re.search(r"-(\d{4,7})\.dwg$", w.text, re.I)
            if not ref or ref[1] != code.rsplit("-", 1)[1]:
                issues.append("check_drawing_references")
                return []
    if any(h["key"] == "drawing_id" and h["value"] != code for h in hits):
        issues.append("check_ocr_conflict")
        issues.append("check_drawing_references")
        return []
    word = Word(code, (left + x) / sx, (t + y) / sy, (left + r) / sx, (t + b) / sy, confidence)
    results = [hit("drawing_id", word, "Drawing number (printed cells)", "ocr")]
    rev = _revision(source, api, words, word)
    if rev and any(q["key"] == "revision" and q["value"] != rev["value"] for q in hits):
        issues.append("check_ocr_revision")
    elif rev and not any(q["key"] == "revision" for q in hits):
        results.append(rev)
    return results
