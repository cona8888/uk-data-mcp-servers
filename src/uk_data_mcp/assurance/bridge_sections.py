"""Printed section dimensions and oblique drainage labels on vector sheets."""

from __future__ import annotations

import math
import re

from PIL import Image

from . import bridge_labels
from .title_block import Word, join

_LIMITS = re.compile(
    r"\b(?:min(?:imum)?|max(?:imum)?|typ(?:ical)?|nom(?:inal)?|approx\w*|"
    r"varies|variable|not|at least|up to|or|except|level|aod|scale|to|tbc|offset|"
    r"indicative|estimated|assumed|subject|circa|tolerance|tolerances)\b|[±<>≤≥~≈%]",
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
    "FOOTWAYCYCLEWAY": ("width", "Footway / cycleway width"),
    "OVERALLWIDTHOFDECK": ("width", "Overall deck width"),
    "BETWEENBEARINGCL": ("span", "Span between bearing centrelines"),
}
_SIZE = re.compile(r"([1-9]\d?(?:\.\d{1,3})?)m|([1-9]\d{2,5})")
_BOUND = re.compile(r"(?:NORTH|SOUTH|EAST|WEST)BOUND")
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_BEFORE_DATE = re.compile(
    rf"\b(?:{_MONTH}\.?|printed(?: +on)?|issued|date(?:d)?|copyright|year|rev(?:ision)?) +$|"
    r"(?:\b\d{1,2}[./-]\d{1,2}[./-]|©\s*)$",
    re.I,
)
_AFTER_DATE = re.compile(r"(?: +\d{1,2}:\d{2}\b|[-/]\d{1,2}[-/]\d{1,2}\b)")


def _date(text, start, end):
    """Exclude document dates from vertical number searches, retaining genuine 2000s."""
    return bool(re.fullmatch(r"(?:18|19|20|21)[0-9]{2}", text[start:end])) and (
        _BEFORE_DATE.search(text[max(0, start - 30) : start]) is not None
        or _AFTER_DATE.match(text[end : end + 20]) is not None
    )


def _clear(fig, words, *, vertical=False):
    h = fig.right - fig.left if vertical else fig.height
    level = None
    for v in words:
        if (
            v is fig
            or abs(v.cy - fig.cy) >= 1.55 * h
            or max(v.left - fig.right, fig.left - v.right) >= 1.32 * h
        ):
            continue
        if not (_LIMITS.search(v.text) or v.text in {"-", "–", "—", "+", "*"}):
            continue
        # A single separate BED / LEVEL or WATER / LEVEL label beside
        # the section can be excluded. Do not search across a crowded grid.
        if level is not None or v.token != "LEVEL" or abs(v.cy - fig.cy) <= 0.5 * h:
            return False
        level = v
    return level is None or any(
        label.token in {"BED", "WATER"}
        and abs(label.cx - level.cx) < 0.7 * h
        and 0.8 * h < level.cy - label.cy < 1.8 * h
        for label in words
    )


