"""Original-PDF check for twin carriageways on typical sections.

Use the formatted note only inside the complete labelled view. Positions
identify text pairs. Never calculate the width from the plotted section.
"""

from __future__ import annotations

import re

from . import _bridge_layout as layout
from . import _double_plot
from . import printed_dimensions as printed
from .assurance import dimensions, road_sections
from .assurance.recognition import transform
from .assurance.title_block import Word, join

_SECTION = re.compile(
    r"^TYPICAL (?:(?:CUT|EMBANKMENT|URBAN|RURAL|CROSS) )?SECTION \(NTS\)$", re.I | re.ASCII
)
_NOTE = re.compile(
    r"(?:\d{1,2}\. )?ALL DIMENSIONS ARE (?:IN )?METRES UNLESS OTHERWISE STATED\.?",
    re.I | re.ASCII,
)
_UNITS = re.compile(
    r"(?:MILLIMET(?:RE|ER)S?|CENTIMET(?:RE|ER)S?|MET(?:RE|ER)S?|"
    r"INCH(?:ES)?|FEET|FOOT|YARDS?|CM|MM|FT|DIMENSIONS?|DIMS)"
)
_DIRECTIONS = {"EASTBOUND": "WESTBOUND", "NORTHBOUND": "SOUTHBOUND"}
_DIRECTIONS.update({v: k for k, v in _DIRECTIONS.items()})


def _ruler(group, word, turn):
    """A vertical printer check outside the frame can have a different unit."""
    if turn not in (90, 270) or word.token != "MILLIMETRES":
        return False
    if min(word.cy, 1000 - word.cy) >= 26:
        return False
    row = sorted(
        (w for w in group if abs(w.cy - word.cy) < 0.65 * word.height),
        key=lambda w: w.left,
    )
    if [w.text.upper() for w in row] != ["0", "10", "MILLIMETRES", "100"]:
        return False
    zero, ten, _, hundred = row
    total = hundred.cx - zero.cx
    return total > 12 * word.height and 0.08 < (ten.cx - zero.cx) / total < 0.12


def _units(layer, rows):
    if layer.hidden or printed._note(layer) is False:
        return
    row = printed._single([r for r in rows if 7 <= len(r) <= 10 and _NOTE.fullmatch(join(r).text)])
    if not row:
        return
    note = join(row)
    if not 2 < note.height < 11 or not _clear(layer, note):
        return
    # Check *all* orientations for a competing instruction. The preceding
    # "use figured dimensions" and following levels notes have distinct meanings.
    allowed = list(row)
    for r in rows:
        if not 6 <= len(r) <= 18:
            continue
        line = join(r)
        if abs(line.left - note.left) > 0.8 * note.height or not _clear(layer, line):
            continue
        gap = (line.cy - note.cy) / note.height
        if (
            -1.8 < gap < -0.9
            and re.fullmatch(
                r"(?:\d{1,2}\. )?DO NOT SCALE FROM THIS DRAWING\. USE FIGURED DIMENSIONS ONLY\.?",
                line.text,
                re.I | re.ASCII,
            )
        ) or (
            0.9 < gap < 1.8
            and re.fullmatch(
                r"(?:\d{1,2}\. )?ALL LEVELS ARE IN METRES ABOVE ORDNANCE DATUM UNLESS OTHERWISE STATED\.?",
                line.text,
                re.I | re.ASCII,
            )
        ):
            allowed.extend(r)
    for turn, group in layer.words.items():
        for w in group:
            if not turn and w in allowed:
                continue
            if (
                _UNITS.fullmatch(w.token)
                or re.search(r"\d(?:MM|CM|FT)$", w.token)
                or re.search(r"DIMENSIONS?(?:ARE|IN|MM|METRES?)", w.token)
            ):
                if not _ruler(group, w, turn):
                    return
    return {
        "unit": "m",
        "raw": note.text,
        "bbox": dimensions.bbox(note),
        "confidence": None,
        "method": "layout",
    }


