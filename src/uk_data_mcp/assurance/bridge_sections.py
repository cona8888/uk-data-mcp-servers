"""Printed section dimensions and oblique drainage labels on vector sheets."""

from __future__ import annotations

import math
import re

from PIL import Image

from .title_block import Word, join

_LIMITS = re.compile(
    r"\b(?:min(?:imum)?|max(?:imum)?|typ(?:ical)?|nom(?:inal)?|approx\w*|"
    r"varies|variable|not|at least|up to|or|except|level|aod|scale|to|tbc|offset)\b|[±<>≤≥~%]",
    re.I,
)
_CAPTIONS = {
    "HEADROOM": ("clearance", "Headroom"),
    "CLEARSPAN": ("span", "Clear span"),
    "VERGE": ("width", "Verge width"),
    "CARRIAGEWAY": ("width", "Carriageway width"),
    "FOOTWAY": ("width", "Footway width"),
    "CENTRALRESERVE": ("width", "Central reserve width"),
    "SLIPROAD": ("width", "Slip road width"),
}
_SIZE = re.compile(r"([1-9]\d?(?:\.\d{1,3})?)m|([1-9]\d{2,5})")


def _clear(fig, words, *, vertical=False):
    h = fig.right - fig.left if vertical else fig.height
    return not any(
        v is not fig
        and abs(v.cy - fig.cy) < 1.55 * h
        and max(v.left - fig.right, fig.left - v.right) < 1.32 * h
        and (_LIMITS.search(v.text) or v.text in {"-", "–", "+", "*"})
        and not (
            v.token == "LEVEL"
            and abs(v.cy - fig.cy) > 0.5 * h
            and any(
                label.token in {"BED", "WATER"}
                and abs(label.cx - v.cx) < 0.7 * h
                and 0.8 * h < v.cy - label.cy < 1.8 * h
                for label in words
            )
        )
        for v in words
    )


def _pairs(rows, note):
    """An aligned caption can sit above, below or beside a number."""
    labels = []
    figures = []
    general = note and note["method"] == "layout" and note["unit"] == "mm"
    for row in rows:
        if len(row) > 32:
            continue
        for i, word in enumerate(row):
            if not 1.6 <= word.height <= 18:
                continue
            if (m := _SIZE.fullmatch(word.text)) and (m[1] or general):
                figures.append((word, m))
                continue
            if word.token in _CAPTIONS and word.text.isalpha():
                labels.append(word)
            elif word.token in {"CENTRAL", "CLEAR", "SLIP"} and i + 1 < len(row):
                other = row[i + 1]
                if (
                    word.token + other.token in _CAPTIONS
                    and 0 <= other.left - word.right < word.height
                ):
                    labels.append(join([word, other]))
    if not labels or len(labels) > 128 or len(figures) > 512:
        return
    for fig, number in figures:
        h = fig.height
        nearby = []
        for cap in labels:
            if not 0.70 < cap.height / h < 1.36:
                continue
            before = -0.05 < (fig.left - cap.right) / h < 0.55 and cap.token == "VERGE"
            after = -0.05 < (cap.left - fig.right) / h < 0.55 and cap.token in {
                "HEADROOM",
                "CLEARSPAN",
            }
            if (
                abs(cap.cx - fig.cx) < 0.42 * h
                and 0.82 < abs(cap.cy - fig.cy) / h < 1.8
                or (before or after)
                and abs(cap.cy - fig.cy) < 0.3 * h
            ):
                nearby.append(cap)
        if len(nearby) == 1:
            yield fig, number, nearby[0]


def sections(rows, note, candidate):
    """Widths need a series. Retain the envelope wording on a headroom label."""
    pairs = list(_pairs(rows, note))
    if not pairs:
        return
    words = [w for row in rows for w in row]
    if len(words) > 8500 or len(pairs) > 160:
        return
    for fig, match, label in pairs:
        kind, caption = _CAPTIONS[label.token]
        h = fig.height
        if not _clear(fig, words) or not _clear(label, words):
            continue
        # A level under a band of unrelated place labels is not a width.
        if kind == "width":
            peers = [
                item.token
                for other, m, item in pairs
                if other != fig
                and item.token != label.token
                and bool(m[1]) == bool(match[1])
                and abs(other.cy - fig.cy) < (10 if label.token == "CENTRALRESERVE" else 3.6) * h
                and 2.5 * h < abs(other.cx - fig.cx) < 27 * h
            ]
            if not any(p in {"CARRIAGEWAY", "VERGE", "FOOTWAY", "SLIPROAD"} for p in peers):
                continue
        elif not any(
            other.token in {"CLEARSPAN", "HEADROOM"} and other != label for _, _, other in pairs
        ) and not any(
            w.token in {"BRIDGE", "ELEVATION", "UNDERPASS", "SECTION", "CULVERT"} for w in words
        ):
            continue
        if kind == "clearance" and any(
            w.token == "ENVELOPE" and abs(w.cx - fig.cx) < 5 * h and 0.5 * h < w.cy - fig.cy < 2 * h
            for w in words
        ):
            caption = "Headroom envelope"
        explicit = bool(match[1])
        item = candidate(
            kind,
            caption,
            fig,
            match[1] or match[2],
            "m" if explicit else "mm",
            "value" if explicit else "sheet_note",
            "layout",
            note=None if explicit else note,
            ref=label,
        )
        if item:
            yield {
                **item,
                "context": "Printed section annotation. Check the section, limits and issue.",
            }