def _pairs(rows, note):
    """An aligned caption can sit above, below or beside a number."""
    labels = []
    figures = []
    general = note and note["method"] == "layout" and note["unit"] == "mm"
    for row in rows:
        if len(row) > 32:
            continue
        if general and " ".join(w.text.upper() for w in row) in {
            "FOOTWAY / CYCLEWAY",
            "OVERALL WIDTH OF DECK",
            "BETWEEN BEARING CL",
        }:
            labels.append(join(row))
            continue
        for i, word in enumerate(row):
            if not 1.6 <= word.height <= 18:
                continue
            if (m := _SIZE.fullmatch(word.text)) and (m[1] or general):
                figures.append((word, m))
                continue
            if i + 1 < len(row) and re.fullmatch(r"[1-9]\d?\.\d{1,3}", word.text):
                unit = row[i + 1]
                if (
                    unit.text == "m"
                    and -0.10 * word.height < unit.left - word.right < 0.6 * word.height
                    and abs(unit.cy - word.cy) < 0.25 * word.height
                ):
                    value = join([word, unit], "")
                    figures.append((value, _SIZE.fullmatch(value.text)))
                continue
            if _BOUND.fullmatch(word.token) and i + 1 < len(row):
                road = row[i + 1]
                if road.token == "CARRIAGEWAY" and 0 <= road.left - word.right < word.height:
                    labels.append(join([word, road]))
            if word.token in _CAPTIONS and word.text.isalpha():
                labels.append(word)
            elif word.token in {"CENTRAL", "CLEAR", "SLIP"} and i + 1 < len(row):
                other = row[i + 1]
                if (
                    word.token + other.token in _CAPTIONS
                    and 0 <= other.left - word.right < word.height
                ):
                    labels.append(join([word, other]))
    # Multi-line section captions often have the direction or the first
    # half of "central reserve" directly below the value. Preserve all of
    # the caption, including an adjacent route if present.
    words = [w for row in rows for w in row]
    if len(words) > 5000 or len(labels) > 128 or len(figures) > 512:
        return
    stacked = []
    bases = [v for v in words if v.token in {"CARRIAGEWAY", "RESERVE"}]
    if len(bases) > 128:
        return
    for lower in bases:
        h = lower.height
        above = [
            v
            for v in words
            if 0.85 * h < lower.cy - v.cy < 1.75 * h
            and abs(v.cx - lower.cx) < h
            and (v.token == "CENTRAL" if lower.token == "RESERVE" else _BOUND.fullmatch(v.token))
        ]
        if len(above) == 1:
            upper = above[0]
            route = [
                v
                for v in words
                if abs(v.cy - upper.cy) < 0.25 * h
                and 0 <= upper.left - v.right < 0.6 * h
                and re.fullmatch(r"[AM]\d{1,4}", v.text)
            ]
            stacked.append((upper, lower, join([*route, upper, lower])))
    if not labels and not stacked:
        return
    for fig, number in figures:
        h = fig.height
        nearby = []
        for top, bottom, combined in stacked:
            if (
                0.72 < bottom.height / h < 1.36
                and 0.82 < (top.cy - fig.cy) / h < 2.4
                and abs(bottom.cx - fig.cx) < 0.42 * h
                and abs(combined.cx - fig.cx) < 0.50 * h
                and not any(
                    v not in (top, bottom)
                    and abs(v.cx - fig.cx) < 0.95 * h
                    and fig.cy < v.cy < bottom.cy
                    and _LIMITS.search(v.text)
                    for v in words
                )
            ):
                nearby.append(combined)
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
                and 0.82 < abs(cap.cy - fig.cy) / h < (2.1 if cap.token == "VERGE" else 1.8)
                or (before or after)
                and abs(cap.cy - fig.cy) < 0.3 * h
            ):
                nearby.append(cap)
        if len(nearby) == 1:
            yield fig, number, nearby[0]


def _drainage_diameters(words, candidate):
    """Read an aligned '…mm DIAMETER / DRAINAGE PIPE' leader."""
    figures = [v for v in words if re.fullmatch(r"[1-9]\d{1,3}mm", v.text)]
    if len(figures) > 120 or not any(v.token == "DIAMETER" for v in words):
        return
    for fig in figures:
        h = fig.height
        if not (2 <= h <= 14 and _clear(fig, words)):
            continue
        label = [
            v
            for v in words
            if v.token == "DIAMETER"
            and abs(v.cy - fig.cy) < 0.2 * h
            and -0.04 * h < v.left - fig.right < 0.55 * h
        ]
        lower = [
            v
            for v in words
            if v.token == "DRAINAGE"
            and abs(v.left - fig.left) < 0.25 * h
            and 0.9 * h < v.cy - fig.cy < 1.75 * h
        ]
        if len(label) != 1 or len(lower) != 1:
            continue
        end = [
            v
            for v in words
            if v.token == "PIPE"
            and abs(v.cy - lower[0].cy) < 0.2 * h
            and 0 <= v.left - lower[0].right < 0.55 * h
        ]
        if len(end) != 1 or not all(_clear(v, words) for v in (*label, *lower, *end)):
            continue
        item = candidate(
            "diameter",
            "Drainage pipe diameter",
            fig,
            fig.text[:-2],
            "mm",
            "value",
            "layout",
            ref=join([*label, *lower, *end]),
        )
        if item:
            yield item


