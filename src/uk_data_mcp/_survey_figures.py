"""Locate numbers between slash ticks on quarter-turned report images.

The unit and the number must be printed on the same displayed illustration.
Tick positions establish which ink belongs together, never a measurement.
Results are separate archive leads with no component or drawing status.
"""

from __future__ import annotations

import math
import re

from PIL import Image, ImageFilter, ImageOps

from .assurance import recognition as ocr
from .assurance.ruled_scans import bands, profile
from .assurance.title_block import join, lines
from .bridge_check import linework


def _image(page):
    """Require one fully visible rectangular image, placed with no skew or reflection."""
    import pypdfium2 as pdf

    if page.get_rotation():
        return
    frames = []
    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        x, y, r, b = area = ocr.transform(obj.get_bounds(), page.get_bbox(), 0)
        if (r - x) * (b - y) < 250_000:
            continue
        w, h = obj.get_px_size()
        sx, u, v, sy, *_ = obj.get_matrix().get()
        if (
            obj.container is not None
            or sx
            or sy
            or u * v >= 0
            or not 0 < x < r < 1000
            or not 0 < y < b < 1000
            or not 750 <= h < w <= 2200
            or not 1.2 < w / h < 1.8
            or w * h > 3_200_000
            or not 0.97 <= -u * h / (v * w) <= 1.03
        ):
            return
        frames.append((area, obj.get_bounds(), (h, w), 270 if u > 0 else 90))
    if len(frames) == 1:
        return frames[0]


def _note(view, api):
    """Require the full, unqualified line twice in the title area."""
    readings = ((0.585, 0.765, 0.91, 2), (0.625, 0.798, 0.91, 3))
    if view.height < 1000:
        readings = ((0.610, 0.819, 0.885, 1.6), (0.600, 0.810, 0.873, 1.5))
    try:
        note = _read_note(view, api, readings)
        if note or view.height >= 1000:
            return note
        # A faint small title often breaks into words at the first sampling
        # grid. Re-read the full line. Both views must include its margins.
        return _read_note(view, api, ((0.67, 0.81, 0.884, 2), (0.7, 0.823, 0.879, 3.3)))
    except _ConflictingNote:
        return None


class _ConflictingNote(Exception):
    """A tighter crop cannot resolve competing units or a qualification."""


def _read_note(view, api, readings):
    checked = []
    for left, top, bottom, scale in readings:
        rect = (
            round(left * view.width),
            round(top * view.height),
            view.width,
            round(bottom * view.height),
        )
        patch = view.crop(rect)
        with patch.resize(
            (round(patch.width * scale), round(patch.height * scale)), Image.Resampling.LANCZOS
        ) as tile:
            if scale == 1.5:
                tile = tile.filter(ImageFilter.UnsharpMask(1, 125, 3))
            words = ocr.tess_words(api, tile, rect, 6)
        notes = []
        for row in lines(words):
            # An abraded crossbar in the heading is common. Keep the actual
            # instruction verbatim and never drop a qualification or exclusion.
            if len(row) == 7 and re.fullmatch(r"No(?:t|i|it)e:", row[0].text, re.I):
                row = row[1:]
            text = join(row)
            phrase = re.fullmatch(r"Not to Scale\. Dimensions in \(mm\)\.?", text.text, re.I)
            if not phrase and (
                re.search(r"\bdimensions\s+in\s+\(?(?:m|cm|in|ft)\b", text.text, re.I)
                or re.search(r"\b(?:except|unless|excluding|only)\b", text.text, re.I)
                or re.search(r"Not to Scale\. Dimensions in \(mm\)", text.text, re.I)
                or re.fullmatch(r"Scale\. Dimensions in \(mm\)\.?", text.text, re.I)
            ):
                raise _ConflictingNote
            if (
                phrase
                and text.confidence >= 76
                and min(w.confidence for w in row[-3:]) >= 88
                and text.left > rect[0] + 6
                and text.right < rect[2] - 3
                and 8 <= text.height <= 30
            ):
                notes.append(text)
        if len(notes) > 1:
            raise _ConflictingNote
        if not notes:
            return
        checked.append(notes[0])
    a, b = checked
    if a.text == b.text and abs(a.cx - b.cx) + abs(a.cy - b.cy) < 3:
        return a
    raise _ConflictingNote


def _tick(pixels, x, y, h, direction=1):
    """A rising diagonal crosses a rule at a witness towards the detail."""

    def ink(a, t):
        return min(pixels[a - 1, t], pixels[a, t], pixels[a + 1, t]) < 164

    if not all(ink(x, y + direction * i) for i in range(2, int(h * 0.35) + 1)):
        return False
    reach = max(3, round(h * 0.24))
    if any(ink(x - i, y - i) for i in range(3, reach + 1)):
        return False
    return any(
        all(ink(x + i, y + c - i) and ink(x - i, y + c + i) for i in range(2, reach + 1))
        for c in (-1, 0, 1)
    )


