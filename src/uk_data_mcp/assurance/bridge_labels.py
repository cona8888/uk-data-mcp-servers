"""Read complete, qualified bridge labels. Keep each dimension at its own printed position."""

from __future__ import annotations

import re

from .title_block import bbox, join

_NUMBER = re.compile(r"[1-9]\d{2,5}")
_SPAN = re.compile(r"(?:(?:MAIN )?(?:FOOTBRIDGE |BRIDGE )?)?(?:(?:SQUARE|SKEW) )?(?:CLEAR )?SPAN")
_RISK = re.compile(
    r"\b(?:MIN(?:IMUM)?|MAX(?:IMUM)?|TYP(?:ICAL)?|NOM(?:INAL)?|APPROX\w*|VARIES|"
    r"ESTIMATED|CIRCA|VARIABLE|SCALE|SUBJECT|EXCEPT|TBC|ONLY|EXCL|OR|TO)\b|[≈±≤≥~<>%]",
    re.I,
)
_ROAD = {
    "C/WAY": "Carriageway",
    "C'WAY": "Carriageway",
    "CARRIAGEWAY": "Carriageway",
    "HARD SHOULDER": "Hard shoulder",
    "HARD S/DER": "Hard shoulder",
    "HARD STRIP": "Hard strip",
    "H/S": "H/S",
    "VERGE": "Verge",
    "FOOTWAY / CYCLEWAY": "Footway / cycleway",
    "FOOTWAY/CYCLEWAY": "Footway / cycleway",
    "CENTRAL RESERVE": "Central reserve",
    "FOOTWAY / CYCLEWAY / BRIDLEWAY": "Footway / cycleway / bridleway",
}


def _compact(row):
    return all(
        abs(a.cy - b.cy) < 0.22 * a.height
        and 0.76 < a.height / b.height < 1.3
        and -0.08 * a.height < b.left - a.right < 0.75 * a.height
        for a, b in zip(row, row[1:])
    )


def _open_area(box, words, height):
    return not any(
        max(box.left - w.right, w.left - box.right) < height * 1.65
        and max(box.top - w.bottom, w.top - box.bottom) < height * 0.53
        and (_RISK.search(w.text) or w.text in {"–", "-", "+", "*", "—"})
        for w in words
    )


def _annotated_spans(rows):
    """Keep skew, square and clear spans separate. Do not strip any suffix."""
    for row in rows:
        if not 2 <= len(row) <= 6 or not _compact(row):
            continue
        for fig, rest in ((row[0], row[1:]), (row[-1], row[:-1])):
            if _NUMBER.fullmatch(fig.text) and len(fig.text) >= 4:
                label = join(rest)
                if _SPAN.fullmatch(label.text.upper()):
                    yield fig, label
        if (
            len(row) == 2
            and row[0].token == "SQUARE"
            and row[1].token == "SPAN"
            and row[0].text.isalpha()
            and row[1].text.isalpha()
        ):
            label = join(row)
            nearby = [
                seq[0]
                for seq in rows
                if len(seq) == 1
                and _NUMBER.fullmatch(seq[0].text)
                and len(seq[0].text) >= 4
                and abs(seq[0].cx - label.cx) < 0.45 * label.height
                and 0.85 < (label.cy - seq[0].cy) / label.height < 1.7
                and 0.75 < seq[0].height / label.height < 1.26
            ]
            if len(nearby) == 1:
                yield nearby[0], label


def _captions(rows, words):
    split = []
    for row in rows:
        for i, w in enumerate(row):
            for n in (1, 2, 3):
                seq = row[i : i + n]
                if len(seq) != n or not _compact(seq):
                    continue
                title = join(seq)
                if title.text.upper() in _ROAD:
                    yield title, _ROAD[title.text.upper()]
            if w.text.upper() == "HARD" and len(split) < 80:
                split.append(w)
        if len(row) == 2 and _compact(row) and join(row).text.upper() == "FOOTWAY /":
            split.append(join(row))
    # Read both lines. A partial label such as HARD is insufficient.
    for w in split[:80]:
        parts = []
        for seq in rows:
            if not 1 <= len(seq) <= 12 or not 0.92 * w.height < seq[0].cy - w.cy < 1.62 * w.height:
                continue
            for v in seq if w.text.upper() == "HARD" else [join(seq)]:
                combined = join([w, v])
                if combined.text.upper() in _ROAD and abs(w.cx - v.cx) < w.height * 0.85:
                    parts.append(combined)
        if len(parts) == 1:
            yield parts[0], _ROAD[parts[0].text.upper()]