def _clear(layer, word):
    return not layer.translucent(word) and printed._clean(layer, word)


def _column(layer, words, caption, title, h, base):
    """Decline a column containing anything other than its label and figure."""
    label = join(caption)
    x = label.cx
    radius = max((label.right - label.left) / 2 + 0.28 * h, 1.45 * h)
    zone = Word(
        "", x - radius, min(label.top - 0.45 * h, base - 1.65 * h), x + radius, base + 4.55 * h
    )
    column = [
        w
        for w in words
        if w.right > zone.left
        and w.left < zone.right
        and w.top < zone.bottom
        and w.bottom > zone.top
    ]
    if len(column) != len(caption) + 1 or not all(w in column for w in caption):
        return
    fig = printed._single([w for w in column if w not in caption])
    if not fig or not _clear(layer, zone) or not _clear(layer, label):
        return
    if (
        abs(fig.cx - x) > 0.2 * h
        or not 0.82 * h < fig.height < 1.16 * h
        or not 0.97 * h < fig.cy - base < 3.3 * h
        or fig.top < label.bottom - 0.03 * h
        or not re.fullmatch(r"(?:0|[1-9])(?:\.\d{1,3})?", fig.text, re.ASCII)
    ):
        return
    # This check handles only ordinary lane / strip widths. An unexpected
    # magnitude may signify a missing decimal point or a different feature.
    if not (
        (0.2 <= float(fig.text) <= 3.5) if title == "Hard strip" else (2 <= float(fig.text) <= 5.5)
    ):
        return
    return fig, caption, title