def _oriented_run(text, raw, start, stop, bounds, rotation, transform):
    """Reject invisible, clipped or non-collinear runs and mismatched angles."""
    import pypdfium2 as pdf

    points = []
    angle = None
    for i in range(start, stop):
        if raw[i].isspace():
            continue
        obj = pdf.raw.FPDFText_GetTextObject(text, i)
        if not obj or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) in {
            pdf.raw.FPDF_TEXTRENDERMODE_CLIP,
            pdf.raw.FPDF_TEXTRENDERMODE_INVISIBLE,
        }:
            return
        theta = pdf.raw.FPDFText_GetCharAngle(text, i) + math.radians(rotation)
        if not math.isfinite(theta) or (
            angle is not None and abs(math.remainder(theta - angle, math.tau)) > 0.035
        ):
            return
        angle = theta
        try:
            v = Word(raw[i], *transform(text.get_charbox(i, loose=True), bounds, rotation))
        except pdf.PdfiumError:
            return
        if not (
            0 <= v.left < v.right <= 1000
            and 0 <= v.top < v.bottom <= 1000
            and 1 < max(v.height, v.right - v.left) < 30
        ):
            return
        points.append(v)
    if not points or abs(math.remainder(angle, math.tau)) < math.radians(2):
        return
    return points, angle


def _linear(chars, angle, aspect):
    for last, nxt in zip(chars, chars[1:]):
        x, y = nxt.cx - last.cx, (nxt.cy - last.cy) * aspect
        size = max(last.height * aspect, last.right - last.left)
        if not 0.06 * size < x * math.cos(angle) + y * math.sin(angle) < 1.8 * size:
            return False
        if abs(y * math.cos(angle) - x * math.sin(angle)) > 0.35 * size:
            return False
    return True


# Do not join arbitrary consecutive digits in the PDF text stream. The
# diameter symbol, explicit unit and figure must be one contiguous run.
_MARK = re.compile(
    r"(?<![\w.,+±/–-])(?:[1-9]\d{1,4}mm[Ø⌀∅]|[1-9]\d{2,5}(?: +HEADROOM)?)(?![\w.,%±/–-])",
    re.I,
)


def oriented(text, raw, bounds, rotation, transform, aspect):
    """Read sloping pipe codes and vertical dimensions in displayed-page space."""
    for n, m in enumerate(_MARK.finditer(raw)):
        if n >= 512:
            return
        if re.search(
            r"\b(?:min(?:imum)?|max(?:imum)?|nominal|approx|or|to)\.?\s*$",
            raw[max(0, m.start() - 20) : m.start()],
            re.I,
        ) or re.match(
            r" +(?:min(?:imum)?|max(?:imum)?|or|nominal|typ(?:ical)?|approx)\b",
            raw[m.end() : m.end() + 20],
            re.I,
        ):
            continue
        data = _oriented_run(text, raw, *m.span(), bounds, rotation, transform)
        if not data:
            continue
        chars, angle = data
        if m[0][-1] in "Øø⌀∅" and _linear(chars, angle, aspect):
            yield "diameter", join(chars, ""), None
        elif abs(math.remainder(angle + math.pi / 2, math.tau)) < 0.035:
            size = len(m[0].split()[0])
            digits, name = chars[:size], chars[size:]
            if not _linear(digits, angle, aspect):
                continue
            fig = join(digits, "")
            if name:
                if not _linear(name, angle, aspect):
                    continue
                label = join(name, "")
                w = fig.right - fig.left
                if 0.75 * w < label.cx - fig.cx < 1.9 * w and abs(label.cy - fig.cy) < w:
                    yield "clearance", fig, label
            elif len(digits) >= 4:
                yield "unassigned", fig, None