def _widths(rows, words):
    titles = list(_captions(rows, words))
    if not 2 <= len(titles) <= 96:
        return
    matches = []
    for row in rows:
        for i, fig in enumerate(row):
            if not _NUMBER.fullmatch(fig.text) or not 2 < fig.height < 14:
                continue
            h = fig.height
            region = [fig]
            if i + 1 < len(row) and row[i + 1].text.upper() in {"(SQUARE)", "(SQ)"}:
                region.append(row[i + 1])
            if not _compact(region) or any(
                w not in region
                and abs(w.cy - fig.cy) < 0.45 * h
                and max(w.left - region[-1].right, fig.left - w.right) < 0.96 * h
                for w in row
            ):
                continue
            centre = join(region)
            aligned = [
                (word, label)
                for word, label in titles
                if abs(centre.cx - word.cx) < 0.44 * h
                and (
                    0.77 < word.height / h < 1.28
                    and 0.83 < abs(fig.cy - word.cy) / h < 1.85
                    or 1.85 < word.height / h < 2.7
                    and 1.54 < abs(word.cy - fig.cy) / h < 2.46
                )
            ]
            if len(aligned) == 1:
                cap, kind = aligned[0]
                if _open_area(join([centre, cap]), words, h):
                    matches.append((fig, cap, kind, region[1].text if len(region) == 2 else ""))
    if not 2 <= len(matches) <= 100:
        return
    for fig, cap, name, tag in matches:
        others = [
            who
            for other, label, who, _ in matches
            if other != fig
            and cap != label
            and 0.8 < other.height / fig.height < 1.25
            and abs(fig.cy - other.cy) < 0.46 * fig.height
            and 2.8 < abs(fig.cx - other.cx) / fig.height < 36
            and (fig.cy - cap.cy) * (other.cy - label.cy) > 0
        ]
        if any(name != who or (tag and name == "Carriageway") for who in others):
            yield fig, cap, name + " width" + (" " + tag if tag else "")


def _deck_notes(rows, words, candidate):
    """Read parenthesised spans and labelled depths only in complete component notes."""
    if not any(w.token in {"DECK", "DECKS"} for w in words):
        return
    for row in rows:
        if not 6 <= len(row) <= 22 or _RISK.search(join(row).text):
            continue
        labels = [w.text.upper().rstrip(":") for w in row]
        if not ("WEIGHT" in labels and "DEPTH" in labels and _compact(row[-5:])):
            continue
        end = row[-1]
        if not re.fullmatch(r"[1-9]\d{1,3}mm", end.text) or row[-2].text.lower() != "depth:":
            continue
        if not _open_area(end, words, end.height):
            continue
        source = None
        if {"NEW", "WIDTH"} <= set(labels) and {"DECK", "DECKS"} & set(labels):
            for i, w in enumerate(row[:-1]):
                span = re.fullmatch(r"\(([1-9]\d?(?:\.\d{1,3})?)m", w.text)
                if not span or row[i + 1].text.lower() != "span):" or not _compact(row[i : i + 2]):
                    continue
                source = "New deck"
                item = candidate(
                    "span", "New deck span", w, span[1], "m", "value", "layout", ref=row[i + 1]
                )
                if item:
                    yield item
        elif labels[:3] == ["REMOVE", "TRANSVERSAL", "BEAMS"]:
            source = "Beam for removal"
            word = row[-3]
            match = re.fullmatch(r"Length:([1-9]\d?(?:\.\d{1,3})?)m", word.text, re.I)
            if match:
                item = candidate(
                    "length", source + " length", word, match[1], "m", "value", "layout", ref=word
                )
                if item:
                    yield item
        if source:
            item = candidate(
                "depth", source + " depth", end, end.text[:-2], "mm", "value", "layout", ref=row[-2]
            )
            if item:
                yield item


