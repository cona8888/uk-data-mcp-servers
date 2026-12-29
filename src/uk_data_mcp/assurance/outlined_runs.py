"""Read short CAD outline runs when the page has no usable character objects.

The path stream locates glyphs, punctuation, support bubbles and arrowheads.
It never supplies a digit. Require agreement on the actual rendered ink and
an independently read heading, caption or dimension line before returning it.
"""

from __future__ import annotations

import re
from ctypes import byref, c_float
from typing import NamedTuple

from PIL import Image, ImageFilter, ImageOps

from . import dimensions as dim
from .title_block import Word, bbox, hit, join


class Path(NamedTuple):
    index: int
    segments: int
    left: float
    top: float
    right: float
    bottom: float

    @property
    def height(self):
        return self.bottom - self.top

    @property
    def width(self):
        return self.right - self.left


def _paths(page, *, mixed_text=False):
    import pypdfium2 as pdf

    from .recognition import transform

    raw = pdf.raw
    count = raw.FPDFPage_CountObjects(page)
    if not 250 <= count <= 12000:
        return ()
    box, angle = page.get_bbox(), page.get_rotation()
    coords = [c_float() for _ in range(4)]
    pointers = [byref(v) for v in coords]
    paths = []
    for index in range(count):
        obj = raw.FPDFPage_GetObject(page, index)
        if not obj or not raw.FPDFPageObj_GetBounds(obj, *pointers):
            return ()
        kind = raw.FPDFPageObj_GetType(obj)
        allowed = raw.FPDF_PAGEOBJ_TEXT if mixed_text else raw.FPDF_PAGEOBJ_IMAGE
        if kind not in (raw.FPDF_PAGEOBJ_PATH, allowed):
            return ()
        bounds = transform(tuple(v.value for v in coords), box, angle)
        paths.append(
            Path(
                index,
                raw.FPDFPath_CountSegments(obj) if kind == raw.FPDF_PAGEOBJ_PATH else 0,
                *bounds,
            )
        )
    return paths


def _groups(paths):
    group = []
    for path in paths:
        h = path.height
        if not (4 <= path.segments <= 260 and 2.1 < h < 19 and 0.03 * h < path.width < 0.92 * h):
            continue
        if group:
            first, last = group[0], group[-1]
            scale = first.height
            if not (
                path.index - last.index <= 3
                and -0.08 * scale < path.left - last.right < 0.85 * scale
                and abs(path.bottom - first.bottom) < 0.24 * scale
                and 0.63 * scale < h < 1.32 * scale
            ):
                if 2 <= len(group) <= 52:
                    yield tuple(group)
                group = []
        group.append(path)
    if 2 <= len(group) <= 52:
        yield tuple(group)


def _box(group, text="", score=None):
    return Word(
        text,
        group[0].left,
        min(a.top for a in group),
        group[-1].right,
        max(a.bottom for a in group),
        score,
    )


def _vote(readings, pattern):
    valid = {}
    for value, confidence in readings:
        if re.fullmatch(pattern, value):
            valid.setdefault(value, []).append(confidence)
    if len(valid) != 1:
        return
    value, scores = next(iter(valid.items()))
    # Split caption words still need two complete readings. A low contrast
    # initial letter is acceptable only within a multi-word label.
    threshold = 60 if pattern == "CLEARANCE" and len(scores) >= 3 else 80
    if len(scores) >= 2 and max(scores) >= threshold and sorted(scores)[-2] >= 35:
        return value, max(scores)


