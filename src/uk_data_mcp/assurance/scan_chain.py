"""Check a series of printed dimensions above neighbouring dimension arrows.

Only a corroborated note in the ruled notes column supplies the unit. Do
not infer other units, fill holes in a series or scale any distances.
"""

from __future__ import annotations

import re
from contextlib import closing

from PIL import Image, ImageFilter, ImageOps

from .ruled_scans import bands, profile
from .title_block import Word, join

_NOTE = re.compile(
    r"(?:ALL )?DIMENSIONS (?:ARE )?IN (MILLIMETRES|MILLIMETERS|MM)"
    r"(?: UNLESS (?:OTHERWISE (?:NOTED|STATED|SHOWN)|(?:NOTED|STATED|SHOWN) OTHERWISE))?\.?"
)
_NUM = re.compile(r"[1-9]\d{2,4}")


def _rows(strip):
    """Find numbered notes, excluding their number and retaining continuation lines."""
    lines = []
    for y, b in bands(profile(strip), 4, 1):
        if not 8 <= b - y <= 26:
            continue
        parts = bands(profile(strip.crop((0, y, strip.width, b)), True), 10, 9)
        if not parts or parts[-1][1] > strip.width - 2:
            continue
        x = parts[0][0]
        numbered = (
            len(parts) > 1 and x < 25 and parts[0][1] - x < 22 and parts[1][0] - parts[0][1] > 12
        )
        if numbered:
            x = parts[1][0]
        if x < 3 or parts[-1][1] - x < 48:
            continue
        lines.append((x, y, parts[-1][1], b, numbered))
        if len(lines) >= 9:
            break
    return lines


def _phrase(image, box, api, factor, height):
    from .recognition import PAGE, tess_words

    x, t, r, b = box
    patch = image.crop((x - 3, t - 3, r + 3, b + 3))
    patch = patch.resize(
        (min(2200, round(patch.width * factor * height / patch.height)), height),
        Image.Resampling.BICUBIC,
    )
    if b - t <= 11:
        patch = patch.filter(ImageFilter.GaussianBlur(1.1))
    words = tess_words(api, ImageOps.expand(patch, 10, 255), PAGE, 7)
    return " ".join(w.text.upper() for w in words), min((w.confidence for w in words), default=0)


def _note(image, api, frame):
    """Match the complete sentence. A truncated 'unless' clause cannot establish units."""
    from ..bridge_check.linework import ink, page_box

    left, top, right, bottom = frame
    panel = image.crop((left, top, right, bottom))
    rows = _rows(ink(panel))
    note = None
    for index, (x, y, r, b, numbered) in enumerate(rows[:6]):
        if not numbered or r - x < 110:
            continue
        readings = []
        end = b
        for f, h in ((1.2, 39), (1.12, 36), (1, 37)):
            msg, q = _phrase(panel, (x, y, r, b), api, f, h)
            if not re.search(r"\b(?:DIMENSIONS|MILLIMETRES|MILLIMETERS)\b", msg):
                if not readings:
                    break
                continue
            if re.search(
                r" UNLESS(?: (?:OTHERWISE|STATED|NOTED|SHOWN))?$", msg
            ) and index + 1 < len(rows):
                a, t, u, z, n = rows[index + 1]
                if not n and abs(a - x) <= 5 and 0 < t - b < b - y:
                    more, quality = _phrase(panel, (a, t, u, z), api, f, h)
                    msg += " " + more
                    q = min(q, quality)
                    end = z
            if _NOTE.fullmatch(msg) and q >= 80:
                readings.append((msg, q))
            elif (
                re.search(r"\bDIMENSIONS (?:ARE )?IN (?!MM\b|MILLIMET(?:RES|ERS)\b)", msg)
                and q >= 70
            ):
                return
        if (
            len(readings) >= 2
            and len({v[0] for v in readings}) == 1
            and max(q for _, q in readings) >= 86
        ):
            if note is not None:
                # Two instructions can have different scopes. A reader
                # must check both, even if they use the same unit.
                return
            note = dict(
                unit="mm",
                raw=readings[0][0],
                method="ocr",
                confidence=min(q for _, q in readings),
                bbox=page_box(image.size, (left + x, top + y, left + r, top + end)),
            )
        elif readings:
            return
    return note


