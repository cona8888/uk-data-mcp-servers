"""Read a footbridge section drawn in strokes on a mixed text/vector sheet.

Find a pair of ticked widths and a headroom arrow in paint order. Use only
ink for the captions and numbers. Reading a line length would need a known
scale and would still miss qualifiers such as existing or proposed.
"""

from __future__ import annotations

import re

from PIL import Image

from . import dimensions as dim
from .outline_evidence import _reads
from .outlined_runs import _paths
from .title_block import join


def _bounds(paths):
    return (
        min(v.left for v in paths),
        min(v.top for v in paths),
        max(v.right for v in paths),
        max(v.bottom for v in paths),
    )


def _across(paths):
    for n, line in enumerate(paths):
        if not (line.segments == 2 and 135 < line.width < 720 and 0 < line.height < 0.8):
            continue
        # Two ticks may precede or follow the lettering.
        group = []
        ticks = []
        for p in paths[n + 1 : n + 85]:
            if (
                p.segments == 8
                and 1 < p.width < 5
                and 2 < p.height < 7
                and abs(p.top + p.bottom - line.top - line.bottom) < 0.6
                and min(abs(p.left - line.left), abs(p.right - line.right)) < 0.5
            ):
                ticks.append(p)
            elif (
                2 <= p.segments <= 45
                and p.width < 6
                and line.left < p.left < p.right < line.right
                and line.top - 12 < p.top < p.bottom < line.top
            ):
                group.append(p)
            else:
                break
        if not (
            len(ticks) == 2
            and abs(ticks[0].left - ticks[1].left) > line.width - 6
            and 28 <= len(group) <= 79
        ):
            continue
        x, t, r, b = _bounds(group)
        if (
            4 < b - t < 10
            and 7 < (r - x) / (b - t) < 22
            and abs(x + r - line.left - line.right) < 0.32 * line.width
        ):
            y = (line.top + line.bottom) / 2
            yield ((x - 0.7, t, r + 0.7, b), (line.left, y, line.right, y))


def _down(paths):
    for n, line in enumerate(paths[:-9]):
        if not (line.segments == 2 and line.width < 0.8 and 48 < line.height < 210):
            continue
        a, b = sorted(paths[n + 1 : n + 3], key=lambda p: p.top)
        x = (line.left + line.right) / 2
        if not (
            all(
                v.segments == 4
                and 0.6 < v.width < 3
                and 2.5 < v.height < 9
                and abs(v.left + v.right - 2 * x) < 0.25
                for v in (a, b)
            )
            and abs(a.bottom - line.top) < 0.7
            and abs(b.top - line.bottom) < 0.7
            and abs(a.height - b.height) < 0.6
        ):
            continue
        digits = paths[n + 3 : n + 7]
        if not all(
            3 <= p.segments <= 38
            and 1 < p.height < 6
            and x - 9 < p.left < p.right < x - 0.6
            and 1 < p.width < 6
            for p in digits
        ):
            continue
        letters = []
        for p in paths[n + 7 : n + 52]:
            if not (
                2 <= p.segments <= 42
                and x + 0.1 < p.left < p.right < x + 9
                and line.top < p.top < p.bottom < line.bottom
                and p.height < 7
            ):
                break
            letters.append(p)
        if not 14 <= len(letters) <= 40:
            continue
        u, t, v, z = _bounds(digits)
        _, lo, r, hi = _bounds(letters)
        if abs(t + z - lo - hi) < 2 and abs(t + z - line.top - line.bottom) < 2:
            yield (
                (u - 0.6, t - 0.9, v + 0.55, z + 0.9),
                (x + 0.5, lo - 0.9, r + 0.65, hi + 0.9),
                (x, a.top, x, b.bottom),
            )


def _votes(page, api, box, pattern, vertical=False):
    from .recognition import _turned_box, region

    if min(box) < 0 or max(box) > 1000:
        return
    im = region(page, box, 11800)
    ink = im.point(lambda v: 255 if v < 130 else 0).getbbox()
    if not ink:
        return
    x, t, r, b = box
    sx, sy = (r - x) / im.width, (b - t) / im.height
    rect = (x + ink[0] * sx, t + ink[1] * sy, x + ink[2] * sx, t + ink[3] * sy)
    im = im.crop(ink)
    if vertical:
        im = im.transpose(Image.Transpose.ROTATE_270)
        rect = _turned_box(rect, 90)
    votes = []
    for words in _reads((im, rect), api):
        if not words:
            continue
        value = join(words)
        if value.confidence < 80 or words[-1].confidence < 85:
            continue
        if not re.fullmatch(pattern, value.text):
            continue
        if votes and votes[0][0].text != value.text:
            return
        votes.append((value, words[-1]))
        if len(votes) >= 3:
            break
    if len(votes) >= 2:
        return min(votes, key=lambda v: v[0].confidence)


def _record(kind, phrase, fig, line, note):
    item = dim._candidate(
        kind, phrase.text, fig, fig.text, "mm", "sheet_note", "ocr", note=note, ref=phrase
    )
    if item:
        item["line_bbox"] = [round(v) for v in line]
        item["context"] = (
            "Outlined footbridge section. Check the printed status, units and endpoints on the original."
        )
    return item


def read(page, words, note, engine):
    from .recognition import _turned_box

    if not (
        note and note["unit"] == "mm" and note["method"] == "layout" and 12 <= len(words) <= 500
    ):
        return []
    tokens = {v.token for v in words}
    if not (
        "FOOTBRIDGE" in tokens and ({"NORTH", "SOUTH"} <= tokens or {"EAST", "WEST"} <= tokens)
    ):
        return []
    paths = _paths(page, mixed_text=True)
    across = list(_across(paths))
    if len(across) != 2:
        return []
    api = engine()
    items = []
    for box, line in across:
        result = _votes(
            page, api, box, r"(?:EXISTING|PROPOSED) CARRIAGEWAY EXTENT [-–—] [1-9]\d{3,4}"
        )
        if not result:
            return []
        caption, fig = result
        if not re.fullmatch(r"[1-9]\d{3,4}", fig.text):
            return []
        item = _record("width", caption, fig, line, note)
        if not item:
            return []
        item["label"] = caption.text.split(" EXTENT")[0].capitalize() + " extent"
        items.append(item)
    if items[0]["label"] == items[1]["label"]:
        return []
    down = list(_down(paths))
    if len(down) == 1:
        box, caption, rule = down[0]
        if not all(line[0] < rule[0] < line[2] for _, line in across):
            return items
        minimum = _votes(page, api, caption, r"MINIMUM HEADROOM", True)
        value = _votes(page, api, box, r"[1-9]\d{3}", True)
        if minimum and value and (item := _record("clearance", minimum[0], value[1], rule, note)):
            for key in ("bbox", "label_bbox"):
                item[key] = _turned_box(item[key], 270)
            item.update(rotate_ccw=270, label="Minimum headroom")
            items.append(item)
    return items