def _pairs(img, h, direction=1):
    pixels = img.load()
    data = img.point(lambda v: 255 if v < 159 else 0).tobytes()
    work = 0
    for index, m in enumerate(re.finditer(rb"\xff{30,}", data)):
        if index >= 4800:
            raise ocr._DenseArea("Too many strokes")
        y, x = divmod(m.start(), img.width)
        r = x + m.end() - m.start()
        if not (
            0.08 * img.height < y < 0.85 * img.height
            and 1.7 * h <= r - x < img.width * 0.85
            and 24 < x < r < img.width - 24
        ):
            continue
        if data[m.start() - img.width : m.end() - img.width].count(255) > 0.50 * (r - x):
            continue
        work += r - x
        if work > 48_000:
            raise ocr._DenseArea("Too much linework")
        spots = []
        for a in range(x - 2, r + 3):
            if _tick(pixels, a, y, h, direction) or (
                h < 16 and _tick(pixels, a, y - direction, h, direction)
            ):
                if spots and a - spots[-1][-1] <= 2:
                    spots[-1].append(a)
                else:
                    spots.append([a])
        if len(spots) > 30 or any(len(c) > 5 for c in spots):
            continue
        ticks = [round(sum(c) / len(c)) for c in spots]
        for a, b in zip(ticks, ticks[1:], strict=False):
            if 1.55 * h < b - a < 33 * h:
                yield y, a, b


def _label(im, y, a, b, h):
    """Keep one complete, centred label, including low ink such as decimal points."""
    centre = (a + b) / 2
    top, bottom = y - round(h * 1.55), y - round(0.12 * h)
    patch = im.crop((a + 1, top, b - 1, bottom)).point(lambda v: 255 if v < 155 else 0)
    # Exclude a witness that continues out of the crop at the rule itself.
    # Keep short strokes, including punctuation and prefixes.
    cols = bands(profile(patch, True), 8, round(0.31 * h if h < 16 else 0.46 * h))
    cols = [
        (i, j)
        for i, j in cols
        if not (
            (i == 0 or j == patch.width)
            and j - i <= 0.25 * h
            and patch.crop((i, 0, j, patch.height)).getbbox()[1::2] == (0, patch.height)
        )
    ]
    found = []
    for i, j in cols:
        if abs(a + 1 + (i + j) * 0.5 - centre) > 0.37 * h:
            continue
        if not (1 < i < j < patch.width - 1 and h * 0.78 < j - i < h * 3.3):
            continue
        if any(i - h * 0.51 < right <= i or j <= left < j + h * 0.51 for left, right in cols):
            continue
        _, t, _, z = patch.crop((i, 0, j, patch.height)).getbbox()
        if t and 0.66 * h < z - t < h * 1.16:
            found.append((a + 1 + i, top + t, a + 1 + j, top + z))
    return found[0] if len(found) == 1 else None


def _number(im, box, api):
    token = linework.agreed(linework.votes(im, box, api))
    if not token or not re.fullmatch("[1-9][0-9]{2,3}", token):
        return
    if not linework.punctuation(im, box, token):
        return
    for limit in (126, 156):
        mask = im.crop(box).point(lambda z: 255 if z < limit else 0)
        pieces = bands(profile(mask, True), 4)
        if len(pieces) != len(token):
            return
        for i, j in pieces:
            _, t, _, b = mask.crop((i, 0, j, mask.height)).getbbox()
            if b - t < 0.7 * mask.height:
                return
    return token


def _row_below(view, y, a, b, h):
    """Read a short row immediately below a pair of ticks on a reduced drawing."""
    if h >= 16 or not 2 * h <= b - a < 6 * h:
        return
    # A descending slash can touch the top of the last digit. Find intact,
    # separated strokes. Never fill gaps, erase a witness or change the
    # source used to read the number. Keep short strokes between digits.
    for shift, level in ((2, 144), (3, 121), (3, 146), (2, 118), (4, 124)):
        t = y + shift
        mask = view.crop((a + 1, t, b - 1, y + int(1.56 * h))).point(
            lambda c, limit=level: 255 if c < limit else 0
        )
        n = mask.width
        chars = []
        for i, j in bands(profile(mask, True), 4):
            _, top, _, bottom = mask.crop((i, 0, j, mask.height)).getbbox()
            if (j <= 0.42 * h or i >= n - 0.42 * h) and bottom < 0.31 * h:
                continue
            if i >= n - 2 or j <= 2:
                continue
            chars.append((i, j, top, bottom))
        if not 3 <= len(chars) <= 4:
            continue
        if any(
            z > 0.33 * h or not 0.70 * h <= q - z <= 1.21 * h or not 0.18 * h <= j - i <= 0.91 * h
            for i, j, z, q in chars
        ):
            continue
        if any(
            right[0] - left[1] > 0.535 * h for left, right in zip(chars, chars[1:], strict=False)
        ):
            continue
        u, v = chars[0][0], chars[-1][1]
        end = max(c[3] for c in chars)
        if abs(u + v - n) <= 0.46 * h and end < mask.height:
            return a + 1 + u, t + min(c[2] for c in chars), a + 1 + v, t + end