def _labels(layer, section):
    words = layer.words[0]
    h = section.height / 1.4
    view = [
        w for w in words if 10 * h < section.cy - w.cy < 44 * h and abs(w.cx - section.cx) < 42 * h
    ]
    ways = sorted((w for w in view if w.text.upper() == "CARRIAGEWAY"), key=lambda w: w.cx)
    if (
        len(ways) != 2
        or not 8 * h < ways[1].cx - ways[0].cx < 40 * h
        or abs(ways[1].cy - ways[0].cy) > 0.3 * h
    ):
        return
    directions = []
    for way in ways:
        name = printed._single(
            [
                w
                for w in view
                if abs(w.cx - way.cx) < 0.55 * h and 0.84 * h < way.cy - w.cy < 1.7 * h
            ]
        )
        if not name or name.text.upper() not in _DIRECTIONS or not _clear(layer, join([name, way])):
            return
        directions.append(name.text.upper())
    if _DIRECTIONS[directions[0]] != directions[1]:
        return
    centre = printed._single(
        [w for w in view if w.text.upper() == "RESERVE" and ways[0].cx < w.cx < ways[1].cx]
    )
    if not centre or abs(centre.cx - section.cx) > 2 * h or abs(centre.cy - ways[0].cy) > 1.6 * h:
        return
    central = printed._single(
        [
            w
            for w in view
            if abs(w.cx - centre.cx) < 0.35 * h and 0.84 * h < centre.cy - w.cy < 1.7 * h
        ]
    )
    if (
        not central
        or central.text.upper() != "CENTRAL"
        or not _clear(layer, join([central, centre]))
    ):
        return
    lanes = sorted((w for w in view if w.text.upper() == "LANE"), key=lambda w: w.cx)
    if not 4 <= len(lanes) <= 10 or len(lanes) % 2:
        return
    base = lanes[0].cy
    if not 1.8 * h < base - ways[0].cy < 5.5 * h:
        return
    labels = []
    for i, lane in enumerate(lanes):
        if abs(lane.cy - base) > 0.25 * h:
            return
        number = printed._single(
            [
                w
                for w in view
                if abs(w.cy - lane.cy) < 0.18 * h and -0.05 * h < w.left - lane.right < 0.48 * h
            ]
        )
        if not number or number.text != str(min(i + 1, len(lanes) - i)):
            return
        if (lane.cx < centre.cx) != (i < len(lanes) // 2):
            return
        labels.append(([lane, number], "Lane " + number.text))
    for way, part in zip(ways, (lanes[: len(lanes) // 2], lanes[len(lanes) // 2 :]), strict=True):
        if not part[0].cx < way.cx < part[-1].cx:
            return
    strips = [w for w in view if w.text.upper() == "STRIP"]
    hard = [w for w in view if w.text.upper() == "HARD"]
    if len(strips) != len(hard) or len(strips) not in (0, 2, 4):
        return
    if strips:
        # Do not assign a nearby margin note to a hard strip. Each side
        # must have the same number of strips, outside the numbered lanes.
        for way, part, left in zip(
            ways, (lanes[: len(lanes) // 2], lanes[len(lanes) // 2 :]), (True, False), strict=True
        ):
            side = [s for s in strips if (s.cx < centre.cx) == left]
            if (
                len(side) != len(strips) // 2
                or any(part[0].cx < s.cx < part[-1].cx for s in side)
                or any(abs(s.cx - way.cx) > 12 * h for s in side)
                or len(side) == 2
                and sum(s.cx < way.cx for s in side) != 1
            ):
                return
    for strip in strips:
        top = printed._single(
            [
                w
                for w in hard
                if abs(w.cx - strip.cx) < 0.21 * h and 0.95 * h < strip.cy - w.cy < 1.58 * h
            ]
        )
        if not top or abs(strip.cy - base) > 0.87 * h:
            return
        labels.append(([top, strip], "Hard strip"))
    pairs = []
    for caption, title in labels:
        if any(not 0.84 * h < w.height < 1.18 * h for w in caption):
            return
        pair = _column(layer, words, caption, title, h, base)
        if not pair:
            return
        pairs.append(pair)
    yield from pairs


def inspect(layer):
    words = layer.words[0]
    if layer.orientation or layer.hidden or not 20 <= len(words) <= 2000:
        return []
    rows = list(dimensions._segments(words))
    section = printed._single(
        [join(r) for r in rows if 3 <= len(r) <= 4 and _SECTION.fullmatch(join(r).text)]
    )
    if not section or not 3 < section.height < 14 or not _clear(layer, section):
        return []
    note = _units(layer, rows)
    if not note:
        return []
    pairs = list(_labels(layer, section))
    if (
        not pairs
        or max(v.cy for v, _, _ in pairs) - min(v.cy for v, _, _ in pairs) > 0.24 * section.height
    ):
        return []
    values = []
    for fig, caption, title in pairs:
        item = printed._candidate(layer, note, fig, caption, "width", title + " width")
        if not item:
            return []
        values.append(item)
    if len({tuple(v["bbox"]) for v in values}) != len(values):
        return []
    return sorted(values, key=lambda v: v["bbox"][0])


def read_page(page):
    layer = layout.read(page)
    result = printed.inspect(layer)
    if result["outcome"] != "no_match" or not layer:
        return result
    if layer.orientation or layer.hidden:
        return result
    tokens = {v.token for v in layer.words[0]}
    repeated = "TTYYPPIICCAALL" in tokens and "SSEECCTTIIOONN" in tokens
    if repeated:
        if {"TYPICAL", "SECTION"} <= tokens:
            return result
        layer = _double_plot.normalise(layer, _double_plot._identical_ink(page))
        if layer is None:
            return result
        tokens = {v.token for v in layer.words[0]}
    if {
        "TYPICAL",
        "SECTION",
        "LANE",
        "CARRIAGEWAY",
        "METRES",
    } <= tokens and road_sections._check_digits(page, layer, transform):
        figures = inspect(layer)
        if figures:
            if repeated:
                for item in figures:
                    item["duplicate_print"] = True
            return {"outcome": "check_original", "figures": figures}
    return result
