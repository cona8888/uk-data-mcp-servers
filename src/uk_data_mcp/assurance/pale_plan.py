"""Faint raster plans with numbered general notes and dimension chains.

Contrast is adjusted only for reading. Evidence positions use the original
orientation, and neither spacing nor a neighbouring value supplies a number.
"""

from __future__ import annotations

import re
from contextlib import closing

from ..bridge_check import linework as line
from ..bridge_check import notes
from .ruled_scans import bands, profile
from .title_block import Word

_SPAN = re.compile(r"(?:BRIDGE )?SPAN [1-9][0-9]?")
_INTEGER = re.compile(r"[1-9][0-9]{2,4}")


def _notes(image):
    """Find a full first-column note after its number, including any exception."""
    frame = (140, 48, 1460, min(350, image.height // 4))
    part = line.ink(image.crop(frame))
    for y, b in bands(profile(part), 6, 1):
        h = b - y
        if not 9 <= h <= 27 or y < 3 or b > part.height - 3:
            continue
        row = part.crop((0, y, part.width, b))
        groups = bands(profile(row, True), 12, h)
        for index, (x, r) in enumerate(groups[1:], 1):
            a, j = groups[index - 1]
            if not (
                a >= 4
                and j - a <= 1.3 * h
                and x - j > 1.1 * h
                and 13 * h <= r - x <= 70 * h
                and r < part.width - 2 * h
            ):
                continue
            # Another note must begin in its own column. Retain a
            # trailing qualification rather than isolating the unit.
            if index + 1 < len(groups) and groups[index + 1][0] - r < 1.5 * h:
                continue
            yield x + frame[0], y + frame[1], r + frame[0], b + frame[1]


def _unit(image, api):
    from .dimensions import unit_notes
    from .recognition import tess_words

    result = None
    for n, box in enumerate(_notes(image)):
        if n >= 5:
            return
        votes = [notes._reading(image, api, box, 34, 1)]
        if "DIMENSIONS" not in votes[0][0]:
            continue
        votes.extend(notes._reading(image, api, box, a, b) for a, b in ((43, 1.1), (35, 0.93)))
        if (
            result is not None
            or notes.classify(votes) != "mm"
            or len({s for s, _ in votes}) != 1
            or min(c for _, c in votes) < 80
        ):
            return
        result = dict(
            raw=votes[0][0],
            confidence=min(q for _, q in votes),
            bbox=line.page_box(image.size, box),
            unit="mm",
            method="ocr",
        )
    if not result:
        return
    # Include the rest of the top notes, the opposite column and the
    # title block. A conflicting dimension note prevents all readings.
    for rect in ((0, 0, 996, 178), (5, 786, 995, 976), (785, 172, 995, 786)):
        crop = image.crop(
            tuple(round(v * s / 1000) for v, s in zip(rect, image.size * 2, strict=True))
        )
        words = tess_words(api, crop, rect)
        if any(u["unit"] != "mm" for u in unit_notes(words, "ocr")):
            return
    return result


def _rows(view):
    """Collect arrow pairs across a broken rule. Require at least three per row."""
    rows = {}
    for y, a, b in line.strokes(view):
        if not 65 < y < view.height - 80:
            continue
        for _, x, r in line.arrows(view, y, a, b):
            if 86 <= r - x <= 1180:
                rows.setdefault(y, []).append((x, r))
                if len(rows) > 80 or len(rows[y]) > 48:
                    return
    for y, row in sorted(rows.items(), key=lambda kv: -sum(b - a for a, b in kv[1])):
        if 3 <= len(row) <= 28 and any(
            0 <= b[0] - a[1] < 22 and 0 <= c[0] - b[1] < 22
            for a, b, c in zip(row, row[1:], row[2:])
        ):
            yield y, row


def _label(view, api, y, centre, h):
    dx = round(3.15 * h)
    rect = (centre - dx, y + 4, centre + dx, y + round(1.75 * h))
    if rect[0] < 3 or rect[2] > view.width - 3:
        return
    votes = [notes._reading(view, api, rect, z, 1) for z in (36, 43)]
    name, quality = votes[0]
    if _SPAN.fullmatch(name) and votes[1][0] == name and min(quality, votes[1][1]) >= 82:
        return Word(name, *line.page_box(view.size, rect), min(quality, votes[1][1]))


def _read_chain(image, api, note, candidate):
    from .dimensions import MAX_PER_PAGE

    # Two contrast settings are used for locating small print. Never
    # change a recognised number if the crop has conflicting evidence.
    finished = []
    budget = 32
    for gain in (2.45, 2.0):
        view = image.point(lambda x: max(0, 255 - (255 - x) * gain))
        for y, row in _rows(view):
            group = []
            for a, b in row:
                if any(abs(y - v) < 5 and abs(x - (a + b) // 2) < 7 for x, v in finished):
                    continue
                box = line.caption(view, y, a, b)
                if not box:
                    continue
                budget -= 1
                if budget < 0:
                    return
                cx = (a + b) // 2
                finished.append((cx, y))
                reads = list(line.votes(view, box, api))
                number = line.agreed(reads)
                if (
                    not number
                    or not _INTEGER.fullmatch(number)
                    or not line.punctuation(view, box, number)
                ):
                    continue
                # Confirm the whole centre on a wider, less processed crop.
                x, t, r, z = box
                wider = (x - 3, t - 1, r + 3, z + 1)
                # No note-number stripping here. A leading token or a
                # qualifier would make this figure ambiguous.
                proof = _verify_number(image, api, wider)
                if not proof or proof[0] != number or proof[1] < 77:
                    continue
                fig = Word(
                    number, *line.page_box(view.size, box), min(proof[1], min(q for _, q in reads))
                )
                label = _label(view, api, y, cx, z - t) if b - a > 208 else None
                item = candidate(
                    "span" if label else "unassigned",
                    label.text.capitalize() if label else "Printed figure between arrows",
                    fig,
                    number,
                    "mm",
                    "sheet_note",
                    "ocr",
                    ref=label,
                    note=note,
                )
                if item:
                    item.update(
                        line_bbox=line.page_box(view.size, (a, y - 3, b, y + 4)),
                        contrast_adjusted=True,
                        context="Faint dimension line. Verify endpoints, unit note and any exceptions.",
                    )
                    group.append(item)
            if len(group) >= 2:
                yield from group[:MAX_PER_PAGE]


def _verify_number(image, api, box):
    from PIL import Image, ImageOps

    from .recognition import PAGE, tess_words

    x, t, r, b = box
    crop = image.crop((x - 3, t - 2, r + 3, b + 2))
    patch = crop.resize((round(crop.width * 43 * 1.08 / crop.height), 43), Image.Resampling.LANCZOS)
    words = tess_words(api, ImageOps.expand(patch, 14, 255), PAGE, 7)
    if len(words) == 1:
        return words[0].text, words[0].confidence


def read(source, w, h, api, candidate):
    """A single bitmap with the same orientation as its landscape page."""
    from .dimensions import MAX_PER_PAGE

    wide, high = source.get_size()
    if not (
        1600 <= w <= 3500
        and 1100 <= h < w
        and 590 < high < wide < 100000
        and 1.23 < w / h < 1.65
        and abs(w / h - wide / high) < 0.03
    ):
        return
    with closing(
        source.render(scale=2400 / wide, grayscale=True, may_draw_forms=False, draw_annots=True)
    ) as bmp:
        image = bmp.to_pil().copy()
    note = _unit(image, api)
    if note:
        for n, figure in enumerate(_read_chain(image, api, note, candidate)):
            if n >= MAX_PER_PAGE:
                return
            yield figure