def _frame(top):
    """The small patch contains only the top fifth of a 4200 pixel working copy."""
    from ..bridge_check.linework import ink

    start = 3276
    strip = ink(top.crop((start, 25, 4183, 162)))
    xs = [a + start for a, b in bands(profile(strip, True), 61, 2) if b - a <= 9]
    if not 2 <= len(xs) <= 12:
        return
    choices = [(x, r) for r in xs if r >= 4032 for x in xs if 460 <= r - x <= 780]
    if len(choices) != 1:
        return
    x, r = choices[0]
    rows = bands(profile(ink(top.crop((x, 0, r, 146)))), 210, 1)
    if not any(12 < a < 104 and b - a < 9 for a, b in rows):
        return
    return x + 5, 0, r - 5, min(top.height, 335)


def _tilt(image):
    """A scanned detail may be tilted within an upright CAD frame."""
    from ..bridge_check.linework import ink

    mask = ink(image.resize((1500, 1060)))

    def score(degrees):
        test = mask.rotate(degrees, resample=Image.Resampling.BILINEAR)
        return sum(v * v for v in profile(test))

    base = score(0)
    peak, turn = max((score(i), i) for i in (-0.8, -0.5, -0.3, 0.3, 0.5, 0.8))
    return turn if peak > 1.045 * base else 0


def _strips(image):
    from ..bridge_check.linework import arrows, strokes

    rows = {}
    for y, x, r in strokes(image):
        if not 60 < y < image.height - 65 or r - x < 380:
            continue
        for _, lo, hi in arrows(image, y, x, r):
            if 128 <= hi - lo <= 1350:
                rows.setdefault(y, []).append((lo, hi))
                if len(rows) > 120:
                    return
    for y, row in rows.items():
        if not 3 <= len(row) <= 25 or not any(
            0 <= b[0] - a[1] < 24 and 0 <= c[0] - b[1] < 24
            for a, b, c in zip(row, row[1:], row[2:])
        ):
            continue
        yield y, row


def _centred(ink, y, x, half, *, small=False):
    up = 20 if small else 30
    top = y - up
    roi = ink.crop((x - half, top, x + half, y - 1))
    runs = [(a, b) for a, b in bands(profile(roi), 9) if b - a >= 6]
    if len(runs) != 1:
        return
    a, b = runs[0]
    h = b - a
    if not (7 <= h <= 23 and 1 < up - b < 1.07 * h and a > 1):
        return
    groups = bands(profile(roi.crop((0, a, roi.width, b)), True), 11, max(5, round(h * 0.43)))
    # A thin perpendicular leader crossing the complete band is not
    # part of the text. Retain short strokes, punctuation and signs.
    groups = [
        (u, v)
        for u, v in groups
        if v - u > 2 or max(profile(roi.crop((u, 0, v, roi.height)), True)) < 224
    ]
    selected = [
        (s, t)
        for s, t in groups
        if abs((s + t) / 2 - half) < 0.52 * h and h * 1.45 < t - s < 5.45 * h
    ]
    if len(selected) != 1:
        return
    s, t = selected[0]
    if (
        s < 6
        or t > 2 * half - 6
        or any((u, v) != (s, t) and max(s - v, u - t) < 1.35 * h for u, v in groups)
    ):
        return
    return x - half + s, top + a, x - half + t, top + b


def _span(image, api, y, cx, height):
    from ..bridge_check.linework import page_box
    from .recognition import PAGE, tess_words

    half = round(4.22 * height)
    rect = (cx - half, y + 4, cx + half, y + round(1.93 * height))
    if rect[1] >= rect[3]:
        return
    crop = image.crop(rect)
    reads = []
    for scale in (1.8, 2.2):
        patch = crop.resize((round(crop.width * scale * 1.15), round(crop.height * scale)))
        words = tess_words(api, ImageOps.expand(patch, 10, 255), PAGE, 7)
        text = join(words) if words else None
        if (
            not text
            or text.confidence < 85
            or not re.fullmatch(r"BRIDGE SPAN [1-9]\d?", text.text.upper())
        ):
            return
        reads.append(text.text.upper())
    if reads[0] == reads[1]:
        return reads[0], page_box(image.size, rect)


