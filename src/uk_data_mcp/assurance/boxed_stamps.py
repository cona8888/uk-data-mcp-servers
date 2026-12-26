"""Recognise short, separately framed record marks, including pale or tilted boxes."""

from __future__ import annotations

import re
from collections import defaultdict
from itertools import islice

from PIL import Image, ImageOps

from .title_block import lines

_RUN = re.compile(rb"\0{58,}")
_RECORD = re.compile(
    r"(?:CERTIFIEDAS(?:BUILT|CONSTRUCTED)(?:DRAWING)?|AS(?:BUILT|CONSTRUCTED)(?:DRAWING|RECORD))"
)
_DATED = re.compile(r"ASBUILTCOMMISS[IT]ONEDON[0-9]{6,8}")


def _frames(image, *, small=False):
    """Pair horizontal rules by endpoint, then require both closing sides.

    Cap work on dense tables. Never OCR sub-rectangles of a table by
    fitting a box around the words we hope to recognise.
    """
    ink = image.point([0] * 239 + [255] * 17)
    width = image.width
    rules = defaultdict(list)
    for run in islice(_RUN.finditer(ink.tobytes()), 1200):
        y, x = divmod(run.start(), width)
        r = x + len(run[0])
        if x < 2 or r >= width - 2 or r - x > (202 if small else 404):
            continue
        if not small and r - x < 80:
            continue
        key = (x // 8, r // 8)
        rules[key].append((y, x, r))
    groups = []
    for (u, v), seq in rules.items():
        # Endpoints can land either side of a bin boundary.
        near = sorted(
            t
            for a in range(u - 1, u + 2)
            for b in range(v - 1, v + 2)
            for t in rules.get((a, b), ())
        )
        for t, x, r in seq:
            if any(
                abs(x - edge) <= 3 and abs(r - k) <= 3 and t - 2 <= y < t for y, edge, k in near
            ):
                continue
            choices = [
                (y, edge, k)
                for y, edge, k in near
                if abs(x - edge) <= 4
                and abs(r - k) <= 4
                and (10 if small else 20) <= y - t <= (r - x) / 2
                and (r - x) <= 4.8 * (y - t)
            ]
            if not choices:
                continue
            bottom, left, right = choices[-1]
            b = bottom + 1
            x, r = round((x + left) / 2), round((r + right) / 2)
            clip = ink.crop((x - 2, t + 2, r + 2, b - 2))
            cols = clip.resize((clip.width, 1), Image.Resampling.BOX).tobytes()
            if max(min(cols[:6]), min(cols[-6:])) > 50:
                continue
            pad = max(2, round(0.08 * (b - t)))
            centre = ink.crop((x + pad, t + pad, r - pad, b - pad))
            rows = centre.resize((1, centre.height), Image.Resampling.BOX).tobytes()
            if (
                min(rows) < 20
                or not 0.045 < centre.histogram()[0] / (centre.width * centre.height) < 0.58
            ):
                continue
            thickness = sum(
                1
                for y, edge, k in near
                if min(abs(y - bottom), abs(y - t)) <= 6 and abs(edge - x) <= 3 and abs(k - r) <= 3
            )
            groups.append((thickness, (x, t, r, b)))
            if len(groups) >= 48:
                break
        if len(groups) >= 48:
            break
    return sorted(groups, reverse=True)[:4]


def _samples(image, tilted):
    for _, box in _frames(image):
        yield image, box, 0
    if not tilted:
        return
    # Find likely angles on a reduced copy. Only the strongest two
    # directions can trigger a full resolution pass.
    mini = image.resize(tuple(v // 2 for v in image.size), Image.Resampling.BOX)
    if sum(mini.histogram()[:190]) < mini.width * mini.height * 0.0005:
        # A thin grey rule may have no full-strength pixel after reducing
        # the page. Enhance only the angle search on very faint paper.
        mini = mini.point([0] * 244 + [255] * 12)
    angles = []
    for degrees in range(6, 46, 3):
        for angle in (-degrees, degrees):
            frames = _frames(mini.rotate(angle, fillcolor=255), small=True)
            if frames and frames[0][0] >= 3:
                angles.append((frames[0][0], angle))
    for _, angle in sorted(angles, reverse=True)[:2]:
        level = image.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=255)
        for _, box in _frames(level)[:2]:
            yield level, box, angle


def _read(words):
    # Require an entire positive statement. Leave negations, unselected
    # choices, instructions and any other extra words for a human.
    if any(
        w.text in {"□", "☐", "☑", "☒", "○", "[", "]", "[]"}
        or (
            w.token in {"AS", "BUILT", "CONSTRUCTED", "ASBUILT", "ASCONSTRUCTED"}
            and not re.fullmatch(r"[A-Za-z]+(?:[-‐‑–][A-Za-z]+)?[’']?", w.text)
        )
        for w in words
    ):
        return None
    parts = [w for row in lines(words) for w in row if w.token]
    if phrase := _issue_statement(words):
        return phrase
    text = "".join(w.token for w in parts)
    if not (_RECORD.fullmatch(text) or _DATED.fullmatch(text)):
        return None
    phrase = []
    for w in parts:
        if w.token == "CERTIFIED":
            continue
        phrase.append(w)
        if "".join(v.token for v in phrase) in ("ASBUILT", "ASCONSTRUCTED"):
            break
    else:
        return None
    if len(phrase) > 2 or any(
        abs(v.cy - phrase[0].cy) > phrase[0].height * 0.6 for v in phrase[1:]
    ):
        return None
    return " ".join(w.text for w in phrase), min(w.confidence for w in phrase)


def _issue_statement(words):
    """Require a whole issue statement inside a closed box, including its purpose."""
    if len(words) not in (5, 9):
        return
    rows = lines(words)
    # An extra qualifier, option, missing line or stray mark makes the box ambiguous.
    if len(rows) not in (2, 3) or len(rows[0]) != 2 or len(rows[1]) != 3:
        return
    heading, purpose = rows[:2]
    if [w.text.upper() for w in heading + purpose] != ["DRAWING", "ISSUED", "FOR", "AS", "BUILT"]:
        return
    if len(rows) == 3 and not re.fullmatch(
        r"DATE: [0-3]?\d(?:ST|ND|RD|TH)? (?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|"
        r"AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER) (?:19|20)\d\d",
        " ".join(w.text.upper() for w in rows[2]),
    ):
        return
    h = purpose[0].height
    if (
        h <= 0
        or abs(heading[0].left - purpose[0].left) > 1.5 * h
        or not 0.7 * h < purpose[0].cy - heading[0].cy < 2.3 * h
        or not all(0.55 * h < w.height < 1.6 * h for w in heading + purpose)
        or not all(0 <= b.left - a.right < 2 * h for row in rows[:2] for a, b in zip(row, row[1:]))
        or not all(w.confidence is not None and w.confidence >= 85 for w in purpose)
        or not all(w.confidence is not None and w.confidence > 0 for w in heading)
    ):
        return
    return " ".join(w.text for w in purpose), min(w.confidence for w in purpose)


def read_frame(image, recognise, restore, *, tilted=False, pale=False):
    """Require two literal reads of the same mark. Return the outline as evidence."""
    for level, (x, t, r, b), angle in _samples(image, tilted):
        pad = round((b - t) * 0.076)
        patch = level.crop((x + pad, t + pad, r - pad, b - pad))
        patch = (
            patch.point(lambda q: max(0, (q - 223) * 8))
            if pale
            else ImageOps.autocontrast(patch, cutoff=2)
        )
        readings = []
        scales = (3, 5) if patch.height <= 32 else (3, 4) if patch.height < 70 else (2, 2.25)
        for scale in scales:
            sample = patch.resize(
                (round(patch.width * scale), round(patch.height * scale)), Image.Resampling.LANCZOS
            )
            words = recognise(ImageOps.expand(sample, 18, fill=255))
            result = _issue_statement(words) if pale else _read(words)
            if not result or result[1] < 70:
                break
            readings.append(result)
        if len(readings) != 2 or max(r[1] for r in readings) < 84:
            continue
        if len({re.sub("[^A-Z]", "", s.upper()) for s, _ in readings}) != 1:
            continue
        bbox = (
            1000 * x / image.width,
            1000 * t / image.height,
            1000 * r / image.width,
            1000 * b / image.height,
        )
        return {
            "key": "document_type",
            "value": "as-built",
            "label": "As-built issue statement"
            if readings[0][0].upper().startswith("FOR ")
            else "Framed as-built mark",
            "source_text": readings[0][0],
            "method": "ocr",
            "bbox": restore(bbox, image.size, angle),
            "confidence": min(score for _, score in readings),
            "separate_mark": True,
        }
    return None