class _Ink:
    def __init__(self, page, api):
        self.page = page
        self.api = api
        self.seen = {}
        self.restored = {}

    def smoothed(self, group, pattern):
        """A polygonal font can have one-pixel gaps. Recheck full ink at different sizes."""
        from .recognition import PAGE, region, tess_words

        key = (group[0].index, group[-1].index)
        if key in self.restored:
            return self.restored[key]
        if len(self.restored) >= 10 or not 3 <= len(group) <= 10:
            return
        self.restored[key] = None
        w = _box(group)
        p = 0.024 * w.height
        if not (
            2.8 < w.height < 6
            and p < w.left < w.right < 1000 - p
            and p < w.top < w.bottom < 1000 - p
            and w.right - w.left < 61
        ):
            return
        im = region(self.page, (w.left - p, w.top - p, w.right + p, w.bottom + p), 11500)
        votes = []
        for h, s in ((29, 1.05), (34, 1.22), (38, 1.06), (43, 1.15), (39, 1.53), (47, 1.55)):
            patch = im.resize((round(im.width * h * s / im.height), h), Image.Resampling.LANCZOS)
            smooth = patch.filter(ImageFilter.GaussianBlur(round(h * 0.034, 2)))
            ink = smooth.point(lambda v: 0 if v < 183 else 255)
            words = tess_words(self.api, ImageOps.expand(ink, 14, 255), PAGE, 7)
            if len(words) != 1 or words[0].confidence < 82:
                continue
            text = words[0].text.upper()
            if re.fullmatch(pattern, text) and len(text) == len(group):
                votes.append((text, words[0].confidence))
        if len(votes) < 3 or len(set(v[0] for v in votes)) != 1:
            return
        value = votes[0][0]
        if value.isdigit() and any(
            text.isdecimal() and text != value and conf >= 80
            for text, conf in self.seen.get(key, ())
        ):
            return
        if max(v[1] for v in votes) >= 92:
            self.restored[key] = _box(group, value, min(v[1] for v in votes))
        return self.restored[key]

    def __call__(self, group, pattern):
        from .recognition import PAGE, region, tess_words

        if not group or len(group) > 52:
            return
        key = (group[0].index, group[-1].index)
        if key not in self.seen:
            if len(self.seen) >= 155:
                return
            box = _box(group)
            h = box.height
            if not (
                2 < h < 18
                and 0 < box.left < box.right < 1000
                and box.right - box.left < 176
                and h < box.top < box.bottom < 1000 - h
            ):
                return
            rect = (
                box.left - 0.06 * h,
                box.top - 0.07 * h,
                box.right + 0.05 * h,
                box.bottom + 0.06 * h,
            )
            if min(rect) < 0 or max(rect) > 1000:
                return
            self.seen[key] = []
            scales = [
                (min(11500, round(height * 1400 / h)), stretch)
                for height, stretch in ((46, 1.06), (40, 1.2), (32, 1.5))
            ]
            compact = pattern == _NUMBER and len(group) in (3, 4) and 3 < h < 5
            if compact:
                # Coarse polygonal outlines can merge when enlarged too far.
                scales = [(10200, 1.05), (8600, 1.05), (11400, 1.14)]
                rect = (box.left, box.top, box.right, box.bottom)

            def sample(edge, stretch, padding=13):
                crop = region(self.page, rect, edge)
                image = crop.resize(
                    (round(crop.width * stretch), crop.height), Image.Resampling.LANCZOS
                )
                words = tess_words(self.api, ImageOps.expand(image, padding, fill=255), PAGE, 7)
                if words:
                    text = "".join(w.text.upper() for w in words)
                    if re.fullmatch(r"[A-Z]+", pattern):
                        text = text.rstrip(".")
                    self.seen[key].append((text, min(w.confidence for w in words)))

            for edge, stretch in scales:
                sample(edge, stretch, 16 if compact else 13)
            if not _vote(self.seen[key], pattern) and (
                re.fullmatch(r"[A-Z]+", pattern) or "CENTRAL" in pattern
            ):
                # Only known caption words, never an alternative digit.
                for edge, stretch in ((6600, 1.32), (8600, 1.05), (17300, 1.24), (7800, 1.2)):
                    if edge * edge * (rect[2] - rect[0]) * (rect[3] - rect[1]) > 3_000_000_000_000:
                        continue
                    sample(edge, stretch, 16)
        if vote := _vote(self.seen[key], pattern):
            return _box(group, *vote)


def _underscores(paths, group, text):
    if len(group) != len(text):
        return
    parts = [text[0]]
    for left, right, ch in zip(group, group[1:], text[1:]):
        gap = paths[left.index + 1 : right.index]
        if gap:
            mark = gap[0]
            h = left.height
            if not (
                len(gap) == 1
                and mark.segments >= 4
                and 0.21 * h < mark.width < 0.7 * h
                and 0.03 * h < mark.height < 0.18 * h
                and 0.02 * h < mark.top - left.bottom < 0.28 * h
                and mark.left >= left.right - 0.05 * h
                and mark.right < right.left + 0.05 * h
            ):
                return
            parts.append("_")
        elif right.left - left.right > 0.30 * left.height:
            return
        parts.append(ch)
    return "".join(parts)


