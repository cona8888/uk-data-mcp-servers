"""Find printed positions to check on native bridge and road PDFs.

No OCR, pixel measurements, dimension interpolation, file names or project
identifiers. Every returned value has its own text, unit basis and location.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from . import _bridge_layout as layout
from .assurance import dimensions as dim
from .assurance.section_callouts import _clear
from .assurance.title_block import Word, join, lines

_FIGURE = re.compile(r"([1-9][0-9]{0,5}(?:\.[0-9]{1,3})?|0\.[0-9]{1,3})(mm|m)?", re.I | re.ASCII)
_SUPPORT = re.compile(r"A[12WENS]|P(?:[1-9][0-9]?)?")
_OPPOSITE = {"AW": "AE", "AE": "AW", "AN": "AS", "AS": "AN", "A2": "A1", "A1": "A2"}
_MAX_FIGURES = 48


def _single(options):
    return options[0] if len(options) == 1 else None


def _clean(layer, word, angle=0):
    """Require separation from text at a different orientation as well."""
    box = layout.displayed(word, angle)
    if not layer.clear(box):
        return False
    return not any(
        min(box.right, w.right) >= max(box.left, w.left) - 0.4
        and min(box.bottom, w.bottom) >= max(box.top, w.top) - 0.4
        for turn, words in layer.words.items()
        if turn != angle
        for v in words
        for w in [layout.displayed(v, turn)]
    )


def _candidate(layer, note, number, label, kind, context, *, angle=0):
    match = _FIGURE.fullmatch(number.text)
    if not match or not _clean(layer, number, angle) or not layer.clear(*label):
        return
    explicit = match[2]
    if not explicit and (not note or layer.hidden):
        return
    # Some proposed changes are printed as grey overlays. Only use those
    # in explicitly unit-labelled road sections. Keep the warning visible.
    shaded = layer.translucent(layout.displayed(number, angle)) or any(
        layer.translucent(w) for w in label
    )
    if shaded and (kind != "width" or not explicit):
        return
    unit = explicit.lower() if explicit else note["unit"]
    item = dim._candidate(
        kind,
        context,
        layout.displayed(number, angle),
        match[1],
        unit,
        "value" if explicit else "sheet_note",
        "layout",
        note=None if explicit else note,
        ref=join(label),
    )
    if item:
        item["text_rotation"] = angle
        if shaded:
            item["translucent_text"] = True
        if layer.hidden:
            item["mixed_text"] = True
    return item


def _labels(words, first, last, *, below):
    """Locate the closest relevant view caption under this group, in the same column."""
    centre = (first.cx + last.cx) / 2
    radius = (last.cx - first.cx) / 2
    captions = [
        w
        for w in words
        if w.text in {"SECTION", "PLAN", "ELEVATION", "DETAIL", "END", "SCALE"}
        and below < w.cy < below + 410
        and w.height >= 0.8 * first.height
        and abs(w.cx - centre) < max(35, radius * 0.83)
    ]
    first_row = min((w.cy for w in captions), default=0)
    return _single([w for w in captions if w.cy < first_row + w.height * 0.5])


def _matched_values(layer, axes, y_min, y_max):
    """Require one complete row of clear numbers between consecutive markers."""
    words = layer.words[0]
    groups = []
    for a, b in zip(axes, axes[1:]):
        if b.cx - a.cx < 6 * min(a.height, b.height):
            return
        candidates = [
            v
            for v in words
            if y_min <= v.cy <= y_max
            and abs(v.cx - (a.cx + b.cx) / 2) <= 1.1 * v.height
            and _FIGURE.fullmatch(v.text)
        ]
        if not (
            (fig := _single(candidates))
            and 2 <= fig.height <= 18
            and re.fullmatch(r"[1-9][0-9]{3,5}", fig.text)
            and _clear([fig], words)
            and _unqualified(fig, words)
        ):
            return
        groups.append(fig)
    if groups and all(
        abs(value.cy - groups[0].cy) < 0.46 * groups[0].height
        and 0.72 < value.height / groups[0].height < 1.32
        for value in groups
    ):
        return groups


def _unqualified(fig, words):
    """Do not lose a nearby sign, basis or limit when a caption is wrapped."""
    return not any(
        abs(v.cy - fig.cy) < 2.15 * fig.height
        and max(v.left - fig.right, fig.left - v.right) < 1.2 * fig.height
        and (
            v.token
            in {
                "SKEW",
                "SQ",
                "SQUARE",
                "REDUCED",
                "VARIABLE",
                "VARIES",
                "VARYING",
                "MIN",
                "MAX",
                "NOMINAL",
                "MINIMUM",
                "MAXIMUM",
                "APPROXIMATE",
                "TBC",
                "NOT",
                "LESS",
                "TYPICAL",
                "DESIGN",
            }
            or re.search(r"[±≤≥+<>%*/~−]|^=$", v.text)
            or (v.text == "-" and abs(v.cy - fig.cy) < 0.65 * fig.height)
        )
        for v in words
        if v != fig
    )


def _short_supports(layer, note):
    """A1/A2 or compass abutments with an optional consecutive run of piers."""
    words = layer.words[0]
    labels = [w for w in words if _SUPPORT.fullmatch(w.text) and w.cy < 900]
    tokens = {w.text for w in words}
    if not 2 <= len(labels) <= 64 or not (
        "ABUTMENT" in tokens or {"DECK", "PILES", "BRIDGE"} <= tokens
    ):
        return
    views = []
    for axes in lines(labels, tolerance=0.32):
        if not 2 <= len(axes) <= 16 or not all(_clean(layer, w) for w in axes):
            continue
        start, end = axes[0], axes[-1]
        h = start.height
        if _OPPOSITE.get(start.text) != end.text or any(
            not 0.78 <= w.height / h <= 1.25 for w in axes
        ):
            continue
        piers = [w.text for w in axes[1:-1]]
        numbered = [f"P{i}" for i in range(1, len(piers) + 1)]
        if piers != numbered and piers != numbered[::-1] and piers != ["P"]:
            continue
        if (
            start.text in ("A1", "A2")
            and piers
            and piers != (numbered if start.text == "A1" else numbered[::-1])
        ):
            continue
        # An unreadable or missing support could make a longer span look
        # complete. Decline additional or broken labels on the same line.
        if any(
            start.cx < v.cx < end.cx
            and abs(v.cy - start.cy) < 0.46 * h
            and v not in axes
            and re.fullmatch(r"[AP][0-9?A-Z.-]{0,3}", v.text)
            for v in words
        ):
            continue
        # A bare P may be the top of a stacked P / 1 label. Require the
        # separate pier caption rather than guessing what that digit was.
        if piers == ["P"] and not any(
            w.text == "PIER"
            and abs(w.cx - axes[1].cx) < 3 * h
            and start.cy < w.cy < start.cy + 5 * h
            for w in words
        ):
            continue
        values = _matched_values(layer, axes, start.cy + 0.55 * h, start.cy + min(65, 6.5 * h))
        if not values:
            continue
        caption = _labels(words, start, end, below=values[0].cy)
        if not caption or caption.text not in {"PLAN", "ELEVATION"} or not _clean(layer, caption):
            continue
        # Corroborate the view with structural labels. An isolated plan
        # can contain skew or square offsets instead of a span row.
        local = [
            w
            for w in words
            if start.cx - 6 * h < w.cx < end.cx + 6 * h and start.cy < w.cy < caption.cy
        ]
        if caption.text == "ELEVATION" and not any(
            w.text in {"PILES", "ABUTMENT", "GIRDER", "PIER", "BEAM", "DECK"} for w in local
        ):
            continue
        views.append((axes, values, caption, local))
    for axes, values, caption, local in views:
        extra = []
        if caption.text == "PLAN":
            spans = []
            for value in values:
                span = _single(
                    [
                        w
                        for w in local
                        if w.text == "SPAN"
                        and abs(w.cx - value.cx) <= value.height
                        and 0.7 * value.height < w.cy - value.cy < 2.5 * value.height
                    ]
                )
                if span:
                    spans.append(span)
            if len(spans) == len(values):
                extra.extend(spans)
            elif not spans and len(axes) == 2:
                # Require exactly the same printed interval in a labelled
                # elevation. Never use a solitary plan value on its own.
                if not any(
                    view.text == "ELEVATION"
                    and [w.text for w in markers] == [w.text for w in axes]
                    and [w.text for w in other] == [w.text for w in values]
                    for markers, other, view, _ in views
                ):
                    continue
            else:
                continue
        group = []
        for a, b, value in zip(axes[:-1], axes[1:], values, strict=True):
            left, right = ("pier" if w.text == "P" else w.text for w in (a, b))
            context = f"{caption.text.title()} span between {left} and {right}"
            below = [
                w
                for w in local
                if 0.5 < (w.cy - value.cy) / value.height < 3.25
                and abs(w.cx - value.cx) < 5 * value.height
            ]
            basis = []
            if [w.text for w in sorted(below, key=lambda w: (round(w.cy), w.left))] == [
                "CENTRE",
                "TO",
                "CENTRE",
                "PILES",
                "ABUTMENT",
            ]:
                basis = below
                context += " (pile centres)"
            group.append(
                _candidate(layer, note, value, [a, b, caption, *extra, *basis], "span", context)
            )
        if all(group):
            yield from group


def _pier_rows(layer, note):
    """Upright dimensions with perpendicular pier names and a section caption."""
    words = layer.words[0]
    captions = []
    for row in dim._segments(words):
        for i, w in enumerate(row[:-1]):
            if w.text == "CENTRELINE" and row[i + 1].text == "SECTION":
                captions.append(row[i:])
    if len(captions) != 1:
        return
    title = captions[0]
    if not layer.clear(*title):
        return
    for angle in (90, 270):
        axes = []
        for row in lines(layer.words[angle], tolerance=0.35):
            for i, w in enumerate(row):
                if w.text == "ABUTMENT":
                    axes.append((layout.displayed(w, angle), "abutment"))
                elif w.text == "PIER":
                    if i + 1 == len(row) or not re.fullmatch(r"[0-9]{1,3}", row[i + 1].text):
                        return
                    num = row[i + 1]
                    if not 0 <= num.left - w.right <= 1.6 * w.height:
                        return
                    axes.append((layout.displayed(join([w, num]), angle), num.text))
        if not 3 <= len(axes) <= 16:
            continue
        axes.sort(key=lambda pair: pair[0].cx)
        markers, labels = zip(*axes, strict=True)
        ids = [int(n) for n in labels if n.isdigit()]
        if (
            "abutment" in labels[1:-1]
            or len(ids) < 2
            or not (
                all(j - i == 1 for i, j in zip(ids, ids[1:]))
                or all(j - i == -1 for i, j in zip(ids, ids[1:]))
            )
            or not layer.clear(*markers)
            or max(m.cy for m in markers) - min(m.cy for m in markers) > 24
        ):
            continue

        # Check the first and last labels against the complete view title.
        def endpoint(n):
            return f"PIER {n}" if n.isdigit() else r"(?:(?:NORTH|EAST|SOUTH|WEST) )?ABUTMENT"

        if not re.fullmatch(
            f"{endpoint(labels[0])} TO {endpoint(labels[-1])}",
            join(title[2:]).text if len(title) > 2 else "",
        ):
            continue
        # Printed numbers sit alongside the vertical text. The support
        # extent is its displayed width here, independent of text length.
        axes_x = [
            Word(
                w.text,
                w.left,
                w.cy - (w.right - w.left) / 2,
                w.right,
                w.cy + (w.right - w.left) / 2,
            )
            for w in markers
        ]
        y = sum(w.cy for w in axes_x) / len(axes_x)
        values = _matched_values(layer, axes_x, y - 23, y + 31)
        if not values or not 0 < title[0].cy - values[0].cy < 430:
            continue
        group = []
        for i, value in enumerate(values):
            a, b = [f"pier {n}" if n.isdigit() else n for n in labels[i : i + 2]]
            group.append(
                _candidate(
                    layer,
                    note,
                    value,
                    [markers[i], markers[i + 1], title[0], title[1]],
                    "span",
                    f"Centreline section span between {a} and {b}",
                )
            )
        if all(group):
            yield from group


_MIN = r"(?:MINIMUM|MIN[.]?|\(MIN[.]?\))"
_CLEARANCE = (
    (rf"{_MIN} # CLEARANCE ENVELOPE", "Minimum clearance envelope"),
    (rf"{_MIN} # CLEARANCE", "Minimum clearance"),
    (rf"# {_MIN} CLEARANCE", "Minimum clearance"),
    (rf"# {_MIN} FREEBOARD", "Minimum freeboard"),
    (r"# FREEBOARD CLEARANCE AVAILABLE", "Available freeboard"),
    (r"# HEADROOM CLEARANCE", "Headroom clearance"),
    (rf"{_MIN} HEADROOM (?:= )?# \(HIGH LOAD ROUTE\)", "Minimum headroom (high load route)"),
    (rf"{_MIN} HEADROOM (?:= )?#", "Minimum headroom"),
)


def _phrases(words, angle):
    """Read up to three complete lines. Never drop an adjacent formula."""
    segments = []
    for row in lines(words, tolerance=0.33):
        group = []
        for w in row:
            if group and w.left - group[-1].right > (1.15 if angle else 0.8) * w.height:
                segments.append(group)
                group = []
            group.append(w)
        if group:
            segments.append(group)
    for lead in segments:
        if not (
            1 <= len(lead) <= 4
            and (
                any(_FIGURE.fullmatch(w.text) for w in lead)
                or re.fullmatch(_MIN, lead[0].text.upper())
            )
        ):
            continue
        head = join(lead)
        h = head.height
        if not 2.4 <= h <= 17:
            continue
        group = lead[:]
        anchor = head
        for _ in range(2):
            nearby = [
                row
                for row in segments
                if 0.66 * h < row[0].cy - anchor.cy < 2.1 * h
                and 0.73 * h < row[0].height < 1.33 * h
                and row[0].left < anchor.right + h
                and row[-1].right > anchor.left - h
            ]
            if not nearby:
                break
            if len(nearby) != 1:
                group = []
                break
            row = nearby[0]
            anchor = join(row)
            if min(abs(anchor.cx - head.cx), abs(anchor.left - head.left)) > 1.05 * h:
                group = []
                break
            group.extend(row)
        if any(w.token in {"HEADROOM", "FREEBOARD", "CLEARANCE"} for w in group):
            box = join(group)
            if any(
                v not in group
                and box.top - 1.55 * h < v.cy < box.bottom + 1.55 * h
                and max(v.left - box.right, box.left - v.right) < 2.75 * h
                and (
                    max(v.left - box.right, box.left - v.right) < 1.8 * h
                    or v.token
                    in {
                        "TBC",
                        "TYP",
                        "NOMINAL",
                        "NOM",
                        "TYPICAL",
                        "APPROX",
                        "VAR",
                        "VARIABLE",
                        "DESIGN",
                        "EXISTING",
                        "REDUCED",
                        "MAXIMUM",
                        "MAX",
                        "MINIMUM",
                        "MIN",
                        "VARIES",
                        "TO",
                        "PLUS",
                        "LESS",
                        "HIGH",
                        "LOAD",
                        "ROUTE",
                        "NOT",
                        "OR",
                        "ONLY",
                        "ASSUMED",
                        "PROPOSED",
                        "APPROXIMATE",
                        "ENVELOPE",
                        "AVAILABLE",
                    }
                    or re.search(r"[+±≈≤≥*%/<>~−×÷]|^[-=]$", v.text)
                )
                for v in words
            ):
                continue
            yield group


def _unobscured(layer, group, angle):
    """Check spaces between words and room for a missing sign or qualifier."""
    box = join(group)
    h = group[0].height
    margin = Word(
        "", box.left - 2.75 * h, box.top - 1.55 * h, box.right + 2.75 * h, box.bottom + 1.55 * h
    )
    return layer.clear(layout.displayed(margin, angle))


def _clearances(layer, note):
    for angle, words in layer.words.items():
        if not any(w.text.upper() in {"CLEARANCE", "FREEBOARD", "HEADROOM"} for w in words):
            continue
        for group in _phrases(words, angle):
            parts = [
                "#"
                if _FIGURE.fullmatch(w.text)
                else "= #"
                if w.text.startswith("=") and _FIGURE.fullmatch(w.text[1:])
                else w.text.upper()
                for w in group
            ]
            description = next(
                (label for pattern, label in _CLEARANCE if re.fullmatch(pattern, " ".join(parts))),
                None,
            )
            if not description or not _clear(group, words) or not _unobscured(layer, group, angle):
                continue
            index = next(i for i, part in enumerate(parts) if part in ("#", "= #"))
            value = group[index]
            if value.text.startswith("="):
                # Keep the box of the entire printed token. Never estimate a
                # character position from its neighbours or the font width.
                value = replace(value, text=value.text[1:])
            if not re.search("[mM]", value.text) and not re.fullmatch(
                "[1-9][0-9]{2,4}", value.text
            ):
                continue
            if not all(_clean(layer, w, angle) for w in group):
                continue
            label = [layout.displayed(v, angle) for i, v in enumerate(group) if i != index]
            if hit := _candidate(layer, note, value, label, "clearance", description, angle=angle):
                yield hit


def _clearance_notes(layer):
    """Full captions and requirements, including which side of the bridge."""
    words = layer.words[0]
    for row in dim._segments(words):
        if not 3 <= len(row) <= 22 or not any(w.token in {"CLEARANCE", "HEADROOM"} for w in row):
            continue
        value = _single(
            [w for w in row if _FIGURE.fullmatch(w.text) and w.text.lower().endswith("m")]
        )
        if not value or not _clean(layer, join(row)) or not _unobscured(layer, row, 0):
            continue
        text = " ".join("#" if w is value else w.text.upper() for w in row)
        internal = re.fullmatch(
            r"# INTERNAL HEADROOM(?:, ([0-9]{1,2}(?:\.[0-9]{1,2})?) DEGREES? SLOPE)?", text
        )
        opening = re.fullmatch(
            r"(?:[0-9]{1,2}\. )?MINIMUM CLEARANCE BETWEEN (?:BRIDGE )?SOFFIT AND "
            r"(CHANNEL|RIVER|STREAM) BED (?:TO BE (?:MINIMUM )?|= )# "
            r"ON (?:THE )?(UPSTREAM|DOWNSTREAM) SIDE(?: OF THE BRIDGE)?\.",
            text,
        )
        if internal:
            context = "Internal headroom"
            if internal[1]:
                context += f" ({internal[1]} degree slope)"
        elif opening:
            context = (
                f"Minimum soffit clearance over {opening[1].lower()} bed ({opening[2].lower()})"
            )
        else:
            continue
        box = join(row)
        h = value.height
        if any(
            v not in row
            and abs(v.cy - value.cy) < h * 0.6
            and max(v.left - box.right, box.left - v.right) < 3 * h
            for v in words
        ):
            continue
        if item := _candidate(layer, None, value, [box], "clearance", context):
            yield item


def _separations(layer):
    """Require a metric separation callout within a labelled road section."""
    words = layer.words[0]
    rows = list(dim._segments(words))
    titles = [join(row[:2]) for row in rows if [w.text for w in row[:2]] == ["TYPICAL", "SECTION"]]
    if not 1 <= len(titles) <= 16:
        return
    for row in rows:
        if len(row) != 2 or row[1].text != "SEPARATION":
            continue
        value, name = row
        h = value.height
        if not (
            2.5 <= h <= 13
            and re.fullmatch(r"(?:0|[1-9][0-9]?)(?:\.[0-9]{1,3})?m", value.text)
            and 0 < name.left - value.right < 0.65 * h
            and _clear(row, words)
            and _unqualified(value, words)
            and _unqualified(name, words)
            and _unobscured(layer, row, 0)
        ):
            continue
        title = _single(
            [
                t
                for t in titles
                if abs(t.cx - value.cx) < 24 * h
                and 8 * h < t.cy - value.cy < 50 * h
                and h <= t.height < 3 * h
            ]
        )
        context = [
            v
            for v in words
            if abs(v.cx - name.cx) < 10 * h
            and abs(v.cy - value.cy) < 4 * h
            and v.text in {"CARRIAGEWAY", "FOOTWAY", "CYCLEWAY", "VERGE"}
        ]
        if (
            not title
            or "CARRIAGEWAY" not in {w.text for w in context}
            or len({w.text for w in context}) < 2
            or not all(_clean(layer, v) for v in [name, title, *context])
        ):
            continue
        if item := _candidate(layer, None, value, [name], "width", "Section separation width"):
            yield item


_COLUMN = re.compile(
    r"(?:(?:PROPOSED|EXISTING) )?(?:FOOTWAY|VERGE|SEPARATOR|ISLAND|SHARED USE PATH|BUS LANE|"
    r"2 WAY CYCLE TRACK|CYCLE TRACK|ISLAND/ HARD SURFACE|GHOST ISLAND|"
    r"(?:NORTH|SOUTH|EAST|WEST)BOUND (?:(?:LEFT TURN |RIGHT TURN )?CARRIAGEWAY|BUS[- ](?:LANE|STOP)))"
)


def _columns(layer):
    """Match individual metric labels in a typical cross-section view."""
    words = layer.words[0]
    titles = []
    for row in dim._segments(words):
        for i in range(len(row) - 2):
            labels = row[i : i + 3]
            if [w.text.upper() for w in labels] == ["TYPICAL", "CROSS", "SECTION"]:
                titles.append(join(labels))
    if not 1 <= len(titles) <= 16:
        return
    groups = {title: [] for title in titles if layer.clear(title)}
    for fig in words:
        h = fig.height
        if not (2.5 <= h <= 13 and re.fullmatch(r"(?:0|[1-9][0-9]?)(?:\.[0-9]{1,3})?m", fig.text)):
            continue
        title = _single(
            [
                v
                for v in groups
                if abs(v.cx - fig.cx) < 36 * h
                and 7 * h < v.cy - fig.cy < 49 * h
                and 1 <= v.height / h <= 3
            ]
        )
        if not title:
            continue
        labels = []
        for line in lines(
            [
                w
                for w in words
                if abs(w.cx - fig.cx) < 2.22 * h and 0.48 * h < w.cy - fig.cy < 5.7 * h
            ],
            tolerance=0.32,
        ):
            anchor = join(line)
            if (
                abs(anchor.cx - fig.cx) > 0.45 * h
                or not 0.73 * h < anchor.height < 1.4 * h
                or not 0.7 * h < anchor.cy - (labels[-1].cy if labels else fig.cy) < 1.85 * h
            ):
                labels = []
                break
            labels.extend(line)
        text = " ".join(w.text.upper() for w in labels)
        if (
            not _COLUMN.fullmatch(text)
            or not _clear([fig, *labels], words)
            or not all(_clean(layer, w) for w in labels)
        ):
            continue
        wording = text.capitalize().replace("bus-lane", "bus lane").replace("2 way", "two-way")
        wording = wording.replace("Island/ hard surface", "Island or hard surface")
        item = _candidate(layer, None, fig, labels, "width", wording + " width")
        if item:
            groups[title].append(item)
    for group in groups.values():
        # A single labelled item elsewhere on a site plan is not a section.
        if 3 <= len(group) <= 20 and any("carriageway" in m["label"] for m in group):
            yield from group


def _at_column(layer, name, square):
    """Read one component centred over its label or with an explicit SQ suffix."""
    words = layer.words[0]
    h = name.height
    band = [
        v
        for v in words
        if 1.12 * h < (v.cy - name.cy) * (1 if square else -1) < 2.58 * h
        and abs(v.cx - name.cx) < 1.6 * h
    ]
    band.sort(key=lambda w: w.left)
    if not (
        len(band) == (2 if square else 1)
        and re.fullmatch("[1-9][0-9]{2,4}", band[0].text)
        and abs(join(band).cx - name.cx) <= 0.32 * h
        and all(0.75 * h < w.height < 1.3 * h and _clean(layer, w) for w in [name, *band])
        and _clear(band, words)
    ):
        return
    if square and not (
        band[1].text == "(SQ)"
        and abs(band[0].cy - band[1].cy) <= 0.2 * h
        and 0 < band[1].left - band[0].right < 0.5 * h
    ):
        return
    # Do not drop a separate sign, qualifier or unit. Ignore the H/S
    # abbreviation itself when checking for fractions.
    # An adjacent (SQ) cannot change the basis of a value already marked (SQ).
    others = [
        w
        for w in words
        if w not in [name, *band] and w.text != "H/S" and not (square and w.text == "(SQ)")
    ]
    if not _unqualified(band[0], others) or not _unqualified(name, others):
        return
    if any(
        abs(v.cy - name.cy) < h * 0.5
        and max(v.left - name.right, name.left - v.right) < 1.15 * h
        and v.token not in {"VERGE", "CARRIAGEWAY", "FOOTWAY", "TRACK", "ACCESS"}
        for v in others
    ):
        return
    return band


def _track_total(layer, note, matches, view):
    """Require a separately printed total over the centre of the access track."""
    words = layer.words[0]
    parts = [band[0] for _, band in matches]
    first, middle, last = parts
    h = middle.height
    if abs(first.cx + last.cx - 2 * middle.cx) > h or first.text != last.text:
        return
    total = _single(
        [
            v
            for v in words
            if abs(v.cx - middle.cx) < 0.4 * h
            and 3 * h < middle.cy - v.cy < 25 * h
            and 0.85 * h < v.height < 1.2 * h
            and _FIGURE.fullmatch(v.text)
        ]
    )
    if (
        total
        and total.text == str(sum(int(v.text) for v in parts))
        and _unqualified(total, words)
        and _clear([total], words)
    ):
        return _candidate(
            layer,
            note,
            total,
            [name for name, _ in matches],
            "width",
            f"{view.text.title()} printed total over access track and verges",
        )


def _labelled_sections(layer, note):
    """Check groups of named widths in a captioned elevation or section."""
    words = layer.words[0]
    names = {"CARRIAGEWAY", "H/S", "VERGE", "FOOTWAY", "ACCESS", "TRACK"}
    labels = [w for w in words if w.text in names and 2.5 < w.height < 14]
    if not 3 <= len(labels) <= 100:
        return
    for row in lines(labels, tolerance=0.45):
        if not 3 <= len(row) <= 8:
            continue
        tokens = [w.text for w in row]
        access = tokens == ["VERGE", "ACCESS", "TRACK", "VERGE"]
        if access:
            if not 0 < row[2].left - row[1].right < 0.65 * row[1].height:
                continue
            columns = [row[0], join(row[1:3]), row[3]]
        elif tokens.count("CARRIAGEWAY") != 1:
            continue
        elif tokens.count("H/S") == 2:
            i = tokens.index("CARRIAGEWAY")
            if tokens[i - 1 : i + 2] != ["H/S", "CARRIAGEWAY", "H/S"] or any(
                w.text != "VERGE" for w in row[: i - 1] + row[i + 2 :]
            ):
                continue
            columns = row
        elif re.fullmatch("VERGE CARRIAGEWAY (?:VERGE )?FOOTWAY(?: VERGE)?", " ".join(tokens)):
            # A verge can have additional unlabelled edge or kerb widths.
            columns = [w for w in row if w.text != "VERGE"]
        else:
            continue
        centre = columns[1] if access else next(w for w in row if w.text == "CARRIAGEWAY")
        h = centre.height
        views = [
            w
            for w in words
            if w.text in ({"SECTION", "ELEVATION"} if access else {"SECTION"})
            and abs(w.cx - centre.cx) < 7 * h
            and 5 * h < w.cy - centre.cy < 75 * h
            and 1.2 * h < w.height < 3 * h
        ]
        if len(views) != 1 or not _clean(layer, views[0]):
            continue
        for square in (False, True):
            if square and "H/S" not in tokens:
                continue
            matches = [(w, band) for w in columns if (band := _at_column(layer, w, square))]
            # Require an intact central group. Never split a merged outside
            # dimension, fill a gap from another view, or infer a verge.
            if (
                len(matches) < (3 if access or "H/S" in tokens else 2)
                or any(w not in [m for m, _ in matches] for w in columns if w.text != "VERGE")
                or max(b[0].cy for _, b in matches) - min(b[0].cy for _, b in matches) > 0.48 * h
            ):
                continue
            group = []
            for name, (fig, *suffix) in matches:
                part = "H/S" if name.text == "H/S" else name.text.lower()
                context = f"{views[0].text.title()} {part} width" + (" (SQ)" if square else "")
                group.append(_candidate(layer, note, fig, [name, *suffix], "width", context))
            if all(group):
                yield from group
                if access and (total := _track_total(layer, note, matches, views[0])):
                    yield total


def _widths(layer, note):
    """Require a complete, labelled cross-section with an independent printed total."""
    words = layer.words[0]
    names = {"CARRIAGEWAY", "VERGE", "CYCLEWAY", "FOOTWAY", "SHOULDER", "LANE"}
    if not {"SECTION", "CARRIAGEWAY"} <= {w.text for w in words}:
        return
    figures = [w for w in words if re.fullmatch("[1-9][0-9]{2,4}", w.text)]
    if not 4 <= len(figures) <= 200:
        return
    for row in lines(figures, tolerance=0.3):
        if not 3 <= len(row) <= 16:
            continue
        h = row[0].height
        if not all(
            0.8 * h < w.height < 1.2 * h and _unqualified(w, words) for w in row
        ) or not _clear(row, words):
            continue
        # With very little white space between components, insist on
        # separate runs. A split number cannot supply adjacent widths.
        if any(b.left - a.right < 0.19 * h for a, b in zip(row, row[1:])):
            continue
        first, last = row[0], row[-1]
        totals = [
            t
            for t in figures
            if 1.6 * h < first.cy - t.cy < 5.5 * h
            and abs(t.cx - (first.cx + last.cx) / 2) < 1.25 * h
            and 0.75 * h < t.height < 1.3 * h
        ]
        total = _single(totals)
        if (
            not total
            or not _clear([total], words)
            or not _unqualified(total, words)
            or (int(total.text) != sum(int(part.text) for part in row))
        ):
            continue
        # Separators, notes and an intervening extra figure can invalidate a
        # coincidental sum. Outer components may have no individual caption.
        if any(
            first.left - h < w.cx < last.right + h
            and abs(w.cy - first.cy) < 0.54 * h
            and w not in row
            for w in words
        ):
            continue
        captions = {}
        for fig in row:
            nearby = [
                w
                for w in words
                if w.text in names
                and abs(w.cx - fig.cx) < 0.6 * h
                and 0.7 * h < w.cy - fig.cy < 2.6 * h
            ]
            if len(nearby) == 1:
                captions[fig] = nearby[0]
        if not (
            len(set(captions.values())) >= 2
            and "CARRIAGEWAY" in {w.text for w in captions.values()}
        ):
            continue
        sections = [
            w
            for w in words
            if w.text == "SECTION"
            and abs(w.cx - total.cx) < 6 * h
            and 4 * h < w.cy - first.cy < 260
            and w.height >= h
        ]
        if len(sections) != 1 or not all(_clean(layer, w) for w in [*captions.values(), *sections]):
            continue
        label = [total, *row, *captions.values()]
        group = [_candidate(layer, note, total, label, "width", "Printed section total")]
        for value in row:
            text = captions[value].text.lower() if value in captions else "component"
            group.append(_candidate(layer, note, value, label, "width", f"Section {text} width"))
        if all(group):
            yield from group


def _note(layer):
    """Bare integers require a single unambiguous millimetre note on this page."""
    upright = dim.unit_notes(layer.words[0], "layout")
    notes = upright + [n for turn in (90, 270) for n in dim.unit_notes(layer.words[turn], "layout")]
    if not notes:
        return None
    if len(notes) != 1 or len(upright) != 1 or notes[0]["unit"] not in {"mm", "m"}:
        return False
    note = notes[0]
    if not _clean(layer, Word("", *note["bbox"])) or layer.translucent(Word("", *note["bbox"])):
        return False
    return note


def inspect(layer):
    if layer is None:
        return {"outcome": "uncertain_text", "figures": []}
    if not any(layer.words.values()):
        return {"outcome": "no_text", "figures": []}
    note = _note(layer)
    if note is False:
        return {"outcome": "uncertain_units", "figures": []}
    mm_note = note if note and note["unit"] == "mm" else None
    items = list(_clearances(layer, mm_note))
    items.extend(_clearance_notes(layer))
    if note and note["unit"] == "m":
        items.extend(_separations(layer))
        if not layer.hidden:
            items.extend(_columns(layer))
    if mm_note and not layer.hidden:
        items.extend(_short_supports(layer, mm_note))
        items.extend(_pier_rows(layer, mm_note))
        items.extend(_widths(layer, mm_note))
        printed = {tuple(v["bbox"]) for v in items if v["kind"] == "width"}
        items.extend(
            v for v in _labelled_sections(layer, mm_note) if tuple(v["bbox"]) not in printed
        )
    frequencies = Counter(tuple(item["bbox"]) for item in items)
    if len(items) > _MAX_FIGURES or any(n > 1 for n in frequencies.values()):
        return {"outcome": "ambiguous", "figures": []}
    if layer.orientation:

        def orient(box):
            return dim.bbox(layout.displayed(Word("", *box), layer.orientation))

        for item in items:
            item["text_rotation"] = (item["text_rotation"] + layer.orientation) % 360
            item["bbox"] = orient(item["bbox"])
            item["label_bbox"] = orient(item["label_bbox"])
            if "unit_note" in item:
                # Different figures may share one unit-note object.
                note = item["unit_note"]
                item["unit_note"] = {**note, "bbox": orient(note["bbox"])}
    items.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
    return {"outcome": "check_original" if items else "no_match", "figures": items}


def read_page(page):
    return inspect(layout.read(page))