def _materials(rows, words, candidate):
    """A complete material or anchor legend must name what the figure measures."""
    examined = 0
    for row in rows:
        if not 3 <= len(row) <= 7:
            continue
        text = " ".join(v.text for v in row)
        anchor = re.fullmatch(r"([1-9]\d{1,3})mm DIA(?:METER)?\.? (?:STEEL )?ANCHORS?", text, re.I)
        wall = re.fullmatch(r"([1-9]\d{1,3})mm THICK (?:ASHLAR |FACING )?STONE", text, re.I)
        footing = re.fullmatch(r"EXISTING ([1-9]\d?(?:\.\d{1,3})?)[mM] WIDE", text, re.I)
        if not (anchor or wall or footing):
            continue
        examined += 1
        if examined > 80:
            return
        fig = row[1] if footing else row[0]
        h = fig.height
        if not (1.7 < h < 16 and _clear(fig, words) and _clear(join(row), words)):
            continue
        label = join(row)
        reference = None
        if anchor:
            kind, title, num, unit = "diameter", "Anchor diameter", anchor[1], "mm"
        else:
            lower = [
                v
                for v in words
                if 0.85 * h < v.cy - fig.cy < 1.8 * h and -h < v.left - row[0].left < 11 * h
            ]
            lower.sort(key=lambda v: v.left)
            tokens = [v.token for v in lower]
            if wall and tokens == ["MASONRY", "PIER", "JACKET", "WALL"]:
                kind, title, num, unit = "thickness", "Pier jacket wall thickness", wall[1], "mm"
            elif footing and tokens == ["STONE", "MASONRY", "FOUNDATION"]:
                kind, title, num, unit = (
                    "width",
                    "Existing masonry foundation width",
                    footing[1],
                    "m",
                )
            else:
                continue
            # Preserve a following '(refer to note n)' with the evidence.
            # The note can qualify the measurement. A range such as
            # 'to 200' or a limit is not a cross-reference.
            follow = sorted(
                (
                    v
                    for v in words
                    if 0.85 * h < v.cy - lower[0].cy < 1.65 * h
                    and -h < v.left - lower[0].left < 12 * h
                ),
                key=lambda v: v.left,
            )
            if re.fullmatch(r"\(REFER TO NOTE [1-9]\d?\)", " ".join(v.text for v in follow), re.I):
                reference = join(follow)
            context = words if not reference else [v for v in words if v != follow[1]]
            if not all(_clear(w, context) for w in lower):
                continue
            label = join([*row, *lower, *([reference] if reference else [])])
        item = candidate(kind, title, fig, num, unit, "value", "layout", ref=label)
        if item:
            if reference:
                item["context"] = f"{reference.text} Check this note on the original sheet."
            yield item


def _caption_clear(label, words, h):
    return not any(
        abs(v.cy - label.cy) < 0.5 * h
        and max(label.left - v.right, v.left - label.right) < 2 * h
        and _LIMITS.search(v.text)
        for v in words
    )


def _side_by_side(rows, words, note, candidate):
    """A bridge section may label both footpaths beside the carriageway.

    Require all three complete labels, tightly aligned with their numbers,
    separated from neighbouring notes and on the same level. An anonymous
    number above the series cannot supply a deck width.
    """
    if not note or note["method"] != "layout" or note["unit"] != "mm":
        return
    keys = {w.token for w in words}
    if not (
        {"SECTION", "CARRIAGEWAY"} <= keys
        and keys & {"FOOTPATH", "FOOTWAY", "VERGE"}
        and keys & {"BRIDGE", "VIADUCT", "UNDERBRIDGE", "OVERBRIDGE"}
    ):
        return
    pairs = []
    for row in rows:
        if len(row) != 2:
            continue
        value, name = row
        height = value.height
        if (
            name.token in {"FOOTWAY", "FOOTPATH", "VERGE", "CARRIAGEWAY"}
            and name.text.isalpha()
            and re.fullmatch(r"[1-9]\d{2,4}", value.text)
            and 1.9 <= height <= 15
            and 0.82 * height <= name.height <= 1.18 * height
            and abs(value.cy - name.cy) < 0.16 * height
            and 0.03 * height < name.left - value.right < 0.64 * height
        ):
            pairs.append((value, name))
    if not 3 <= len(pairs) <= 48:
        return
    for value, label in pairs:
        if label.token != "CARRIAGEWAY":
            continue
        h = value.height
        centre = (value.left + label.right) / 2
        nearby = sorted(
            (
                (v, n)
                for v, n in pairs
                if abs(v.cy - value.cy) < 0.24 * h
                and 0.87 * h < v.height < 1.13 * h
                and abs((v.left + n.right) / 2 - centre) < 41 * h
            ),
            key=lambda pair: pair[0].left,
        )
        if (
            len(nearby) != 3
            or nearby[1][0] != value
            or nearby[0][1].token != nearby[2][1].token
            or nearby[0][1].token == "CARRIAGEWAY"
            or min(value.left - nearby[0][1].right, nearby[2][0].left - label.right) < 1.6 * h
        ):
            continue
        captions = [part for pair in nearby for part in pair]
        if any(
            w not in captions
            and abs(w.cy - value.cy) < 0.62 * h
            and captions[0].left - 2 * h < w.cx < captions[-1].right + 2 * h
            for w in words
        ) or any(not _clear(w, words) for w in captions):
            continue
        for fig, name in nearby:
            item = candidate(
                "width",
                f"{name.token.title()} width",
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                note=note,
                ref=name,
            )
            if item:
                yield {
                    **item,
                    "context": "Printed cross-section label. Check side, limits and issue.",
                }