def _title(paths, runs, read):
    fields = [g for g, w in runs if w.left > 615 and w.top > 740 and 6 < w.height < 13]
    if not 6 <= len(fields) <= 70:
        return []
    matches = []
    for pin in fields:
        w = _box(pin)
        h = w.height
        if not 7 <= len(pin) <= 12 or w.left > 939:
            continue
        x, y = w.left, w.top
        block = sorted(
            (
                g
                for g in fields
                if x - 0.35 * h < g[0].left
                and -0.28 * h < g[0].top - y < 1.9 * h
                and abs(_box(g).height - h) < 0.2 * h
            ),
            key=lambda g: g[0].left,
        )
        if len(block) != 6:
            continue
        row = [g for g in block if g[0].top < y + 0.65 * h]
        lower = [g for g in block if g not in row]
        if (
            len(row) != 4
            or row[0] != pin
            or abs(lower[0][0].left - x) > 0.25 * h
            or abs(lower[1][0].top - lower[0][0].top) > 0.15 * h
        ):
            continue
        last = row[-1][0].left
        # Lower-case descenders can split the small heading into several runs.
        headings = [
            paths[g[0].index : g[0].index + 13]
            for g, a in runs
            if abs(a.left - x) < 0.32 * h and 0.7 * h < y - a.top < 2 * h and 3 <= len(g) <= 13
        ]
        if len(headings) != 1 or not read(headings[0], "DRAWINGNUMBER"):
            continue
        if not any(
            read(g, "REV")
            for g, a in runs
            if len(g) == 3 and abs(a.left - last) < 0.55 * h and 0.7 * h < y - a.top < 2 * h
        ):
            continue
        if not any(
            read(g, "LOCATION")
            for g, a in runs
            if len(g) == 8 and abs(a.left - x) < 0.65 * h and 2.4 * h < a.top - y < 4 * h
        ):
            continue
        project = read(pin, r"[A-Z]{2}\d{5,10}")
        origin = read(row[1], r"[A-Z]{2,5}")
        volume = read(row[2], r"[A-Z0-9]{2,5}")
        place = read(lower[0], r"[A-Z0-9]{2,16}")
        serial = read(lower[1], r"[A-Z]{2}-[A-Z]{1,2}-\d{4,6}")
        issue = read(row[3], r"[A-Z]\d{2}")
        parts = [project, origin, volume, place, serial]
        if (
            not all(parts)
            or not issue
            or any(len(w.text.replace("-", "")) != len(g) for w, g in zip(parts, row[:3] + lower))
        ):
            continue
        location = _underscores(paths, lower[0], place.text)
        if not location:
            continue
        # The printed separators are separate mid-height horizontal paths.
        gaps = [
            (project.right, origin.left, w.cy),
            (origin.right, volume.left, w.cy),
            (volume.right, last, w.cy),
            (place.right, serial.left, place.cy),
        ]
        if not all(
            any(
                left_edge < a.left < a.right < r
                and a.segments >= 4
                and 0.1 * h < a.width < 0.7 * h
                and 0 < a.height < 0.21 * h
                and abs((a.top + a.bottom) / 2 - cy) < 0.18 * h
                for a in paths
            )
            for left_edge, r, cy in gaps
        ):
            continue
        identifier = "-".join((project.text, origin.text, volume.text, location, serial.text))
        matches.append(
            [
                hit("drawing_id", join(parts), "Drawing number", "ocr", value=identifier),
                hit("revision", issue, "Revision", "ocr"),
            ]
        )
    return matches[0] if len(matches) == 1 else []


def _units(runs, read):
    places = []
    for group, w in runs:
        if w.top > 310 or w.left < 570 or len(group) < 21:
            continue
        stem = read(group, r"ALLDIMENSIONS(?:ARE)?IN(?:MILLIMETRES|METRES)(?:UNLESSSTATED)?")
        if stem:
            places.append(stem)
    if len(places) != 1 or places[0].text != "ALLDIMENSIONSINMILLIMETRESUNLESSSTATED":
        return
    stem = places[0]
    for g, w in runs:
        if (
            len(g) == 9
            and abs(stem.left - w.left) < stem.height
            and stem.height < w.top - stem.top < 2.5 * stem.height
        ):
            if end := read(g, "OTHERWISE"):
                note = join((stem, end))
                return {
                    "raw": "ALL DIMENSIONS IN MILLIMETRES UNLESS STATED OTHERWISE",
                    "bbox": bbox(note),
                    "unit": "mm",
                    "confidence": note.confidence,
                    "method": "ocr",
                }