def _confirm(view, box, api, token):
    """Compare the original three reads to three tight, unaltered digit crops.

    A witness near the first digit can make a 1 look like a 4 at every
    scale when the surrounding tick is in the image.
    """
    with view.crop(box) as digits:
        for height, ratio, mode in ((42, 1, 7), (47, 1.08, 8), (56, 0.95, 6)):
            size = round(digits.width * height * ratio / digits.height), height
            with digits.resize(size, Image.Resampling.LANCZOS) as tile:
                words = ocr.tess_words(api, ImageOps.expand(tile, 16, 255), ocr.PAGE, mode)
            if len(words) != 1 or words[0].text != token or words[0].confidence < 85:
                return False
    return True


def _map(area, view, rect, turn):
    """Return original sheet coordinates, in thousandths of the displayed page."""
    x, y, r, b = area
    a, t, u, z = rect
    if turn == 90:
        a, t, u, z = view.width - u, view.height - z, view.width - a, view.height - t
    return [
        math.floor(x + (r - x) * t / view.height),
        math.floor(b - (b - y) * u / view.width),
        math.ceil(x + (r - x) * z / view.height),
        math.ceil(b - (b - y) * a / view.width),
    ]


def _regions(view, h):
    for direction in (1, -1):
        work = view if direction == 1 else view.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        for y, a, b in _pairs(view, h, direction):
            z = y if direction == 1 else view.height - y - 1
            box = _label(work, z, a, b, h)
            if not box and b - a < 3.3 * h:
                # Digits in a tight chain can touch the tick endpoints.
                # Check for the entire label with a little extra space.
                box = _label(work, z, a - 2, b + 2, h)
            if not box:
                continue
            if direction < 0:
                x, t, r, bottom = box
                box = x, view.height - bottom, r, view.height - t
            yield box, (a - 2, min(box[1] - 3, y - h // 2), b + 2, max(y + h // 2, box[3] + 3))


def _candidates(view, h):
    for box, line in _regions(view, h):
        # A label below the line is close to the diagonal at the right.
        yield box, line, h < 16 and box[1] - line[1] >= h // 2
    if h < 16:
        for y, a, b in _pairs(view, h, -1):
            if box := _row_below(view, y, a, b, h):
                yield box, (a - 2, y - h // 2, b + 2, box[3] + 3), True


def _figures(view, api, area, turn, issues):
    h = round(view.height * 0.0147)
    checks = 0
    found = {}
    seen = set()
    for box, line, close in _candidates(view, h):
        if box in seen:
            continue
        seen.add(box)
        if checks >= 24:
            issues.append("inset_search_limit")
            break
        checks += 1
        if token := _number(view, box, api):
            if close and not _confirm(view, box, api, token):
                continue
            centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            key = next(
                (p for p in found if abs(p[0] - centre[0]) + abs(p[1] - centre[1]) < h), centre
            )
            if key in found:
                if found[key] and found[key]["source_text"] != token:
                    found[key] = None
                    issues.append("inset_conflict")
                continue
            found[key] = {
                "source_text": token,
                "page": 1,
                "rotate_ccw": turn,
                "bbox": _map(area, view, box, turn),
                "line_bbox": _map(area, view, line, turn),
            }
    return [v for v in found.values() if v]


def inspect(page, reader, result, render):
    """Called only after the whole page has passed the raster budget check."""
    if not (frame := _image(page)):
        return
    area, bounds, size, turn = frame
    img = render(page, bounds, size)
    if img is None:
        return
    rotate = Image.Transpose.ROTATE_270 if turn == 270 else Image.Transpose.ROTATE_90
    with img, img.transpose(rotate) as view:
        api = reader.engine()
        if not (note := _note(view, api)):
            return
        rect = (note.left, note.top, note.right, note.bottom)
        result["inset"] = {
            "page": 1,
            "bbox": [round(n) for n in area],
            "source_pixels": list(size[::-1]),
        }
        result["figure_note"] = {
            "page": 1,
            "rotate_ccw": turn,
            "unit": "mm",
            "source_text": note.text,
            "bbox": _map(area, view, rect, turn),
        }
        result["figure_leads"] = _figures(view, api, area, turn, result["issues"])