def _underlined(fig, image):
    """Locate ink under a figure and arrowheads on either side. Never scale it."""
    w, h = image.size
    x = round(fig.cx * w / 1000)
    y = round(fig.bottom * h / 1000)
    size = round(fig.height * h / 1000)
    half = round((fig.right - fig.left) * w / 2000)
    search = min(160, x, w - x)
    if not (5 <= size <= 22 and 4 <= half <= 42 and search >= 2 * half and 7 < y < h - 9):
        return
    for offset in (0, 1, -1, 2):
        row = y + offset
        strip = image.crop((x - search, row - 4, x + search, row + 5))
        data = strip.tobytes()

        def shade(a, t):
            return data[(t + 4) * strip.width + search + a]

        if any(shade(i, 0) > 166 for i in range(-half, half + 1)):
            continue
        if any(shade(i, z) < 184 for i in range(-half, half) for z in (3, 4)):
            continue
        ends = []
        for sign in (-1, 1):
            arrows = []
            gaps = 0
            for d in range(half + 4, search - 7):
                if shade(d * sign, 0) > 200:
                    # CAD text masks interrupt a rule. Never bridge a
                    # long blank or accept a line without both arrowheads.
                    gaps += 1
                    if gaps > 1.8 * size:
                        break
                    continue
                # Filled arrow or tick beside the centreline. A single dark
                # crossing cannot by itself witness a dimension.
                if (
                    all(shade((d + i) * sign, 0) < 40 for i in range(5))
                    and sum(
                        min(shade((d + i) * sign, -1), shade((d + i) * sign, 1)) < 110
                        for i in range(5)
                    )
                    >= 4
                ):
                    arrows.append(d + 5)
            ends.append(arrows)
        for left in ends[0]:
            for right in ends[1]:
                if abs(left - right) < max(3, 0.08 * left):
                    return [
                        round((x - left) * 1000 / w),
                        round(row * 1000 / h),
                        round((x + right) * 1000 / w),
                        round(row * 1000 / h),
                    ]


def geometry(oblique, words, note, image, existing, candidate):
    """Preserve orientation and prefer a specific caption to any anonymous rule."""
    general = note and note["unit"] == "mm" and note["method"] == "layout"
    for kind, fig, label in oblique:
        if kind == "diameter":
            item = candidate(
                kind, "Diameter symbol", fig, fig.text[:-3], "mm", "value", "layout", ref=fig
            )
            if item:
                yield {
                    **item,
                    "context": "Angled diameter label. Check the pipe run on the original.",
                }
        elif general and kind == "clearance" and _clear(fig, words, vertical=True):
            item = candidate(
                kind, "Headroom", fig, fig.text, "mm", "sheet_note", "layout", note=note, ref=label
            )
            if item:
                yield {
                    **item,
                    "rotate_ccw": 270,
                    "context": "Vertical headroom. Check the section and issue.",
                }
    if (
        not general
        or image is None
        or len(words) > 5000
        or not (
            any(v.token in {"HEADROOM", "BRIDGE", "SLUICE", "UNDERPASS", "CULVERT"} for v in words)
            and any(v.token in {"SECTION", "ELEVATION", "ENVELOPE", "VERGE", "SPAN"} for v in words)
        )
    ):
        return
    vertical = None
    possible = [(v, False) for v in words if re.fullmatch(r"[1-9]\d{3,4}", v.text)]
    possible.extend((v, True) for key, v, _ in oblique if key == "unassigned")
    occupied = [it["bbox"] for it in existing]
    for fig, turn in possible[:90]:
        if any(x - 1 <= fig.cx <= r + 1 and t - 1 <= fig.cy <= b + 1 for x, t, r, b in occupied):
            continue
        if not _clear(fig, words, vertical=turn):
            continue
        if turn:
            rotated = Word(fig.text, 1000 - fig.bottom, fig.left, 1000 - fig.top, fig.right)
            if vertical is None:
                vertical = image.transpose(Image.Transpose.ROTATE_270)
            rule = _underlined(rotated, vertical)
            if not rule:
                continue
            x, y, r, b = rule
            rule = [y, 1000 - r, b, 1000 - x]
        else:
            if any(
                v is not fig
                and abs(v.cy - fig.cy) < 0.5 * fig.height
                and max(fig.left - v.right, v.left - fig.right) < 1.5 * fig.height
                for v in words
            ):
                continue
            rule = _underlined(fig, image)
        if not rule:
            continue
        item = candidate(
            "unassigned",
            "Vertical dimension" if turn else "Horizontal dimension",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
        )
        if item:
            if turn:
                item["rotate_ccw"] = 270
            yield {**item, "line_bbox": rule}