_WIDTH = (
    r"(?:CARRIAGEWAY(?:\+HARDSTRIP)?|HARDSTRIP|VERGE|HARDSHOULDER|FOOTWAY/CYCLEWAY|C/WAY|CLEARSPAN)"
)
_NUMBER = r"[1-9]\d{2,4}"


def _arrows(paths, group, w):
    i = group[0].index
    if i < 4:
        return
    before = paths[i - 4 : i]
    if not all(p.segments == 4 for p in before):
        return
    a, b = sorted(before[::2], key=lambda p: p.left)
    if (
        a.right < w.left
        and b.left > w.right
        and b.left - a.right > 2 * w.height
        and abs(b.bottom - a.bottom) < w.height * 0.32
        and abs(b.width - a.width) < 0.3 * w.height
        and all(
            0.35 * w.height < p.width < 1.5 * w.height
            and 0.12 * w.height < p.height < 0.7 * w.height
            and -0.2 * w.height < p.top - w.bottom < w.height * 0.92
            for p in (a, b)
        )
    ):
        return a.left, b.right


def _supports(arrows, w, runs, read):
    if not arrows:
        return
    support = []
    for x in arrows:
        labels = []
        for g, box in runs:
            if (
                len(g) == 2
                and abs(box.cx - x) < w.height
                and 2 * w.height < w.cy - box.cy < 21 * w.height
                and 0.95 * w.height < box.height < 2.4 * w.height
            ):
                if name := read(g, r"G[1-9]"):
                    labels.append(name)
        if len(labels) != 1:
            return
        support.extend(labels)
    a, b = support
    if abs(a.cy - b.cy) < w.height and int(b.text[1]) == int(a.text[1]) + 1:
        return a, b


def _below(w, runs, read, pattern, *, start=False):
    items = []
    for g, other in runs:
        delta = (
            min(abs(w.left - other.left), abs(w.right - other.right))
            if start
            else abs(w.cx - other.cx)
        )
        if (
            delta < (0.95 if "CLEARANCE" in pattern else 0.72) * w.height
            and 1.1 * w.height < other.cy - w.cy < 2.22 * w.height
            and 0.74 * w.height < other.height < 1.33 * w.height
            and len(g) >= 4
        ):
            if word := read(g, pattern):
                items.append(word)
            elif pattern == "CLEARANCEENVELOPE" and len(g) == 17:
                if end := read(g[9:], "ENVELOPE"):
                    first = read(g[:9], "CLEARANCE") or read.smoothed(g[:9], "CLEARANCE")
                    if first:
                        items.append(join((first, end)))
    if len(items) == 1:
        return items[0]


def _widths(values):
    # A complete width chain is accepted only if every printed component
    # is read and its exact sum is printed separately above the row.
    for total, kind, ref, arrows in values:
        if not (kind in ("", "CLEARSPAN") and int(total.text) >= 6500 and arrows):
            continue
        left, right = arrows
        h = total.height
        parts = sorted(
            (
                (v, name)
                for v, name, _, _ in values
                if left - 3 * h < v.cx < right + 3 * h
                and 1.45 * h < v.cy - total.cy < 4.35 * h
                and 0.73 * h < v.height < 1.35 * h
                and name != "CLEARSPAN"
            ),
            key=lambda q: q[0].cx,
        )
        if len(parts) not in (3, 5) or sum(int(p.text) for p, _ in parts) != int(total.text):
            continue
        if len(parts) == 5:
            if parts[0][1] or parts[-1][1] or parts[0][0].text != parts[-1][0].text:
                continue
            parts = parts[1:-1]
        (a, first), (middle, name), (b, last) = parts
        if (
            first not in {"VERGE", "FOOTWAY/CYCLEWAY"}
            or last not in {"VERGE", "FOOTWAY/CYCLEWAY"}
            or abs(a.cy - b.cy) > h * 0.5
            or abs(middle.cy - b.cy) > h * 2.1
            or name not in ("", "CARRIAGEWAY")
            or abs(total.cx - middle.cx) > 6 * h
        ):
            continue
        if not kind:
            yield total, "Overall width (checked printed sum)", join((a, b))
        if not name:
            yield middle, "Width between side strips (checked printed sum)", join((a, b))


