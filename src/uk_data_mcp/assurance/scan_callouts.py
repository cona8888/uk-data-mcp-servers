"""Local OCR of printed figures on raster cross-sections.

Rulings locate text, never supply a length. No sheet scale, expected value,
asset record or neighbouring figure is available to the recogniser.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps

from .ruled_scans import Panel, bands, profile
from .title_block import join

_RUNS = re.compile(rb"\xff+")
_MAX_RUNS = 500_000
_MAX_PARTS = 22_000
_MAX_TILES = 42
_MM = re.compile(r"[1-9][0-9]{2,4}")
_GROUPED = re.compile(r"[1-9]\d(?:,?\d{3})")
_METRES = re.compile(r"[1-9]\d?\.\d{1,3}m")


@dataclass(slots=True, eq=False)
class _Part:
    left: int
    top: int
    right: int
    bottom: int
    pixels: int
    parent: _Part | None = None

    def root(self):
        node = self
        while node.parent is not None:
            node = node.parent
        if self is not node:
            self.parent = node
        return node

    def merge(self, other):
        self.left = min(self.left, other.left)
        self.top = min(self.top, other.top)
        self.right = max(self.right, other.right)
        self.bottom = max(self.bottom, other.bottom)
        self.pixels += other.pixels
        other.parent = self


def _parts(image):
    """Eight-connected ink runs. Forget each component as it leaves the scanline."""
    w, h = image.size
    if w * h > 15_600_000 or image.mode != "L":
        raise ValueError("Callout image limit")
    ink = image.point(lambda v: 255 if v < 143 else 0).tobytes()
    previous = []
    runs = 0
    for y in range(h):
        row = []
        i = 0
        for run in _RUNS.finditer(ink, y * w, (y + 1) * w):
            runs += 1
            if runs > _MAX_RUNS:
                raise ValueError("Callout ink limit")
            left, right = run.start() - y * w, run.end() - y * w
            part = _Part(left, y, right, y + 1, right - left)
            while i < len(previous) and previous[i][1] < left:
                i += 1
            j = i
            while j < len(previous) and previous[j][0] <= right:
                linked = previous[j][2].root()
                if linked is not part:
                    part.merge(linked)
                j += 1
            row.append((left, right, part))
        for _, _, part in previous:
            if part.parent is None:
                yield part
        previous = row
    for _, _, part in previous:
        if part.parent is None:
            yield part


def _fragments(image):
    parts = []
    for p in _parts(image):
        if p.pixels >= 12 and 1 <= p.right - p.left <= 112 and 1 <= p.bottom - p.top <= 112:
            parts.append((p.left, p.top, p.right, p.bottom))
            if len(parts) > _MAX_PARTS:
                raise ValueError("Callout component limit")
    return parts


def _groups(parts):
    """Cluster adjacent broken glyphs into short runs at a similar baseline."""
    by_row = defaultdict(list)
    result = []
    for a, t, b, z in sorted(parts):
        h = z - t
        if not (2 <= b - a <= 102 and 6 <= h <= 28):
            continue
        y = (t + z) / 2
        row = None
        index = int(y // 8)
        for key in range(index - 1, index + 2):
            for other in by_row[key][-7:]:
                x, u, r, v = other[-1]
                if (
                    0.65 * h < v - u < 1.6 * h
                    and -0.27 * h < a - r < 0.85 * h
                    and abs((u + v) / 2 - y) < 0.29 * h
                    and (not row or row[-1][2] < r)
                ):
                    row = other
        if not row:
            row = []
            result.append(row)
            by_row[index].append(row)
        row.append((a, t, b, z))
    return result


def _rect(row):
    return (
        min(r[0] for r in row),
        min(r[1] for r in row),
        max(r[2] for r in row),
        max(r[3] for r in row),
    )


def _rule(image, rect):
    """Find a dark thin horizontal rule separated by white space below the glyphs."""
    a, t, b, z = rect
    h = z - t
    strip = image.crop((a - 2 * h, z - 1, b + 2 * h, z + round(h * 0.87))).point(
        lambda v: 255 if v < 130 else 0
    )
    values = profile(strip)
    peak = max(values)
    if peak >= 119 and min(values) <= 83:
        return z - 1 + values.index(peak), peak


def _arrows(image, x, y, h, half):
    """Opposing filled ends connected by a thin line, symmetric about the figure."""
    side = min(40 * h, x, image.width - x)
    patch = image.crop((x - side, y - 3, x + side, y + 4)).point(lambda v: 255 if v < 130 else 0)
    vector = profile(patch, True)
    arrows = [
        (a - side, b - side) for a, b in bands(vector, 142, 1) if 0.45 * h <= b - a <= 2.7 * h
    ]
    for lft, a in reversed(arrows):
        if a > -half - 2:
            continue
        for b, right in arrows:
            if b < half + 2:
                continue
            if (
                abs(a + b) <= max(0.5 * h, 0.04 * (b - a))
                and min(vector[a + side : b + side]) >= 32
            ):
                return (x + lft, y - 2, x + right, y + 2)


def _read(panel, rect, variant):
    """Compare lightly smoothed, sharp and unfiltered crops at different aspect ratios."""
    a, t, b, z = rect
    if (
        a < 0
        or t < 0
        or b > panel.image.width
        or z > panel.image.height
        or not (3 <= b - a < 400 and 4 <= z - t <= 75)
    ):
        return []
    im = panel.image.crop(rect)
    treatment, fx, fy = variant
    if treatment == "sharp":
        im = im.filter(ImageFilter.UnsharpMask(1, 200, 3))
    if treatment == "smooth":
        im = im.filter(ImageFilter.GaussianBlur(0.63))
    if treatment == "clean":
        im = ImageOps.autocontrast(im, cutoff=2).point(lambda p: 255 if p > 110 else 0)
    if treatment == "ink":
        im = Image.blend(im, im.filter(ImageFilter.MinFilter(3)), 0.32)
    copy = im.resize((round(im.width * fx), round(im.height * fy)), Image.Resampling.BICUBIC)
    x, y, r, d = panel.box(rect)
    dx, dy = 9 * (r - x) / copy.width, 9 * (d - y) / copy.height
    return panel.ocr(ImageOps.expand(copy, 9, 255), (x - dx, y - dy, r + dx, d + dy), 7)


def _evidence(panel, rect):
    a, t, b, z = panel.box(rect)
    return [max(0, min(1000, v)) for v in (int(a), int(t), round(b + 0.49), round(z + 0.49))]


def _vote(words, pattern, *, threshold=79, support=2):
    """Reject competing complete numbers, including a clipped leading digit."""
    valid = [w for w in words if w and pattern.fullmatch(w.text)]
    if len(valid) < support or len({w.text for w in valid}) != 1:
        return
    best = max(valid, key=lambda w: w.confidence)
    if best.confidence >= threshold:
        return best


def _single(words):
    if len(words) == 1:
        return words[0]


def _explicit(panel, box, y, candidate):
    a, t, b, z = box
    arrow = _arrows(panel.image, (a + b) // 2, y, z - t, (b - a) // 2)
    if not arrow:
        return
    rect = (a - 3, t - 2, b + 3, z + 2)
    values = [_single(_read(panel, rect, v)) for v in (_SHARP, _SHORT, _TALL, _INK)]
    fig = _vote(values, _METRES)
    if fig:
        item = candidate(
            "unassigned", "Dimension between arrows", fig, fig.text[:-1], "m", "value", "ocr"
        )
        if item:
            return {**item, "line_bbox": _evidence(panel, arrow)}


_WIDE = ("original", 1.5, 1.1)
_INK = ("ink", 2.5, 2.5)
_PLAIN = ("original", 2.5, 2.5)
_SHARP = ("sharp", 2.5, 2.5)
_SOFT = ("smooth", 1.65, 1.8)
_TALL = ("sharp", 2.8, 3.8)
_SHORT = ("sharp", 1.5, 1.1)


def _caption(panel, box, y, candidate, note):
    """A stacked lane label or headroom label must repeat at the same rule."""
    a, t, b, z = box
    h = z - t
    x = (a + b) // 2
    labels = []
    for radius, pattern in ((1.75, r"(?:LANE|SLIP) ?[1-9]"), (3.3, r"HEADROOM")):
        extent = round(h * radius)
        crop = (x - extent, y + 2, x + extent, y + round(h * 1.42))
        for variant in (2, 1, 0):
            words = panel.line(crop, variant)
            if words and re.fullmatch(pattern, join(words, "").text, re.I):
                labels.append(join(words, ""))
        if labels:
            break
    if len(labels) < 2 or len({w.token for w in labels}) != 1:
        return
    label = max(labels, key=lambda w: w.confidence)
    if label.confidence < 65 or abs(label.cx - x * 1000 / panel.image.width) > 0.5 * label.height:
        return
    words = [_single(_read(panel, (a - 3, t - 2, b + 3, z + 2), v)) for v in (_WIDE, _INK, _PLAIN)]
    fig = _vote(words, _MM, threshold=87)
    if not fig:
        return
    kind, title = (
        ("clearance", "Headroom") if label.token == "HEADROOM" else ("width", "Lane width")
    )
    if label.token.startswith("SLIP"):
        title = "Slip road width"
    item = candidate(kind, title, fig, fig.text, "mm", "sheet_note", "ocr", note=note, ref=label)
    if item:
        return {**item, "line_bbox": _evidence(panel, (x - extent, y - 1, x + extent, y + 2))}


def _road(panel, box, label_box, y, candidate, note):
    a, t, b, z = box
    x, u, r, v = label_box
    # Require a complete caption beside the number. A second set of crops
    # reads the number independently of the word to its right.
    words = []
    captions = []
    for style in (_SHARP, _SHORT, _SOFT, ("smooth", 2.5, 2.5), _TALL, ("ink", 1.65, 1.8)):
        inset = style[0] in {"smooth", "ink"}
        line = _read(
            panel, (a - 3 if inset else a - 4, t - 3, r + 5 if inset else r + 4, z + 2), style
        )
        if len(line) < 2 or not _MM.fullmatch(line[0].text):
            continue
        label = join(line[1:], "")
        if label.token not in {"CARRIAGEWAY", "FOOTWAY", "VERGE"} or label.text != label.token:
            continue
        words.append(line[0])
        captions.append(label)
    if len(words) < 2 or len({w.text for w in words}) != 1 or len({w.token for w in captions}) != 1:
        return
    ref = max(captions, key=lambda w: w.confidence)
    if ref.confidence < 40:
        return
    rect = (a - 3, t - 2, b + 3, z + 2)
    alone = [
        _single(_read(panel, rect, style)) for style in (_TALL, ("original", 2.8, 3.8), _PLAIN)
    ]
    # Two matching figure-only reads must support the full-caption reads.
    # Any competing high-confidence number blocks the result.
    agreeing = [v for v in alone if v and v.text == words[0].text and v.confidence >= 60]
    fig = _vote(words + [v for v in alone if v and v.confidence >= 75], _MM, threshold=75)
    if not fig or len(agreeing) < 2:
        return
    item = candidate(
        "width",
        ref.token.title() + " width",
        fig,
        fig.text,
        "mm",
        "sheet_note",
        "ocr",
        note=note,
        ref=ref,
    )
    if item:
        return {**item, "line_bbox": _evidence(panel, (a - 4, y - 1, r + 4, y + 2))}


def _span(panel, box, y, candidate, note):
    """An isolated five-digit figure on a long ruling remains unassigned."""
    a, t, b, z = box
    h = z - t
    x = (a + b) // 2
    im = panel.image
    # Include any detached digit. Do not promote part of a longer line of text.
    run = im.crop((x - 6 * h, t - 1, x + 6 * h, z + 1)).point(lambda v: 255 if v < 145 else 0)
    chunks = bands(profile(run, True), 37, round(0.43 * h))
    if len(chunks) != 1:
        return
    left, right = (x - 6 * h + i for i in chunks[0])
    if not 3 * h <= right - left < 4.4 * h:
        return
    offset = int(0.13 * im.width)
    if x < offset or x + offset >= im.width:
        return
    strip = im.crop((x - offset, y - 4, x + offset, y + 5)).point(lambda v: 255 if v < 206 else 0)
    density = profile(strip, True)
    if (
        min(sum(i > 22 for i in segment) for segment in (density[:offset], density[offset:]))
        < 0.61 * offset
    ):
        return
    rect = (left - 3, t - 2, right + 3, z + 2)
    reads = [_single(_read(panel, rect, v)) for v in (_SHORT, _WIDE, _INK, _SHARP)]
    fig = _vote([v for v in reads if v and v.confidence >= 76], _GROUPED, threshold=90, support=3)
    if fig:
        item = candidate(
            "unassigned",
            "Dimension on long rule",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "ocr",
            note=note,
        )
        if item:
            return {**item, "line_bbox": _evidence(panel, (x - offset, y - 1, x + offset, y + 2))}


def _deck(panel, box, leader, candidate, note):
    """A short bent leader joining a printed size to the reinforced concrete deck."""
    a, t, b, z = box
    h = z - t
    # The heel of a leader is sometimes joined to the following text by OCR.
    # Check that the stroke stops before the first numeral.
    stroke = panel.image.crop((a - 1, t - h, leader, z + 1)).point(lambda v: 255 if v < 162 else 0)
    if max(profile(stroke)) < 180 or max(profile(stroke.crop((0, 0, stroke.width, h)), True)) < 120:
        return
    refbox = (b + round(0.8 * h), t - 3, b + round(8.1 * h), z + 2)
    captions = []
    for style in (_WIDE, _INK, _SOFT, _SHARP):
        words = _read(panel, refbox, style)
        if words and re.fullmatch("R ?C DECK", join(words).text, re.I):
            captions.append(join(words))
    if len(captions) < 2:
        return
    ref = max(captions, key=lambda w: w.confidence)
    if ref.confidence < 50:
        return
    rect = (leader, t - 2, b + 3, z + 2)
    fig = _vote(
        [_single(_read(panel, rect, v)) for v in (_PLAIN, _TALL, _WIDE)],
        _MM,
        threshold=85,
        support=3,
    )
    if fig and fig.cx < ref.left:
        return candidate(
            "thickness",
            "RC deck thickness",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "ocr",
            note=note,
            ref=ref,
        )


def _neighbours(box, buckets):
    _, t, b, z = box
    h = z - t
    for key in range(t // 8 - 1, t // 8 + 2):
        for nearby in buckets.get(key, ())[:240]:
            x, u, r, v = nearby
            if (
                b < x < b + 2.3 * h
                and abs(u - t) < 0.4 * h
                and 3.5 * h < r - x < 12 * h
                and 0.6 * h < v - u < 1.5 * h
            ):
                yield nearby


def _binary(panel, rect, level):
    """Threshold one small crop while preserving its page coordinates."""
    patch = panel.image.crop(rect).point(lambda p: 0 if p < level else 255)
    return Panel(patch, panel.box(rect), panel.ocr)


def _joined_width(panel, box, split, y, candidate, note):
    """A thin scan can join the caption to a figure. Check each part and
    the complete line. Do not substitute a common carriageway width.
    """
    a, t, b, z = box
    end, start = split
    rect = (a - 3, t - 2, end + 3, z + 2)
    styles = (_WIDE, _SHORT, ("sharp", 1.8, 1.8))
    values = [_single(_read(panel, rect, v)) for v in styles]
    fig = _vote([v for v in values if v and v.confidence >= 76], _MM, threshold=85)
    if not fig or len(fig.text) != 4:
        return
    # Verify the complete number also survives next to the caption.
    reads = []
    for style in (_WIDE, _SHORT, ("sharp", 1.8, 1.8)):
        line = _read(panel, (a - 3, t - 3, b + 4, z + 2), style)
        if len(line) > 1 and line[0].confidence >= 74 and _MM.fullmatch(line[0].text):
            if line[0].text != fig.text:
                return
            reads.append(line[0])
    if len(reads) < 2:
        return
    # Morphological closing only on the caption, never on the digits.
    rect = (start - 4, t - 5, b + 3, z + 5)
    part = panel.image.crop(rect)
    im = part.resize((part.width * 3, part.height * 3), Image.Resampling.LANCZOS)
    im = im.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    labels = []
    for level in (150, 180):
        mask = im.point(lambda v: 0 if v < level else 255)
        cleaned = Panel(mask, panel.box(rect), panel.ocr)
        text = _read(cleaned, (0, 0, *mask.size), ("original", 0.75, 0.90))
        if not text or join(text, "").text != "CARRIAGEWAY":
            return
        labels.append(join(text))
    label = max(labels, key=lambda v: v.confidence)
    if label.confidence >= 70:
        item = candidate(
            "width",
            "Carriageway width",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "ocr",
            note=note,
            ref=label,
        )
        if item:
            return {**item, "line_bbox": _evidence(panel, (a - 2, y - 1, b + 2, y + 2))}


def _surface(panel, box, cut, lower, candidate, note):
    """Keep the surfacing and waterproofing allowance as a single thickness."""
    a, t, b, z = box
    x, u, r, v = lower
    rect = (a - 3, t - 2, b + 5, z + 1)
    top = []
    for style in (_PLAIN, _WIDE, _SOFT):
        words = _read(panel, rect, style)
        if len(words) == 3 and words[1].text == "SURFACING" and words[2].text == "&":
            top.append(words)
    if len(top) < 2 or len({w[0].text for w in top}) != 1:
        return
    bottom = _binary(panel, (x - 1, u - 2, r + 3, v + 2), 180)
    ending = []
    for style in (_WIDE, _SHORT, ("original", 2.2, 1.5)):
        w = _single(_read(bottom, (0, 0, *bottom.image.size), style))
        if w and w.text == "WATERPROOFING" and w.confidence >= 65:
            ending.append(w)
    if len(ending) < 2:
        return
    nums = [
        _single(_read(panel, (a - 3, t - 2, cut + 3, z + 1), style))
        for style in (_PLAIN, _WIDE, _SHORT)
    ]
    fig = _vote(nums, re.compile(r"[1-9]\d{1,2}"), threshold=86)
    if fig and fig.text == top[0][0].text:
        ref = join([*top[0][1:], ending[0]])
        return candidate(
            "thickness",
            "Surfacing and waterproofing thickness",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "ocr",
            note=note,
            ref=ref,
        )


def _deck_row(panel, box, label_box, candidate, note):
    """A separated RC deck caption, away from any qualifying words."""
    a, t, b, z = box
    x, u, r, v = label_box
    h = z - t
    if max(z, v) - min(t, u) > 1.4 * h or r + 2 * h > panel.image.width:
        return
    for start, end in ((a - 2 * h, a - 3), (b + 3, x - 3), (r + 3, r + 2 * h)):
        if end <= start or any(
            c > 64
            for c in profile(
                panel.image.crop((start, t, end, z)).point(lambda v: 255 if v < 145 else 0), True
            )
        ):
            return
    part = _binary(panel, (x - 3, u + 1, r + 4, v + 2), 150)
    captions = []
    for style in (_PLAIN, _INK, _SHARP):
        w = _read(part, (0, 0, *part.image.size), style)
        if w and join(w, "").text == "RCDECK" and join(w).confidence >= 72:
            captions.append(join(w))
    if len(captions) < 2:
        return
    nums = [
        _single(_read(panel, (a - 3, t - 2, b + 3, z + 2), style))
        for style in (_SHORT, _SHARP, ("sharp", 1.8, 1.8))
    ]
    nums.append(_single(_read(panel, (a - 3, t, b + 3, z + 1), _SHARP)))
    fig = _vote(nums, re.compile("[1-9][0-9]{2}"), threshold=87, support=3)
    if fig:
        return candidate(
            "thickness",
            "RC deck thickness",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "ocr",
            note=note,
            ref=captions[0],
        )


def _material_rows(panel, rows, buckets):
    """Select sparse leader and text geometries before running any OCR."""
    for row in rows:
        if not 2 <= len(row) <= 16:
            continue
        a, t, b, z = box = _rect(row)
        h = z - t
        if not (
            8 <= h <= 19
            and a > 3 * h
            and b + 3 * h < panel.image.width
            and t > 2 * h
            and t < 0.91 * panel.image.height
        ):
            continue
        if len(row) >= 10 and 8 * h < b - a < 14 * h:
            cuts = [
                (left[2], right[0])
                for left, right in zip(row, row[1:], strict=False)
                if 0.55 * h < right[0] - left[2] < 0.87 * h
                and 2.1 * h < left[2] - a < 3.4 * h
                and 6 * h < b - right[0] < 10 * h
            ]
            if len(cuts) == 1 and (witness := _rule(panel.image, box)) and witness[1] >= 155:
                yield _joined_width, box, cuts[0], witness[0]
                continue
        if len(row) <= 3 and 1.6 * h < b - a < 2.6 * h:
            neighbours = list(_neighbours(box, buckets))
            if len(neighbours) == 1:
                x, u, r, v = neighbours[0]
                if (
                    1.25 * h < x - b < 2.3 * h
                    and 5 * h < r - x < 7.2 * h
                    and not _rule(panel.image, box)
                ):
                    yield _deck_row, box, neighbours[0]
            continue
        if not (
            10 <= len(row) <= 16
            and 8 * h < b - a < 13 * h
            and 1.25 * h < row[2][2] - a < 2.7 * h
            and 0.48 * h < row[3][0] - row[2][2] < 1.2 * h
        ):
            continue
        lower = [
            v
            for key in range(z // 8, (z + h) // 8 + 1)
            for v in buckets.get(key, ())[:240]
            if abs(v[0] - a) < 0.35 * h
            and z < v[1] < z + 0.7 * h
            and 6 * h < v[2] - v[0] < 11 * h
            and 0.65 * h < v[3] - v[1] < 1.25 * h
        ]
        if len(lower) != 1:
            continue
        # Check for the bent leader line to the left of the number.
        strip = panel.image.crop((a - h, z - 2, a, z + 4)).point(lambda v: 255 if v < 165 else 0)
        if max(profile(strip)) > 175:
            yield _surface, box, row[2][2], lower[0]


def _regions(panel, parts, vertical, note, inset):
    rows = _groups(parts)
    buckets = defaultdict(list)
    im = panel.image
    for row in rows:
        if len(row) >= 4:
            box = _rect(row)
            buckets[box[1] // 8].append(box)
    if note and not inset and not vertical:
        yield from _material_rows(panel, rows, buckets)
    for row in rows:
        if not 2 <= len(row) <= 6:
            continue
        a, t, b, z = box = _rect(row)
        h = z - t
        if not (
            7 <= h <= 20
            and 1.3 * h <= b - a < 4.5 * h
            and 0.02 * im.width < a < b < 0.98 * im.width
            and 0.04 * im.height < t < 0.92 * im.height
        ):
            continue
        if inset:
            left, top, r, base = panel.box(box)
            if vertical:
                left, top, r, base = top, 1000 - r, base, 1000 - left
            if not (inset[0] < left < r < inset[2] and inset[1] < top < base < inset[3]):
                continue
        witness = _rule(im, box)
        if not witness:
            if (
                not vertical
                and note
                and not inset
                and 3 <= len(row) <= 5
                and 1.2 * h < row[0][2] - a < 2.4 * h
                and row[0][3] - row[0][1] < 0.86 * h
                and 1.5 * h < b - row[0][2] < 3 * h
                and row[0][2] < row[1][0]
            ):
                yield _deck, box, row[0][2]
            continue
        y, peak = witness
        if inset:
            if b - a > 2.9 * h and peak >= 200:
                yield _explicit, box, y
        elif note and vertical:
            if 3 <= len(row) <= 5 and 1.55 * h <= b - a < 2.9 * h and peak >= 145:
                yield _caption, box, y
        elif note:
            near = list(_neighbours(box, buckets))
            if len(near) == 1 and peak >= 155:
                yield _road, box, near[0], y
            elif not near and b - a >= 2.9 * h and peak >= 145:
                yield _span, box, y


def _damaged(panel, box):
    """A missing label never supplies a measurement.

    For a damaged figure test a larger, unthresholded crop against two
    renderings of the isolated ink. Surface a disagreement only. Even
    unanimous digits cannot supply the lost label or create a candidate.
    """
    x, y, r, b = box
    h = b - y
    if not (
        9 <= h <= 17
        and 1.85 * h < r - x < 3 * h
        and x >= 6
        and y >= 4
        and r + 6 < panel.image.width
        and b + 4 < panel.image.height
    ):
        return
    outer = (x - 5, y - 3, r + 5, b + 3)
    wider = [_single(_read(panel, outer, mode)) for mode in (_WIDE, _SHORT)]
    first = _vote(wider, _MM, threshold=80)
    if not first or len(first.text) != 4 or min(v.confidence for v in wider) < 70:
        return
    box = (x - 3, y - 2, r + 3, b + 2)
    conflicts = []
    for level in (111, 176):
        detail = _binary(panel, box, level)
        rect = (0, 0, detail.image.width, detail.image.height)
        group = [_single(_read(detail, rect, mode)) for mode in (_PLAIN, ("original", 1.9, 1.9))]
        other = _vote(group, _MM, threshold=82)
        if not other or min(v.confidence for v in group) < 70:
            continue
        if (
            other.text != first.text
            and len(other.text) == len(first.text)
            and sum(i != j for i, j in zip(first.text, other.text)) == 1
        ):
            conflicts.append(other.text)
    if len(set(conflicts)) == 1:
        return {
            "method": "ocr",
            "bbox": _evidence(panel, box),
            "wide_read": first.text,
            "isolated_read": conflicts[0],
            "review_required": True,
        }


def read(image, ocr, candidate, turn_box, *, note=None, inset=None, disputes=None):
    """Yield page-space review evidence. Explicit metres are local to the figure."""
    if not inset and (not note or note["unit"] != "mm"):
        return
    parts = _fragments(image)
    count = 0
    for vertical in (True, False):
        if vertical:
            im = image.transpose(Image.Transpose.ROTATE_270)
            transformed = [(image.height - z, a, image.height - t, b) for a, t, b, z in parts]
        else:
            im, transformed = image, parts
        panel = Panel(im, (0, 0, 1000, 1000), ocr)
        for func, *args in _regions(panel, transformed, vertical, note, inset):
            count += 1
            if count > _MAX_TILES:
                raise ValueError("Callout tile limit")
            item = func(panel, *args, candidate) if inset else func(panel, *args, candidate, note)
            if not item:
                if disputes is not None and len(disputes) < 6 and func in {_caption, _road}:
                    if issue := _damaged(panel, args[0]):
                        issue["rotate_ccw"] = 270 if vertical else 0
                        if vertical:
                            issue["bbox"] = turn_box(issue["bbox"], 270)
                        disputes.append(issue)
                continue
            if vertical:
                for name in ("bbox", "label_bbox", "line_bbox"):
                    if name in item:
                        item[name] = turn_box(item[name], 270)
                item["rotate_ccw"] = 270
            yield item


def verified_unit(image, rect, ocr, fragments, levels):
    """A broken word is a locator, never a unit. Re-read it separately and in context."""
    if not 1 <= len(fragments) <= 2 or levels.confidence < 80:
        return
    token = join(fragments, "")
    if (
        not token.token.startswith("MILLI")
        or levels.left - token.right > levels.height
        or abs(token.cy - levels.cy) > 0.45 * levels.height
    ):
        return
    panel = Panel(image, rect, ocr)
    sx, sy = image.width / (rect[2] - rect[0]), image.height / (rect[3] - rect[1])
    x = round((token.left - rect[0]) * sx) - 5
    y = round((levels.top - rect[1]) * sy) - 4
    z = round((levels.bottom - rect[1]) * sy) + 4
    end = round((levels.left - rect[0]) * sx) - 2
    beyond = round((levels.right - rect[0]) * sx) + 5
    readings = []
    for right, styles in (
        (end, (("sharp", 1.85, 1.55), ("smooth", 1.25, 0.95))),
        (beyond, (("sharp", 2.25, 1.8), ("sharp", 1.85, 1.55), ("smooth", 0.82, 0.68))),
    ):
        good = []
        for style in styles:
            words = _read(panel, (x, y, right, z), style)
            if not words:
                continue
            if words[0].token in {"METRES", "METERS", "CENTIMETRES", "CENTIMETERS"}:
                return
            if right == end and len(words) != 1:
                continue
            if right == beyond and (
                len(words) != 2 or words[1].token not in {"LEVELS", "ELEVATIONS"}
            ):
                continue
            if re.fullmatch("MILLIMET(?:RES|ERS)[,.]?", words[0].text, re.I):
                good.append(words[0])
        if not good:
            return
        readings.append(max(good, key=lambda w: w.confidence))
    if readings[0].token == readings[1].token and max(w.confidence for w in readings) >= 60:
        return min(readings, key=lambda w: w.confidence)