def _pairs(annotations, words, name):
    """Associate an arrow pair with a nearby cross-section, never a plan scale.

    The separate lines must bracket the same labelled opening. The
    horizontal callout crosses the top and the vertical sits to its right.
    """
    sections = [w for w in words if w.token == "SECTION"]
    if len(sections) > 40:
        return
    for heading in sections:
        top = []
        side = []
        for fig in annotations:
            x, y, r, b = fig["line_bbox"]
            if (
                70 < r - x < 380
                and 0 <= b - y <= 3
                and abs((x + r) / 2 - heading.cx) < 2.2 * heading.height
                and 90 < heading.cy - y < 355
            ):
                top.append(fig)
            if 95 < b - y < 340 and 0 <= r - x <= 3 and 8 < heading.top - b < 64:
                side.append(fig)
        if len(top) != 1:
            continue
        across = top[0]
        x, y, r, b = across["line_bbox"]
        side = [
            v for v in side if 4 < v["line_bbox"][0] - r < 64 and 4 < v["line_bbox"][1] - b < 49
        ]
        if len(side) != 1:
            continue
        limits = [v for v in words if x - 112 < v.cx < x + 10 and y - 23 < v.cy < y + 69]
        if not name <= {v.token for v in limits}:
            continue
        if not any(
            0 < v.left - heading.right < heading.height
            and re.fullmatch(r"([A-Z])-\1", v.text)
            and abs(v.cy - heading.cy) < 0.25 * heading.height
            for v in words
        ):
            continue
        yield heading, across, side[0]


def _assign(item, title, label, kind, context):
    item.update(kind=kind, label=label, label_bbox=bbox(title), context=context)


def apply_captions(words, items):
    """Qualify only existing, arrow-supported figures. Leave conflicting matches alone."""
    if len(words) > 2600 or len(items) > 250:
        return
    figures = [
        v
        for v in items
        if v["method"] == "layout"
        and v["kind"] == "unassigned"
        and v["unit_basis"] == "sheet_note"
        and v["unit_note"]["unit"] == "mm"
        and v.get("line_bbox")
    ]
    tokens = {w.token for w in words}
    from .section_notes import beam_section, totals

    totals(figures, items)
    beam_section(figures, items, words)
    if figures and {"ELEVATION", "ABUTMENT", "SECTION"} <= tokens:
        from . import structure_sizes

        structure_sizes.assign(words, figures)
        figures = [v for v in figures if v["kind"] == "unassigned"]
    if figures and {"SECTION", "BRIDGE", "SUBWAY", "UNDERPASS", "CULVERT", "CULVERTS"} & tokens:
        from .section_openings import assign

        assign(words, tokens, items, figures)
        figures = [v for v in figures if v["kind"] == "unassigned"]
    if (
        "BRIDGE" in tokens
        and "PLAN" in tokens
        and ("ELEVATION" in tokens or {"COLUMNS", "BEARINGS", "SECTION"} <= tokens)
    ):
        from . import dimensions, section_axes

        rows = list(dimensions._segments(words))
        section_axes.qualify(rows, words, figures, _open_area)
        section_axes.elevation(rows, words, figures, tokens, _open_area)
    if {"CULVERT", "PIPE", "SECTION", "DIA", "PLAN"} <= tokens:
        from . import dimensions, pipe_sections

        rows = list(dimensions._segments(words))
        pipe_sections.printed_totals(rows, words, items, _open_area, dimensions._candidate)
        remaining = [v for v in figures if v["kind"] == "unassigned"]
        pipe_sections.lengths(rows, words, remaining, items, _open_area)
    if "CULVERT" in tokens:
        for label, names in [
            ("Pipe arch", {"STEEL", "MULTIPLATE", "PIPE", "ARCH"}),
            ("Box culvert", {"PRECAST", "CONCRETE", "BOX", "CULVERT"}),
        ]:
            if not names <= tokens:
                continue
            for section, width, height in _pairs(figures, words, names):
                if width["kind"] != "unassigned" or height["kind"] != "unassigned":
                    continue
                for item, kind in [(width, "width"), (height, "height")]:
                    _assign(
                        item,
                        section,
                        f"{label} section {kind}",
                        kind,
                        "From paired section dimensions. Verify both extension lines. "
                        "No clearance or installed size established.",
                    )
    spans = [w for w in words if w.token == "SPAN"]
    if len(spans) < 2 or len(spans) > 40:
        return
    for title in spans:
        h = title.height
        numbers = [
            w
            for w in words
            if re.fullmatch(r"[1-9]\d?", w.text)
            and abs(w.cy - title.cy) < 0.22 * h
            and 0 < w.left - title.right < 0.7 * h
        ]
        if len(numbers) != 1:
            continue
        caption = join([title, numbers[0]])
        if not _open_area(caption, words, h):
            continue
        nearby = [
            v
            for v in figures
            if v["kind"] == "unassigned"
            and abs(sum(v["bbox"][::2]) / 2 - caption.cx) < 0.75 * h
            and 2.6 * h < sum(v["bbox"][1::2]) / 2 - caption.cy < 5.2 * h
            and v["line_bbox"][2] - v["line_bbox"][0] > 8 * h
        ]
        if len(nearby) == 1:
            _assign(
                nearby[0],
                caption,
                caption.text,
                "span",
                "Figure below a numbered span. Verify both supports and the measurement basis.",
            )