def _clearance(g, w, runs, read):
    if len(g) == 23:
        if not (
            ref := read(g, r"(?:CLEARANCEENVELOPE-[1-9]\d{3}\+S|[1-9]\d{3}\+SCLEARANCEENVELOPE)")
        ):
            return
        start = len(g) - 6 if ref.text.startswith("C") else 0
        digits = g[start : start + 4]
        if value := read(digits, _NUMBER):
            if value.text in ref.text:
                return value, ref, "Clearance envelope base only (+ S)"
    if len(g) == 14 and (ref := read(g, r"\d\.\dM\+SCLEARANCE")):
        if end := _below(w, runs, read, "ENVELOPE", start=True):
            return (
                _box(g[:3], ref.text[:4], ref.confidence),
                join((ref, end)),
                "Clearance envelope base only (+ S)",
            )
    if len(g) in (7, 9, 13):
        if not (minimum := read(g[4:7], "MIN")):
            return
        ref = _below(w, runs, read, "CLEARANCEENVELOPE") or _below(
            w, runs, read, "CLEARANCEENVELOPE", start=True
        )
        if not ref and (first := _below(w, runs, read, "CLEARANCE", start=True)):
            if second := _below(first, runs, read, "ENVELOPE", start=True):
                ref = join((first, second))
        if ref and (value := read(g[:4], _NUMBER) or read.smoothed(g[:4], r"[1-9]\d{3}")):
            return (
                value,
                join((minimum, ref)),
                "Minimum clearance envelope base only (check additional terms)",
            )


def _between_walls(paths, g, w, runs, read):
    """A gently inclined length can be chained between two retaining walls."""
    if not (len(g) == 11 and g[0].index >= 4):
        return
    h = w.height
    heads = paths[g[0].index - 4 : g[0].index]
    if not all(v.segments == 4 for v in heads):
        return
    a, b = sorted(heads[::2], key=lambda v: v.left)
    if not (
        a.right < w.left < w.right < b.left
        and 36 * h < b.left - a.right < 148 * h
        and abs(a.left + b.right - 2 * w.cx) < h
        and abs(a.bottom - b.bottom) < 1.2 * h
        and abs(a.width - b.width) < 0.25 * h
        and all(
            0.35 * h < p.width < 1.5 * h
            and 0.12 * h < p.height < 0.7 * h
            and abs(p.top - w.bottom) < h
            for p in (a, b)
        )
    ):
        return
    left = []
    right = []
    for run, v in runs:
        if len(run) != 13 or abs(v.cy - w.cy) > h:
            continue
        arrows = _arrows(paths, run, v)
        if not arrows:
            continue
        if abs(arrows[1] - a.left) < h and v.right < a.left:
            left.append(run)
        if abs(arrows[0] - b.right) < h and v.left > b.right:
            right.append(run)
    if not len(left) == len(right) == 1:
        return
    one = read(left[0], "RETAININGWALL")
    two = read(right[0], "RETAININGWALL")
    qualifier = read(g[5:], "APPROX")
    if not (one and two and qualifier):
        return
    value = read(g[:5], r"[1-9]\d{4}") or read.smoothed(g[:5], r"[1-9]\d{4}")
    if value:
        return value, join((one, qualifier, two))


def _box_opening(value, edges, runs, read):
    if not edges:
        return
    h = value.height
    if not (6 * h < edges[1] - edges[0] < 25 * h and abs(sum(edges) - 2 * value.cx) < h):
        return

    def label(size, name, dx, dy, sign):
        groups = [
            g
            for g, w in runs
            if len(g) == size
            and 0 <= sign * (w.cx - value.cx) < dx * h
            and dy[0] * h < w.cy - value.cy < dy[1] * h
        ]
        if len(groups) == 1:
            return read(groups[0], name)

    if caption := label(9, "ELEVATION", 8, (6, 22), 1):
        headwall = label(23, "INSITUORPRECASTHEADWALL", 48, (-27, -8), -1)
        wingwalls = label(24, "INSITUORPRECASTWINGWALLS", 52, (-7, 8), 1)
        if headwall and wingwalls:
            return caption