def _annotate(image, api, note, turn, candidate):
    from ..bridge_check import linework as line
    from .recognition import _original

    if turn:
        view = image.rotate(turn, resample=Image.Resampling.BILINEAR, fillcolor=255)
    else:
        view = image
    ink = line.ink(view)
    budget = 18
    for y, chain in _strips(view):
        group = []
        for a, b in chain:
            cx = (a + b + 1) // 2
            box = _centred(ink, y, cx, min(71, (b - a) // 2 - 4))
            if not box:
                continue
            budget -= 1
            if budget < 0:
                return
            reads = list(line.votes(view, box, api))
            raw = line.agreed(reads)
            if not raw or not _NUM.fullmatch(raw) or not line.punctuation(view, box, raw):
                continue
            fig = Word(raw, *line.page_box(view.size, box), min(q for _, q in reads))
            caption = None
            if b - a > 340 and int(raw) >= 1000:
                caption = _span(view, api, y, cx, box[3] - box[1])
            kind, title = (
                ("span", caption[0].capitalize())
                if caption
                else ("unassigned", "Printed chain dimension")
            )
            item = candidate(kind, title, fig, raw, "mm", "sheet_note", "ocr", note=note)
            if not item:
                continue
            item["line_bbox"] = line.page_box(view.size, (a, y - 3, b, y + 4))
            item["context"] = (
                "Figure above paired arrows. Confirm limits, unit note and issue on the original."
            )
            if caption:
                item["label_bbox"] = caption[1]
            if turn:
                # The unit note was read on the original frame.
                item.pop("unit_note")
                _original(item, view.size, turn)
                item["unit_note"] = note
            group.append(item)
        if len(group) >= 2:
            yield from group


def read(source, words, api, candidate, disputes):
    """Outlined plans with sparse embedded type or a scan under a ruled frame."""
    import pypdfium2 as pdf

    from .recognition import region

    if len(words) > 12 or any(re.search(r"\d|DIMENSIONS?", w.text, re.I) for w in words):
        return
    raster = isinstance(source, Image.Image)
    w, h = source.size if raster else source.get_size()
    if not (h > 900 and 1.3 < w / h < 1.55):
        return
    if raster:
        if not (w >= 3500 and source.mode in ("L", "1") and source.getextrema() == (0, 255)):
            return
    elif not 1000 <= pdf.raw.FPDFPage_CountObjects(source) <= 80000:
        return
    top = region(source, (0, 0, 1000, 140), 4200)
    frame = _frame(top)
    if not frame or not (note := _note(top, api, frame)):
        return
    # The top patch is only part of the sheet.
    note["bbox"] = [round(z * 0.14) if i % 2 else z for i, z in enumerate(note["bbox"])]
    if raster:
        image = source.convert("L").resize((4200, round(h * 4200 / w)))
    else:
        with closing(
            source.render(scale=4200 / w, grayscale=True, may_draw_forms=False, draw_annots=True)
        ) as bmp:
            image = bmp.to_pil().copy()
    # Check the remainder for competing units, including levels in metres.
    from .dimensions import unit_notes
    from .recognition import tess_words

    for rect in ((0, 0, 310, 180), (0, 795, 545, 970), (525, 785, 990, 960)):
        thumb = image.crop(
            tuple(round(a * d / 1000) for a, d in zip(rect, image.size * 2, strict=True))
        )
        found = unit_notes(tess_words(api, thumb, rect), "ocr")
        if any(n["unit"] != "mm" for n in found):
            return
    turn = _tilt(image)
    yield from _annotate(image, api, note, turn, candidate)
    if raster and not turn and not sum(image.histogram()[1:255]):
        from .small_chain import read as read_small

        yield from read_small(image, api, note, candidate, disputes)