def sections(rows, note, candidate):
    """Widths need a series. Retain the envelope wording on a headroom label."""
    words = [w for row in rows for w in row]
    if len(words) > 5000:
        return
    yield from _drainage_diameters(words, candidate)
    yield from _materials(rows, words, candidate)
    yield from _side_by_side(rows, words, note, candidate)
    yield from bridge_labels.read(rows, words, note, candidate)
    pairs = list(_pairs(rows, note))
    if not pairs or len(pairs) > 160:
        return
    # A qualifier on a caption can apply to the series, even just outside
    # the label cell. A clear caption with a qualified figure still helps
    # identify the section layout. Never report the qualified figure.
    pairs = [
        (fig, match, label)
        for fig, match, label in pairs
        if _caption_clear(label, words, fig.height)
    ]
    for fig, match, label in pairs:
        kind, caption = _CAPTIONS.get(label.token, _CAPTIONS["CARRIAGEWAY"])
        h = fig.height
        if not _clear(fig, words) or not _clear(label, words):
            continue
        # A level under a band of unrelated place labels is not a width.
        if kind == "width":
            peers = [
                item.token
                for other, m, item in pairs
                if other != fig
                and (item.token != label.token or match[1] and label.token == "CARRIAGEWAY")
                and bool(m[1]) == bool(match[1])
                and abs(other.cy - fig.cy) < (10 if label.token == "CENTRALRESERVE" else 3.6) * h
                and 2.5 * h
                < abs(other.cx - fig.cx)
                < (
                    36
                    if match[1]
                    and label.token == "CARRIAGEWAY"
                    and abs(other.cy - fig.cy) < 0.4 * h
                    else 27
                )
                * h
            ]
            if not any(
                p.endswith("CARRIAGEWAY")
                or p in {"VERGE", "FOOTWAY", "SLIPROAD", "FOOTWAYCYCLEWAY"}
                for p in peers
            ) and not (
                label.token == "CARRIAGEWAY"
                and not match[1]
                and any(v.token == "SECTION" for v in words)
                and any(
                    v.token in {"FOOTWAYCYCLEWAY", "FOOTWAY", "VERGE", "HARDSTRIP"}
                    and abs(v.cy - label.cy) < 0.4 * h
                    and 4 * h < abs(v.cx - label.cx) < 34 * h
                    and _caption_clear(v, words, h)
                    for v in words
                )
            ):
                continue
        elif not any(
            other.token in {"CLEARSPAN", "HEADROOM"} and other != label for _, _, other in pairs
        ) and not any(
            w.token in {"BRIDGE", "ELEVATION", "UNDERPASS", "SECTION", "CULVERT", "FOOTBRIDGE"}
            for w in words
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


def _sloping_captions(text, raw, bounds, rotation, transform, aspect):
    """Read whole sloping lines, preserving approximation and span direction."""
    pattern = re.compile(
        r"(?:^|[\r\n]) *(?:Span +(~\d{1,3}\.\d{1,3}) +\((Square|Skew)\)|"
        r"([1-9]\d?(?:\.\d{1,3})?m) +clearance +for +construction) *(?=[\r\n]|$)",
        re.I,
    )
    for i, m in enumerate(pattern.finditer(raw)):
        if i >= 18:
            return
        line = m[0].strip()
        start = m.start() + len(m[0]) - len(m[0].lstrip())
        run = _oriented_run(text, raw, start, start + len(line), bounds, rotation, transform)
        if not run:
            continue
        chars, angle = run
        if not (
            math.radians(3) < abs(math.remainder(angle, math.tau)) < math.radians(72)
            and _linear(chars, angle, aspect)
        ):
            continue
        if re.search(
            r"\b(?:max(?:imum)?|min(?:imum)?|not|variable|nominal|or)\.?\s*$",
            raw[max(0, start - 22) : start],
            re.I,
        ):
            continue
        if m[1]:
            yield "angled_" + m[2].lower(), join(chars[4 : 4 + len(m[1])], ""), join(chars, "")
        else:
            yield "construction_clearance", join(chars[: len(m[3])], ""), join(chars, "")


def _sloping_widths(text, raw, bounds, rotation, transform, aspect):
    """Side-by-side strips in a plan. Both figures and both labels must align."""
    pair = re.compile(
        r"(?<![\w.,+±/–-])([1-9]\d{3}) +(F/W|FOOTWAY|VERGE) +"
        r"([1-9]\d{3}) +(F/W|FOOTWAY|VERGE)(?![\w/–-])",
        re.I,
    )
    for j, m in enumerate(pair.finditer(raw)):
        if j >= 10:
            break
        if (m[2].upper() == "VERGE") == (m[4].upper() == "VERGE") or re.search(
            r"\b(?:max\w*|min\w*|not|var\w*|est\w*|nominal|approx\w*|or)\.?\s*$",
            raw[max(0, m.start() - 25) : m.start()],
            re.I,
        ):
            continue
        runs = [
            _oriented_run(text, raw, *m.span(i), bounds, rotation, transform) for i in range(1, 5)
        ]
        if not all(runs):
            continue
        angle = math.remainder(runs[0][1], math.tau)
        if not math.radians(10) < abs(angle) < math.radians(70) or any(
            abs(math.remainder(a - angle, math.tau)) > 0.02 or not _linear(chars, a, aspect)
            for chars, a in runs
        ):
            continue
        u, v = math.cos(angle), math.sin(angle)
        parts = [join(chars, "") for chars, _ in runs]
        positions = [(p.cx * u + p.cy * aspect * v, p.cy * aspect * u - p.cx * v) for p in parts]
        (a, b), (x, y), (c, d), (z, t) = positions
        size = max(runs[0][0][0].height * aspect, runs[0][0][0].right - runs[0][0][0].left)
        if not (
            2 < size < 10
            and max(abs(x - a), abs(z - c), abs(d - b), abs(t - y)) < 0.4 * size
            and 0.8 < (y - b) / size < 2.1
            and 0.8 < (t - d) / size < 2.1
            and 2.5 < abs(a - c) / size < 20
        ):
            continue
        yield "angled_width", parts[0], parts[1]
        yield "angled_width", parts[2], parts[3]


def oriented(text, raw, bounds, rotation, transform, aspect):
    """Read sloping pipe codes and vertical dimensions in displayed-page space."""
    from .qualified_bridge import minima

    yield from minima(text, raw, bounds, rotation, transform, aspect)
    yield from _sloping_captions(text, raw, bounds, rotation, transform, aspect)
    yield from _sloping_widths(text, raw, bounds, rotation, transform, aspect)
    for index, match in enumerate(
        re.finditer(r"(?<![\w.,+±/–-])([1-9]\d{2,4}mm) +HEADROOM +ENVELOPE(?![\w-])", raw, re.I)
    ):
        if index >= 32:
            break
        data = _oriented_run(text, raw, *match.span(), bounds, rotation, transform)
        if not data:
            continue
        chars, angle = data
        if abs(math.remainder(angle + math.pi / 2, math.tau)) > 0.035 or not _linear(
            chars, angle, aspect
        ):
            continue
        if re.search(
            r"\b(?:min(?:imum)?|max(?:imum)?|nominal|approx)\.?\s*$",
            raw[max(0, match.start() - 16) : match.start()],
            re.I,
        ):
            continue
        count = len(match[1])
        yield "envelope", join(chars[:count], ""), join(chars[count:], "")
    for idx, match in enumerate(
        re.finditer(r"\bPARAPET +HEIGHT +([1-9]\d{2,3})(?![\w.,%±/–-])", raw, re.I)
    ):
        if idx >= 20:
            break
        if re.search(
            r"\b(?:min(?:imum)?|max(?:imum)?|nominal|approx)\.?\s*$",
            raw[max(0, match.start() - 20) : match.start()],
            re.I,
        ):
            continue
        data = _oriented_run(text, raw, *match.span(), bounds, rotation, transform)
        if not data:
            continue
        chars, angle = data
        size = len(match[1])
        letters, digits = chars[:-size], chars[-size:]
        if (
            abs(math.remainder(angle + math.pi / 2, math.tau)) > 0.035
            or not _linear(letters, angle, aspect)
            or not _linear(digits, angle, aspect)
        ):
            continue
        name, fig = join(letters, ""), join(digits, "")
        w = fig.right - fig.left
        if 0.7 * w < name.cx - fig.cx < 2.2 * w and abs(name.cy - fig.cy) < w:
            yield "height", fig, name
    for n, m in enumerate(_MARK.finditer(raw)):
        if n >= 512:
            return
        if _date(raw, *m.span()):
            continue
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
            elif len(digits) == 3:
                # A short bare number is useful only with positive proof
                # of the two dimension arrows around a section opening.
                yield "short", fig, None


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
        if (
            kind in ("angled_square", "angled_skew")
            and note
            and note["unit"] == "m"
            and note["method"] == "layout"
        ):
            name = "Approximate " + kind.split("_")[1] + " span"
            if item := candidate(
                "span", name, fig, fig.text[1:], "m", "sheet_note", "layout", ref=label, note=note
            ):
                yield {
                    **item,
                    "context": "Approximate span on a sloping dimension line. Check the span direction on the original.",
                }
        elif (
            general
            and kind == "angled_width"
            and {"PLAN", "SECTION", "VERGE"} <= {w.token for w in words}
        ):
            if item := candidate(
                "width",
                label.text + " width on plan",
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                ref=label,
                note=note,
            ):
                yield {
                    **item,
                    "context": "Printed on an inclined line. Verify the limits of the strip on plan.",
                }
        elif kind == "construction_clearance":
            if item := candidate(
                "clearance",
                "Construction clearance",
                fig,
                fig.text[:-1],
                "m",
                "value",
                "layout",
                ref=label,
            ):
                yield {
                    **item,
                    "context": "Construction clearance. Check the feature and the continuation of the note on the drawing.",
                }
        elif kind == "diameter":
            item = candidate(
                kind, "Diameter symbol", fig, fig.text[:-3], "mm", "value", "layout", ref=fig
            )
            if item:
                yield {
                    **item,
                    "context": "Angled diameter label. Check the pipe run on the original.",
                }
        elif kind == "envelope" and _clear(fig, words, vertical=True):
            item = candidate(
                "clearance",
                "Headroom envelope",
                fig,
                fig.text[:-2],
                "mm",
                "value",
                "layout",
                ref=label,
            )
            if item:
                yield {
                    **item,
                    "rotate_ccw": 270,
                    "context": "Printed headroom envelope. Verify actual clearance separately.",
                }
        elif general and kind == "minimum" and _clear(fig, words, vertical=True):
            state = next(
                (
                    v.capitalize() + " "
                    for v in label.text.split()
                    if v.upper() in {"PROPOSED", "EXISTING"}
                ),
                "",
            )
            item = candidate(
                "clearance",
                (state + "minimum headroom").capitalize(),
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                note=note,
                ref=label,
            )
            if item:
                yield {
                    **item,
                    "rotate_ccw": 270,
                    "context": "Drawing minimum. Check whether this is an existing or proposed section. Verify actual clearance separately.",
                }
        elif general and kind in {"clearance", "height"} and _clear(fig, words, vertical=True):
            item = candidate(
                kind,
                "Headroom" if kind == "clearance" else "Parapet height",
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                note=note,
                ref=label,
            )
            if item:
                yield {
                    **item,
                    "rotate_ccw": 270,
                    "context": "Vertical callout. Check the section and issue.",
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
            # Border lines under a vertical printer's timestamp can resemble
            # a dimension rule. A plain vertical number at the trim is too
            # ambiguous to use. This does not suppress captioned dimensions.
            if fig.left < 25 or fig.right > 975:
                continue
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
