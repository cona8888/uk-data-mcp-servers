"""Read outlined lettering between two rows of selectable, aligned CAD headers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from statistics import median

from PIL import ImageOps

from .title_block import Word, hit, join, revision


@dataclass(frozen=True)
class Frame:
    left: float
    top: float
    sx: float
    sy: float
    zone: str | None = None

    def box(self, x, y, r, b):
        return (
            self.left + self.sx * x,
            self.top + self.sy * y,
            self.left + self.sx * r,
            self.top + self.sy * b,
        )


def find(words):
    tail = [w for w in words if w.left > 760 and w.cy > 895]
    if len(tail) > 350:
        return
    required = ("DRAWING", "REV", "PIN", "ORIGINATOR", "VOLUME", "LOCATION", "TYPE", "ROLE")
    groups = {name: [w for w in tail if w.token == name] for name in required}
    if any(len(g) != 1 for g in groups.values()):
        return
    a, rev, pin, org, vol, loc, typ, role = [g[0] for g in groups.values()]
    dx = (rev.cx - a.cx) / 95.3
    dy = (loc.cy - a.cy) / 34.4
    if not (0.75 < dx < 1.45 and 0.75 < dy < 1.45):
        return
    if abs(a.cy - rev.cy) > 1.5 * dy or abs(a.cx - loc.cx) > 1.75 * dx:
        return
    others = (
        (pin, 22.6, 5.8),
        (org, 40.3, 5.8),
        (vol, 70.8, 5.8),
        (typ, 50.3, 34.4),
        (role, 63.1, 34.4),
    )
    if any(abs(w.cx - a.cx - x * dx) > dx or abs(w.cy - a.cy - y * dy) > dy for w, x, y in others):
        return
    for x, y in [(11.7, 0), (77.2, 34.4)]:
        if (
            sum(
                w.token == "NUMBER"
                and abs(w.cx - a.cx - x * dx) < dx
                and abs(w.cy - a.cy - y * dy) < dy
                for w in tail
            )
            != 1
        ):
            return
    if any(
        a.cx - 8 * dx < w.cx < rev.cx + 14 * dx and pin.cy + 2 * dy < w.cy < loc.cy - 2 * dy
        for w in tail
    ):
        return
    # A Zone value elsewhere in the panel can independently confirm a
    # difficult prefix. Never infer a missing character from the zone.
    zones = [
        w
        for w in tail
        if w.token == "ZONE" and a.cx < w.left < rev.left and 20 * dy < a.cy - w.cy < 56 * dy
    ]
    zone = None
    if len(zones) == 1:
        matches = [
            w.text
            for w in tail
            if abs(w.left - zones[0].left) < 2 * dx
            and 3 * dy < w.cy - zones[0].cy < 12 * dy
            and re.fullmatch(r"[A-Z]{1,4}[0-9]{1,3}", w.text)
        ]
        if len(matches) == 1:
            zone = matches[0]
    frame = Frame(a.cx, a.cy, dx, dy, zone)
    if frame.box(0, 0, 111, 34)[2] <= 1000 and loc.cy <= 997:
        return frame


# Coordinates in the local frame defined by Drawing, Rev and Location.
_CELLS = (
    ((-6.4, 8.8, 28, 19.4), r"[A-Z]{2}\d{5,8}"),
    ((33, 8.8, 56, 19.4), r"[A-Z]{2,5}"),
    ((65.2, 8.8, 78, 19.4), r"[A-Z]{2,5}"),
    ((-6.4, 20.3, 42.4, 32.4), r"[A-Z0-9]{1,6}(?:_[A-Z0-9]{1,6}){1,4}"),
    ((46.4, 20.3, 56.7, 31.6), r"[A-Z]{2}"),
    ((59.4, 20.3, 69.0, 31.6), r"[A-Z]{2}"),
    ((71.1, 20.3, 87.6, 31.6), r"\d{3,6}"),
    ((93.5, 9.1, 109.1, 25.1), r"[A-Z]\d{2}"),
)


def _divisions(ink):
    """Find the actual underscore strokes below the common type baseline."""
    w, h = ink.size
    parts = []
    for y in range(round(h * 0.81), h):
        row = ink.crop((0, y, w, y + 1)).tobytes()
        start = None
        found = []
        for x, value in enumerate([*row, 0]):
            if value and start is None:
                start = x
            if not value and start is not None:
                if (x - start) >= 0.32 * h:
                    found.append((start, x))
                start = None
        if len(found) > len(parts):
            parts = found
    return parts


def _read_cell(im, rect, idx, pattern, ocr):
    ink = im.point(lambda v: 255 if v < 155 else 0)
    bounds = ink.getbbox()
    if not bounds:
        return []
    im = im.crop(bounds)
    if im.height < 12 or im.width < 10:
        return []
    parts = _divisions(ink.crop(bounds)) if idx == 3 else []
    if idx == 3 and not 1 <= len(parts) <= 4:
        return []
    pad = max(round(im.height * 0.26), 3)
    view = ImageOps.expand(im, border=pad, fill=255)
    result = []
    for mode in (7, 13):
        values = ocr(view, (0, 0, *view.size), mode)
        if not values:
            continue
        low = min(v.confidence for v in values)
        if len(values) > 1 and idx != 3:
            continue
        value = "_".join(v.text.strip("_") for v in values)
        if not re.fullmatch(pattern, value):
            continue
        if idx == 3:
            if value.count("_") != len(parts):
                continue
            # Spaces reported between tokens count only with a real rule there.
            breaks = [a for a, c in enumerate(value) if c == "_"]
            if any(
                abs((x + r) / (2 * im.width) - (n + 0.5) / len(value)) > 0.09
                for (x, r), n in zip(parts, breaks)
            ):
                continue
        result.append(Word(value, *rect, low))
    return result


def _confirmed_location(candidates, zone):
    """Repeated readings of a long, divided code, independently anchored by Zone."""
    if not zone:
        return
    reads = [v for v in candidates if v.confidence >= 63]
    if len(reads) < 3 or len({v.text for v in reads}) != 1:
        return
    best = max(reads, key=lambda w: w.confidence)
    if (
        best.confidence >= 75
        and sum(v.confidence >= 70 for v in reads) >= 2
        and re.fullmatch(re.escape(zone) + r"(?:_[A-Z]{1,4}){2,3}", best.text)
    ):
        return min(reads, key=lambda w: w.confidence)


def read(frame, crop, ocr):
    outer = frame.box(-10, 7, 111, 34)
    panels = [crop(outer, size) for size in (5400, 6600, 7800, 5100, 7100)]
    answers = []
    for idx, (cell, pattern) in enumerate(_CELLS):
        rect = frame.box(*cell)
        candidates = []
        for panel in panels:
            if len(candidates) >= 3 and min(v.confidence for v in candidates) >= 84:
                break
            area = tuple(
                round((v - outer[i % 2]) * panel.size[i % 2] / (outer[i % 2 + 2] - outer[i % 2]))
                for i, v in enumerate(rect)
            )
            reads = _read_cell(panel.crop(area), rect, idx, pattern, ocr)
            if len({w.text for w in reads if w.confidence >= 70}) > 1:
                return []
            if reads:
                candidates.append(max(reads, key=lambda v: v.confidence))
        accepted = [v for v in candidates if v.confidence >= 72]
        if (
            len(accepted) < 2
            or len({w.text for w in candidates}) != 1
            or median(v.confidence for v in accepted) < 79
        ):
            if idx == 3 and (confirmed := _confirmed_location(candidates, frame.zone)):
                answers.append(confirmed)
                continue
            return []
        answers.append(max(accepted, key=lambda v: v.confidence))
    if not revision(answers[-1].text):
        return []
    return [
        hit("drawing_id", join(answers[:-1], "-"), "Drawing number (outlined cells)", "ocr"),
        hit("revision", answers[-1], "Revision (outlined cell)", "ocr"),
    ]