def _figures(paths, runs, read, note):
    def result(kind, label, value, ref):
        explicit = value.text.endswith("M")
        return dim._candidate(
            kind,
            label,
            value,
            value.text.removesuffix("M"),
            "m" if explicit else "mm",
            "value" if explicit else "sheet_note",
            "ocr",
            note=None if explicit else note,
            ref=ref,
        )

    values = []
    for g, w in runs:
        if not (
            3 <= len(g) <= 26
            and 0.68 < w.height / (note["bbox"][3] - note["bbox"][1]) * 2.6 < 1.43
            and w.right < note["bbox"][0]
            and 30 < w.left
            and 100 < w.top < 970
        ):
            continue
        if len(g) >= 7:
            if found := _clearance(g, w, runs, read):
                value, ref, label = found
                yield result("clearance", label, value, ref)
                continue
        if len(g) in (5, 6, 11):
            if length := _between_walls(paths, g, w, runs, read):
                yield result("length", "Approximate length between retaining walls", *length)
                continue
            number = g[:5]
            edges = _arrows(paths, number, _box(number))
            if supports := _supports(edges, _box(number), runs, read):
                caption = join(supports)
                if len(g) > 5:
                    start = number[-1].index + 1
                    approx = paths[start : start + 6]
                    if len(approx) != 6 or not (stamp := read(approx, "APPROX")):
                        continue
                    if (
                        stamp.left - _box(number).right > w.height
                        or abs(stamp.cy - w.cy) > 0.5 * w.height
                    ):
                        continue
                    caption = join((*supports, stamp))
                if value := read(number, r"[1-9]\d{4}"):
                    label = "Approximate" if len(g) > 5 else "Printed"
                    yield result("span", f"{label} span between marked grid lines", value, caption)
                continue
        if len(g) <= 5:
            value = read(g, _NUMBER)
            if not value or len(value.text) != len(g):
                continue
            ref = _below(value, runs, read, rf"(?:{_WIDTH}|CENTRAL)")
            if ref and ref.text == "CENTRAL":
                end = _below(ref, runs, read, "RESERVE")
                ref = join((ref, end)) if end else None
            name = ref.text if ref else ""
            edges = _arrows(paths, g, w)
            if not ref and (caption := _box_opening(value, edges, runs, read)):
                yield result("width", "Opening width in elevation", value, caption)
                continue
            values.append((value, name, ref, edges))
        elif len(g) >= 8:
            if not (ref := read(g, rf"(?:{_NUMBER}{_WIDTH}|{_WIDTH}{_NUMBER})")):
                continue
            digits = re.search(_NUMBER, ref.text)
            if len(ref.text) != len(g):
                continue
            value = _box(g[digits.start() : digits.end()], digits[0], ref.confidence)
            name = ref.text.replace(value.text, "")
            values.append((value, name, ref, _arrows(paths, g, w)))
    labels = {
        "CARRIAGEWAY": "Carriageway",
        "C/WAY": "Carriageway",
        "CARRIAGEWAY+HARDSTRIP": "Combined carriageway and hard strip",
        "FOOTWAY/CYCLEWAY": "Footway and cycleway",
        "HARDSTRIP": "Hard strip",
        "HARDSHOULDER": "Hard shoulder",
        "VERGE": "Verge",
        "CENTRAL RESERVE": "Central reserve",
    }
    for value, name, ref, _ in values:
        if name == "CLEARSPAN":
            yield result("span", "Clear span", value, ref)
        elif name in labels:
            yield result("width", labels[name] + " width", value, ref)
    for value, label, ref in _widths(values):
        yield result("width", label, value, ref)


def inspect(page, api, extra, figures, issues):
    paths = _paths(page)
    runs = [(group, _box(group)) for group in _groups(paths)]
    if not 20 <= len(runs) <= 450:
        return
    read = _Ink(page, api)
    if not (title := _title(paths, runs, read)):
        return
    extra.extend(title)
    issues.append("check_frame_ocr")
    if note := _units(runs, read):
        for item in _figures(paths, runs, read, note):
            if item:
                if len(figures) >= dim.MAX_PER_PAGE:
                    issues.append("check_dimension_limit")
                    return
                figures.append(item)