def read(rows, words, note, candidate):
    if len(words) > 2600:
        return
    from .qualified_bridge import assumed_clearance, spans
    from .section_notes import notes

    yield from assumed_clearance(rows, candidate)

    keys = {w.token for w in words}
    yield from notes(rows, note, candidate)
    yield from _deck_notes(rows, words, candidate)
    if not (
        note
        and note["unit"] == "mm"
        and note["method"] == "layout"
        and keys
        & {
            "BRIDGE",
            "FOOTBRIDGE",
            "CULVERT",
            "VIADUCT",
            "ELEVATION",
            "SECTION",
            "UNDERBRIDGE",
            "OVERBRIDGE",
            "UNDERPASS",
        }
    ):
        return
    yield from spans(rows, words, note, candidate)
    if {"DECK", "SLAB", "BRIDGE", "SURFACING", "SECTION"} <= keys:
        from .section_axes import minima

        yield from minima(rows, words, candidate, note)
    if {"CULVERT", "PIPE", "SECTION", "DIA"} <= keys:
        from .pipe_sections import diameters

        yield from diameters(rows, words, candidate, _open_area)
    for fig, title in _annotated_spans(rows):
        if 2 <= fig.height < 12 and _open_area(join([fig, title]), words, fig.height):
            item = candidate(
                "span",
                title.text.capitalize(),
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                note=note,
                ref=title,
            )
            if item:
                yield item
    for fig, title, label in _widths(rows, words):
        item = candidate(
            "width", label, fig, fig.text, "mm", "sheet_note", "layout", note=note, ref=title
        )
        if item:
            yield item
    if {"CARRIAGEWAY", "LANES"} <= keys:
        for row in rows:
            if (
                len(row) != 2
                or not _NUMBER.fullmatch(row[0].text)
                or row[1].text.upper() != "CARRIAGEWAY"
                or not _compact(row)
            ):
                continue
            fig, title = row
            if not _open_area(join(row), words, fig.height):
                continue
            lower = [
                w
                for w in words
                if w.token == "LANES"
                and abs(w.cx - title.cx) < 2.0 * fig.height
                and 0.85 < (w.cy - title.cy) / fig.height < 1.85
            ]
            if len(lower) == 1:
                item = candidate(
                    "width",
                    "Carriageway width",
                    fig,
                    fig.text,
                    "mm",
                    "sheet_note",
                    "layout",
                    note=note,
                    ref=title,
                )
                if item:
                    yield item
