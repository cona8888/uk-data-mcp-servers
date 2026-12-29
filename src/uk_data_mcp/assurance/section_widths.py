"""Transverse dimensions in groups of labelled, adjacent section components."""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal

from . import dimensions as dim
from .title_block import join

_DIRECTIONS = {"NORTHBOUND", "SOUTHBOUND", "EASTBOUND", "WESTBOUND"}
_PARTS = {
    "CARRIAGEWAY",
    "CARRIAGE WAY",
    "GYRATORY CARRIAGEWAY",
    "FOOTWAY",
    "CYCLEWAY",
    "VERGE",
    "SEPARATOR",
    "FOOTWAY/CYCLEWAY",
    "CYCLE TRACK",
    "FOOTPATH / CYCLEPATH",
    "CENTRAL RESERVE",
    "HARD STRIP",
    "SLIP ROAD",
    "FOOTPATH",
    "CYCLE TRACK/FOOTWAY/SEPARATORS",
    "H/S",
    "C/R",
    "F/WAY",
    "SLIP",
    "HARDSTRIP",
    "ACCESS TRACK",
    "SWALE",
    "CYCLEWAY/FOOTWAY",
    "CYCLE/PEDESTRIAN FOOTPATH",
    "CENTRAL RESERVATION",
    "SHARED FOOTWAY",
    "SHARED USE PATH",
    *(f"{use} {n}" for use in ("SLIP", "LANE") for n in range(1, 7)),
    *(s + " CARRIAGEWAY" for s in _DIRECTIONS),
}
_WRAPPED = {
    "RAISED": {"VERGE"},
    "HARD": {"SHOULDER", "STRIP"},
    "HARDENED": {"VERGE"},
    "SET": {"BACK"},
    "TWO-WAY": {"CYCLE TRACK"},
    "WORKING": {"WIDTH"},
    "CYCLE TRACK/FOOTWAY/": {"SEPARATORS"},
    "FOOTWAY/": {"CYCLEWAY"},
    "CYCLEWAY/": {"FOOTWAY"},
    "CYCLE/PEDESTRIAN": {"FOOTPATH"},
    "CENTRAL": {"RESERVE", "RESERVATION"},
    "ACCESS": {"TRACK"},
    **{s: {"CARRIAGEWAY"} for s in _DIRECTIONS},
}
_RISK = re.compile(
    r"\b(?:APPROX\w*|ASSUMED|VAR\w*|MAX\w*|MIN\w*|TYP\w*|NOM\w*|TBC|ESTIMATED|"
    r"SKEW|SQ|SQUARE|NOT|TO|OR|ONLY|EXCL\w*)\b|[≈±<>+~%≤≥]",
    re.I,
)
_NUMBER = re.compile(r"[1-9]\d{2,4}")
_METRES = re.compile(r"(?:0|[1-9]\d?)\.\d{1,3}")
_SUFFIX = re.compile(r"(MIN(?:IMUM)?|TYP(?:ICAL)?)\.?", re.I)
_CAPTIONS = (
    _PARTS
    | _WRAPPED.keys()
    | {
        "SHOULDER",
        "STRIP",
        "BACK",
        "WIDTH",
        "SEPARATORS",
        "FW",
        "SP",
        "CARRIGEWAY",
        "RESERVE",
        "RESERVATION",
        "TRACK",
    }
)


def _phrases(rows):
    for row in rows:
        # A change of CAD font can split a single word into touching runs.
        # Join only recognised captions, never numerals or separated letters.
        if 2 <= len(row) <= 5 and all(w.text.isalpha() for w in row):
            whole = join(row, "")
            if whole.token in _PARTS and all(
                abs(a.right - b.left) < 0.05 * a.height and abs(a.cy - b.cy) < 0.12 * a.height
                for a, b in zip(row, row[1:])
            ):
                yield whole.token, whole
                continue
        for i, first in enumerate(row):
            for n in (3, 2, 1):
                if i + n > len(row):
                    continue
                group = row[i : i + n]
                text = " ".join(w.text.upper() for w in group)
                if text not in _CAPTIONS and not re.fullmatch(
                    r"[AM]\d{1,4} (?:NORTH|EAST|SOUTH|WEST) ?BOUND", text
                ):
                    continue
                if any(
                    b.left - a.right > first.height * 0.55 or abs(b.cy - a.cy) > first.height * 0.32
                    for a, b in zip(group, group[1:])
                ):
                    continue
                yield text, join(group)
                break


def _captions(rows):
    phrases = list(_phrases(rows))
    if not 2 <= len(phrases) <= 128:
        return
    for text, anchor in phrases:
        if text in _WRAPPED:
            second = [
                w
                for part, w in phrases
                if part in _WRAPPED[text]
                and abs(w.cx - anchor.cx) < anchor.height * 0.49
                and 0.74 < (w.cy - anchor.cy) / anchor.height < 1.66
                and 0.83 < w.height / anchor.height < 1.26
            ]
            if len(second) == 1:
                yield anchor, join([anchor, second[0]])
        elif text == "FOOTPATH" and any(
            part == "CYCLE/PEDESTRIAN"
            and abs(w.cx - anchor.cx) < anchor.height * 0.49
            and 0.74 < (anchor.cy - w.cy) / anchor.height < 1.66
            for part, w in phrases
        ):
            continue
        elif text in _PARTS or text in {"FW", "SP", "CARRIGEWAY"} or text.endswith("BOUND"):
            yield anchor, anchor


def _values(rows, pattern):
    for row in rows:
        for i, w in enumerate(row):
            if not 2 < w.height < 14:
                continue
            glued = re.fullmatch(r"([1-9]\d{2,4})(MIN|TYP)\.?", w.text, re.I)
            number = glued[1] if glued else w.text
            if not pattern.fullmatch(number):
                continue
            if glued:
                yield w, w, number, glued[2]
                continue
            if i + 1 < len(row):
                suffix = row[i + 1]
                if (
                    _SUFFIX.fullmatch(suffix.text)
                    and 0 <= suffix.left - w.right < w.height * 0.66
                    and abs(suffix.cy - w.cy) < w.height * 0.3
                ):
                    yield w, join([w, suffix]), number, suffix.token
                    continue
            yield w, w, number, ""


def _pairs(rows, words, pattern):
    numbers = list(_values(rows, pattern))
    if not 2 <= len(numbers) <= 450:
        return
    possible = defaultdict(list)
    for anchor, phrase in _captions(rows):
        values = [
            item
            for item in numbers
            for v in [item[1]]
            if abs(v.cx - anchor.cx) < 0.54 * v.height
            and 0.83 < abs(anchor.cy - v.cy) / v.height < 2.18
            and 0.78 < anchor.height / v.height < 1.24
            and (anchor.cy > v.cy or anchor == phrase)
        ]
        if len(values) > 1:
            # A total above the captions and components below them can
            # both be centred on the same word. Only the component row
            # has its own peers.
            values = [entry for entry in values if any(_same_row(entry[0], n[0]) for n in numbers)]
        if len(values) != 1:
            continue
        fig, full, number, suffix = values[0]
        h = fig.height
        if any(
            z != fig
            and not (
                suffix
                and z.token == suffix.upper()
                and 0 < z.cx - fig.right < 2.3 * h
                and abs(z.cy - fig.cy) < 0.3 * h
            )
            and (
                (
                    abs(z.cy - fig.cy) < 0.41 * h
                    and max(z.left - full.right, full.left - z.right) < 0.31 * h
                )
                or (
                    min(fig.cy, phrase.top) - 0.9 * h
                    < z.cy
                    < max(fig.bottom, phrase.bottom) + h * 0.66
                    and abs(z.cx - full.cx) < h * 1.85
                    and (_RISK.search(z.text) or z.token in {"METRES", "M", "MM", "CM", "FT"})
                )
                or (
                    min(phrase.bottom, full.bottom) < z.cy < max(phrase.top, full.top)
                    and abs(z.cx - full.cx) < h
                    and z.text.strip()
                )
            )
            for z in words
        ):
            continue
        possible[fig].append((phrase, full, number, suffix))
    for fig, captions in possible.items():
        if len(captions) == 1:
            yield fig, *captions[0]


def _same_row(a, b):
    return (
        abs(a.cy - b.cy) < a.height * 0.38
        and 0.8 < a.height / b.height < 1.25
        and 1.8 < abs(a.cx - b.cx) / a.height < 120
    )


def _title(phrase):
    raw = phrase.text.upper()
    if raw in {"SP", "FW", "H/S", "C/R", "F/WAY"} or raw.endswith("BOUND"):
        return raw + " width"
    if raw == "CARRIGEWAY":
        return "Carriageway width (printed CARRIGEWAY)"
    if raw == "WORKING WIDTH":
        return "Working width"
    return phrase.text.capitalize() + " width"


_EXPLICIT_PARTS = {
    "HARD STRIP",
    "HARD SHOULDER",
    "CENTRAL RESERVE",
    "CARRIAGEWAY",
    "VERGE",
    "SLOT DRAIN",
    "SWC",
    "TRAFFIC ISLAND",
    "NOSE",
    "MAINTENANCE ACCESS TRACK",
    "DRAINAGE DITCH",
    "FOOTWAY",
    "FOOTPATH",
    "CYCLEWAY",
}
_EXPLICIT = {label.replace(" ", ""): label for label in _EXPLICIT_PARTS}


def labelled_metres(words, tokens):
    """Widths with an explicit suffix below a one- or two-line road label.

    Adjacent columns often have staggered leaders. Check the centre of each
    individual caption instead of pairing all the numbers in reading order.
    """
    if not tokens & {"SECTION", "SECTIONS"} or not tokens & {"CARRIAGEWAY", "LANE"}:
        return
    pairs = []
    figures = [
        w
        for w in words
        if 2 < w.height < 14 and re.fullmatch(r"(?:0|[1-9]\d?)(?:\.\d{1,3})?[mM]", w.text)
    ]
    if not 2 <= len(figures) <= 160:
        return
    for fig in figures:
        h = fig.height
        column = [
            v
            for v in words
            if v != fig
            and -0.93 < (fig.cy - v.cy) / h < 3.45
            and max(fig.left - v.right, v.left - fig.right) < 0.52 * h
        ]
        if any(
            _RISK.search(w.text)
            or w.token in {"M", "MM", "FT", "CM", "MAX", "LEVEL", "AOD"}
            or abs(w.cy - fig.cy) < h * 0.42
            for w in column
        ):
            continue
        stack = sorted(
            (v for v in column if 0.7 < (fig.cy - v.cy) / h < 3.18),
            key=lambda v: v.cy,
        )
        if not 1 <= len(stack) <= 4 or not all(
            (w.text.isalpha() or w.text == "C/R") and 0.73 < w.height / h < 1.35 for w in stack
        ):
            continue
        lines = []
        for w in stack:
            if lines and abs(w.cy - lines[-1][0].cy) < 0.32 * h:
                lines[-1].append(w)
            else:
                lines.append([w])
        labels = [join(sorted(line, key=lambda w: w.left)) for line in lines]
        if len(labels) > 2 or any(
            abs(label.cx - fig.cx) > 0.67 * h or not 0.72 < (following.cy - label.cy) / h < 1.8
            for label, following in zip(labels, [*labels[1:], fig])
        ):
            continue
        phrase = join(labels)
        if phrase.text == "C/R" and {"HARD", "STRIP", "LANE"} <= tokens:
            pairs.append((fig, phrase, "C/R"))
        elif name := _EXPLICIT.get(phrase.token):
            pairs.append((fig, phrase, name))
    if len(pairs) < 2 or len({label for _, _, label in pairs}) < 2:
        return
    for fig, phrase, name in pairs:
        if not any(
            1.7 < abs(v.cx - fig.cx) / fig.height < 116
            and abs(v.cy - fig.cy) < 6 * fig.height
            and 0.75 < v.height / fig.height < 1.35
            for v, _, _ in pairs
        ):
            continue
        title = (name if name in {"SWC", "C/R"} else name.capitalize()) + " width"
        if item := dim._candidate(
            "width", title, fig, fig.text[:-1], "m", "value", "layout", ref=phrase
        ):
            yield {
                **item,
                "context": f"{title} in a road section. Check the leader and the limits of this component.",
            }


def _value(fig, phrase, note, name, *, number=None, full=None):
    if item := dim._candidate(
        "width",
        name,
        fig,
        number or fig.text,
        note["unit"],
        "sheet_note",
        "layout",
        ref=phrase,
        note=note,
    ):
        yield {
            **item,
            "raw": (full or fig).text,
            "context": f"{name} in a section dimension chain. Check the extension lines and the issue. Do not substitute a component for the full deck.",
        }


def road_labels(rows, words, clear):
    """Explicit metre values below opposing directional carriageway labels."""
    names = {
        "N/B": "S/B",
        "E/B": "W/B",
        "NB": "SB",
        "EB": "WB",
        "NORTHBOUND": "SOUTHBOUND",
        "EASTBOUND": "WESTBOUND",
    }
    sides = defaultdict(list)
    for row in rows:
        if len(row) != 2 or row[1].token != "CARRIAGEWAY":
            continue
        side = row[0].text.upper()
        if side not in names and side not in names.values():
            continue
        title = join(row)
        readings = [
            w
            for w in words
            if abs(w.cx - title.cx) < 0.55 * title.height
            and 0.82 < (w.cy - title.cy) / title.height < 1.8
            and 0.77 < w.height / title.height < 1.31
            and re.fullmatch(r"[1-9]\d?(?:\.\d{1,3})?m", w.text, re.I)
        ]
        if len(readings) == 1 and clear(readings + row, words):
            sides[side].append((title, readings[0]))
    for name, other in names.items():
        if len(sides[name]) != 1 or len(sides[other]) != 1:
            continue
        pair = [sides[name][0], sides[other][0]]
        (a, left), (b, right) = sorted(pair, key=lambda entry: entry[0].cx)
        h = left.height
        if not (
            8 * h < right.cx - left.cx < 70 * h
            and abs(left.cy - right.cy) < 0.5 * h
            and any(
                w.token == "RESERVE" and a.right < w.cx < b.left and abs(w.cy - left.cy) < 3 * h
                for w in words
            )
        ):
            continue
        for label, w in pair:
            if item := dim._candidate(
                "width", label.text + " width", w, w.text[:-1], "m", "value", "layout", ref=label
            ):
                yield {
                    **item,
                    "context": "Carriageway width at this section. Verify the direction and lane limits.",
                }


def _key(rows, words, note):
    """Require the drawing's own key before expanding compact road labels."""
    definitions = {"CW": "CARRIAGEWAY", "HS": "HARD STRIP", "CR": "CENTRAL RESERVE"}
    available = {}
    for row in rows:
        if not 3 <= len(row) <= 4 or row[0].text not in definitions or row[1].text != "-":
            continue
        key = row[0].text
        if join(row[2:]).text.upper() != definitions[key]:
            return
        available[key] = definitions[key]
    if "CW" not in available or len(available) < 2:
        return
    pairs = []
    for w in words:
        if w.text not in available:
            continue
        values = [
            v
            for v in words
            if _NUMBER.fullmatch(v.text)
            and abs(v.cx - w.cx) < 0.55 * w.height
            and 0.73 < (w.cy - v.cy) / w.height < 1.68
            and 0.75 < v.height / w.height < 1.32
        ]
        if len(values) == 1:
            v = values[0]
            if not any(
                z != v
                and abs(z.cy - v.cy) < 0.6 * v.height
                and max(z.left - v.right, v.left - z.right) < v.height
                for z in words
            ):
                pairs.append((w, v))
    for title, fig in pairs:
        group = [
            w.text
            for w, t in pairs
            if abs(t.cy - fig.cy) < 1.4 * fig.height and abs(t.cx - fig.cx) < 43 * fig.height
        ]
        if group.count("CW") == 2 and len(group) >= 4 and len(set(group)) > 1:
            name = available[title.text].capitalize() + " width (" + title.text + ")"
            yield from _value(fig, title, note, name)


def _outer(rows, words, note):
    """A centred larger dimension above a footpath / road / footpath section."""
    entries = [
        (row[0], row[1].token, join(row))
        for row in rows
        if len(row) == 2
        and _NUMBER.fullmatch(row[0].text)
        and row[1].token in {"CARRIAGEWAY", "FOOTPATH"}
    ]
    for fig, kind, mid in entries:
        if kind != "CARRIAGEWAY":
            continue
        h = fig.height
        sides = [
            (v, w)
            for v, label, w in entries
            if label == "FOOTPATH"
            and 6 * h < abs(w.cx - mid.cx) < 32 * h
            and abs(w.cy - mid.cy) < 0.3 * h
        ]
        if len(sides) != 2:
            continue
        (a, left), (b, right) = sorted(sides, key=lambda t: t[1].cx)
        if not (
            a.text == b.text
            and left.cx < mid.cx < right.cx
            and abs(left.cx + right.cx - 2 * mid.cx) < h
        ):
            continue
        above = [
            v
            for v in words
            if _NUMBER.fullmatch(v.text)
            and abs(v.cx - mid.cx) < 0.5 * h
            and 1.5 * h < mid.cy - v.cy < 4 * h
        ]
        if len(above) != 1:
            continue
        full = above[0]
        if any(
            w != full and full.left - 4 * h < w.cx < full.right + 4 * h and abs(w.cy - full.cy) < h
            for w in words
        ):
            continue
        if any(
            left.left < w.cx < right.right and abs(w.cy - mid.cy) < 2 * h and _RISK.search(w.text)
            for w in words
        ):
            continue
        total = int(fig.text) + int(a.text) + int(b.text)
        if total < int(full.text) < 1.2 * total:
            yield from _value(
                full, join([left, mid, right]), note, "Outer width above footpaths and carriageway"
            )


def _section(rows, words, note):
    """Close a short, printed caption only within a labelled cross-section."""
    sections = [
        join(row)
        for row in rows
        if len(row) in (2, 3)
        and re.fullmatch(r"(?:TYPICAL )?SECTION ([A-Z])-\1", join(row).text.upper())
    ]
    if not 1 <= len(sections) <= 10:
        return
    for row in rows:
        if len(row) not in (1, 2) or not _NUMBER.fullmatch(row[0].text):
            continue
        fig = row[0]
        h = fig.height
        if not 2 < h < 11:
            continue
        aligned = [
            v for v in sections if abs(v.cx - fig.cx) < 10 * h and 6 * h < v.cy - fig.cy < 36 * h
        ]
        if len(aligned) != 1:
            continue
        if len(row) == 2 and row[1].token == "CARRIAGEWAY":
            label = row[1]
        elif len(row) == 2 and row[1].token == "HARD":
            body = join(row)
            ends = [
                w
                for w in words
                if w.token == "SHOULDER"
                and 0.9 < (w.cy - fig.cy) / h < 1.7
                and abs(w.cx - body.cx) < 0.36 * h
            ]
            if len(ends) != 1:
                continue
            label = join([row[1], ends[0]])
        elif len(row) == 1:
            captions = [
                join(o)
                for o in rows
                if len(o) == 2
                and o[0].token == "ACCESS"
                and o[1].token == "TRACK"
                and 0.9 < (o[0].cy - fig.cy) / h < 1.7
                and abs(join(o).cx - fig.cx) < 0.4 * h
            ]
            if len(captions) != 1:
                continue
            label = captions[0]
        else:
            continue
        box = join([fig, label])
        if not any(
            _RISK.search(v.text)
            and abs(v.cy - box.cy) < 1.6 * h
            and box.left - 1.3 * h < v.cx < box.right + 1.3 * h
            for v in words
        ):
            yield from _value(fig, label, note, _title(label))


def _staggered(pairs, rows, note):
    """Check staggered components using the ordered, symmetric captions."""
    groups = defaultdict(list)
    for fig, phrase, full, _, suffix in pairs:
        if not suffix:
            groups[phrase.text.upper()].append((fig, phrase))
    for centre, _ in groups["CARRIAGEWAY"]:
        h = centre.height
        sides = []
        for name in ("RAISED VERGE", "HARDSTRIP"):
            hits = sorted(
                (
                    (w, label)
                    for w, label in groups[name]
                    if -1.6 < (w.cy - centre.cy) / h < 0 and 0.85 < w.height / h < 1.2
                ),
                key=lambda row: row[0].cx,
            )
            if len(hits) != 2:
                break
            (left, _), (right, _) = hits
            if not (
                left.cx < centre.cx < right.cx
                and left.text == right.text
                and abs(left.cy - right.cy) < 0.3 * h
                and abs(left.cx + right.cx - 2 * centre.cx) < h
            ):
                break
            sides.append(hits)
        if len(sides) == 2 and sides[0][0][0].cx < sides[1][0][0].cx:
            for pair in sides:
                for number, caption in pair:
                    yield from _value(number, caption, note, _title(caption))
    # A two-line central reserve between the two named directions.
    directions = [
        row
        for row in rows
        if len(row) == 4
        and _NUMBER.fullmatch(row[0].text)
        and re.fullmatch(r"[AM]\d{1,4}", row[1].token)
        and row[2].token in _DIRECTIONS
        and row[3].token == "CARRIAGEWAY"
    ]
    for fig, caption in groups["CENTRAL RESERVE"]:
        matches = sorted(
            (
                row
                for row in directions
                if abs(row[0].cy - caption.bottom + fig.height / 2) < fig.height * 0.35
            ),
            key=lambda row: row[0].left,
        )
        if len(matches) == 2:
            a, b = matches
            if (
                a[1].token == b[1].token
                and a[-1].right < fig.cx < b[0].left
                and {a[2].token, b[2].token}
                in ({"NORTHBOUND", "SOUTHBOUND"}, {"EASTBOUND", "WESTBOUND"})
            ):
                yield from _value(fig, caption, note, "Central reserve width")


def read(rows, words, note):
    """Require several matching captions. Never assign a width from order alone."""
    metric = note["unit"] == "m"
    if not metric:
        yield from _key(rows, words, note)
        yield from _outer(rows, words, note)
        yield from _section(rows, words, note)
    pairs = list(_pairs(rows, words, _METRES if metric else _NUMBER))
    if not 2 <= len(pairs) <= 96:
        return
    if not metric:
        yield from _staggered(pairs, rows, note)
    matched = {}
    plain = {}
    for fig, phrase, full, number, suffix in pairs:
        neighbours = [
            (v, label)
            for v, label, *_ in pairs
            if _same_row(fig, v) and (phrase.cy - fig.cy) * (label.cy - v.cy) > 0
        ]
        if not neighbours:
            continue
        parts = {z.text.upper() for _, z in neighbours} | {phrase.text.upper()}
        if phrase.text.upper() == "C/R" and not (
            any(v.cx < fig.cx and z.token == "CARRIAGEWAY" for v, z in neighbours)
            and any(v.cx > fig.cx and z.token == "CARRIAGEWAY" for v, z in neighbours)
        ):
            continue
        if phrase.text.upper() in {"SLIP", "F/WAY"} and not (
            len(neighbours) >= 3 and "VERGE" in parts and {"LANE 1", "LANE 2"} <= parts
        ):
            continue
        if phrase.token.startswith(("LANE", "SLIP")) and phrase.text[-1:].isdigit():
            # Only take individual lanes from a numbered sequence, never
            # from an isolated road or traffic management reference.
            if not (
                len(neighbours) >= 3
                and "VERGE" in parts
                and {"LANE 1", "LANE 2"} <= parts
                and any(
                    w.token == "CARRIAGEWAY"
                    and 1.8 * fig.height < fig.cy - w.cy < 6 * fig.height
                    and abs(w.cx - fig.cx) < 22 * fig.height
                    for w in words
                )
            ):
                continue
        if not parts & {
            "VERGE",
            "CARRIAGEWAY",
            "CARRIAGE WAY",
            "GYRATORY CARRIAGEWAY",
            "HARDENED VERGE",
            "HARD SHOULDER",
            "FOOTWAY",
            "FOOTPATH / CYCLEPATH",
        } and not any(z.endswith(" CARRIAGEWAY") for z in parts):
            continue
        if phrase.text.upper() in {"SP", "FW", "CARRIGEWAY"} and len(parts) < 3:
            continue
        if len(parts) == 1 and parts not in ({"VERGE"}, {"CARRIAGEWAY"}):
            continue
        if (metric or phrase.cy < fig.cy or phrase.text.upper().endswith("BOUND")) and len(
            neighbours
        ) < 2:
            continue
        name = _title(phrase)
        if suffix:
            name += " (minimum)" if suffix.upper().startswith("MIN") else " (typical)"
        else:
            plain[fig] = phrase
        matched[fig] = (phrase, number, suffix)
        yield from _value(fig, phrase, note, name, number=number, full=full)

    yield from _qualified_total(rows, words, matched, note)
    if metric:
        return
    yield from _totals(words, plain, note)
    tokens = {w.token for w in words}
    if {"SECTION", "GIRDERS", "CARRIAGEWAY", "OVERBRIDGE"} <= tokens:
        yield from _girder_pitch(rows, words, plain, note)
    if {"SECTION", "WIDENING", "REALIGNMENT", "CARRIAGEWAY", "LANE"} <= tokens:
        yield from _widening(rows, words, plain, note)

    # A dimension between two named verges with no other interior labels.
    # Only accept a symmetric section with equal sides and end dimensions.
    verges = [v for v, name in plain.items() if name.token == "VERGE"]
    for left in verges:
        right = [v for v in verges if _same_row(left, v) and v.cx > left.cx and v.text == left.text]
        if len(right) != 1:
            continue
        end = right[0]
        h = left.height
        line = sorted(
            (
                w
                for w in words
                if abs(w.cy - left.cy) < 0.38 * h and left.cx - 4 * h < w.cx < end.cx + 4 * h
            ),
            key=lambda w: w.left,
        )
        if not (
            (
                len(line) == 5
                and line[1] == left
                and line[3] == end
                and line[0].text == line[4].text
                or len(line) == 3
                and line[0] == left
                and line[2] == end
            )
            and all(_NUMBER.fullmatch(v.text) for v in line)
            and abs(2 * line[len(line) // 2].cx - left.cx - end.cx) < h
            and not any(
                left.right < v.cx < end.left
                and abs(v.cy - left.cy) < 2 * h
                and v != line[len(line) // 2]
                for v in words
            )
        ):
            continue
        yield from _value(line[len(line) // 2], join([left, end]), note, "Width between verges")


def _widening(rows, words, plain, note):
    """Overall callout above opposing carriageways and a lane breakdown."""
    for row in rows:
        cap = join(row)
        route = re.fullmatch(r"PROPOSED ([AM]\d{1,4}) REALIGNMENT AND WIDENING", cap.text.upper())
        if not route or not 2 < cap.height < 11:
            continue
        h = cap.height
        adjacent = [
            w for w in words if abs(w.cx - cap.cx) < 12 * h and 0.6 < (cap.cy - w.cy) / h < 2
        ]
        if not (
            len(adjacent) == 1
            and _NUMBER.fullmatch(adjacent[0].text)
            and abs(adjacent[0].cx - cap.cx) < h / 2
        ):
            continue
        lanes = [
            v
            for v, name in plain.items()
            if name.token.startswith("LANE")
            and abs(v.cx - cap.cx) < 45 * h
            and 5 < (v.cy - cap.cy) / h < 10
        ]
        roads = [
            line
            for line in rows
            if len(line) == 4
            and _NUMBER.fullmatch(line[0].text)
            and line[1].token == route[1]
            and line[2].token in _DIRECTIONS
            and line[3].token == "CARRIAGEWAY"
            and 3 < (line[0].cy - cap.cy) / h < 6
            and abs(join(line).cx - cap.cx) < 32 * h
        ]
        if (
            len(roads) != 2
            or len(lanes) < 5
            or {row[2].token for row in roads}
            not in ({"NORTHBOUND", "SOUTHBOUND"}, {"EASTBOUND", "WESTBOUND"})
        ):
            continue
        left, right = sorted(join(r).cx for r in roads)
        if left < cap.cx < right and int(adjacent[0].text) > sum(int(v[0].text) for v in roads):
            yield from _value(adjacent[0], cap, note, "Proposed realignment and widening width")


def _girder_pitch(rows, words, matched, note):
    """Repeated figures flanked by identical end distances below an independently labelled deck."""
    for row in rows:
        cap = join(row)
        if not re.fullmatch(r"SECTION ([1-9])-\1", cap.text.upper()) or not 6 < cap.height < 17:
            continue
        h = cap.height
        girder = [
            w
            for w in words
            if w.token == "GIRDERS" and abs(w.cx - cap.cx) < 14 * h and 8 < (cap.cy - w.cy) / h < 21
        ]
        if len(girder) != 1:
            continue
        above = [
            w
            for w, name in matched.items()
            if name.token == "CARRIAGEWAY"
            and abs(w.cx - cap.cx) < 20 * h
            and 0 < girder[0].cy - w.cy < h * 5
        ]
        if len(above) != 2 or not min(v.cx for v in above) < cap.cx < max(v.cx for v in above):
            continue
        strip = sorted(
            [
                w
                for w in words
                if abs(w.cx - cap.cx) < 29 * h
                and 2 < (cap.cy - w.cy) / h < 5
                and w.height > h * 0.26
            ],
            key=lambda w: w.cx,
        )
        if not (
            6 <= len(strip) <= 18
            and all(_NUMBER.fullmatch(w.text) for w in strip)
            and strip[0].text == strip[-1].text
            and int(strip[0].text) < int(strip[1].text)
            and all(w.text == strip[1].text for w in strip[1:-1])
            and abs(strip[0].cx + strip[-1].cx - 2 * cap.cx) < h
            and max(w.cy for w in strip) - min(w.cy for w in strip) < h * 0.15
            and all(0.42 * h < w.height < 0.63 * h for w in strip)
        ):
            continue
        step = strip[2].cx - strip[1].cx
        if not (
            step > h * 2
            and all(abs(b.cx - a.cx - step) < h * 0.18 for a, b in zip(strip[1:-2], strip[2:-1]))
        ):
            continue
        # Distinct printed totals may differ by rounding. Never divide the
        # total, adjust an interval or convert the end offsets to spacings.
        totals = [
            w
            for w in words
            if _NUMBER.fullmatch(w.text)
            and abs(w.cx - cap.cx) < h
            and 1.2 * h < above[0].cy - w.cy < 4 * h
        ]
        if len(totals) != 1:
            continue
        delta = sum(int(w.text) for w in strip) - int(totals[0].text)
        if abs(delta) > len(strip) / 2:
            continue
        for fig in strip[1:-1]:
            if item := dim._candidate(
                "spacing",
                "Repeated spacing in girder section",
                fig,
                fig.text,
                "mm",
                "sheet_note",
                "layout",
                ref=cap,
                note=note,
            ):
                item["context"] = (
                    f"Intervals and end distances differ from the printed width by {abs(delta)} mm. "
                    if delta
                    else ""
                ) + "Verify the girder reference points and extension lines."
                yield item


def _qualified_total(rows, words, matched, note):
    """Require both the printed total and an exact sum, including outer strips."""
    for start in matched:
        peers = sorted((v for v in matched if _same_row(start, v)), key=lambda w: w.cx)
        if len(peers) < 2 or peers[0].cx < start.cx:
            continue
        chain = [start, *peers]
        if not any("CARRIAGE" in matched[v][0].token for v in chain):
            continue
        h = start.height
        if note["unit"] == "m":
            line = [
                w
                for w in words
                if start.cx - 6 * h < w.cx < peers[-1].cx + 6 * h
                and abs(w.cy - start.cy) < 0.35 * h
            ]
            if len(line) < 5 or not all(_METRES.fullmatch(w.text) for w in line):
                continue
            total = sum(Decimal(w.text) for w in line)
            options = [
                w
                for w in words
                if 2 < (start.cy - w.cy) / h < 4
                and abs(2 * w.cx - start.cx - peers[-1].cx) < 1.4 * h
                and _METRES.fullmatch(w.text)
            ]
            if (
                len(options) == 1
                and Decimal(options[0].text) == total
                and all(
                    abs(v.cy - options[0].cy) > 0.45 * h
                    or v == options[0]
                    or abs(v.cx - options[0].cx) > 4 * h
                    for v in words
                )
            ):
                yield from _value(options[0], join(line), note, "Printed total width")
        elif (
            len(chain) == 3
            and [matched[w][0].token for w in chain] == ["VERGE", "CARRIAGEWAY", "VERGE"]
            and all(matched[w][2].upper().startswith("TYP") for w in [start, peers[-1]])
        ):
            options = [
                row
                for row in rows
                if len(row) == 2
                and row[1].token == "TYPICAL"
                and _NUMBER.fullmatch(row[0].text)
                and abs(row[0].cx - peers[0].cx) < 2 * h
                and 2.4 < (row[0].cy - start.cy) / h < 5
            ]
            if len(options) == 1 and sum(int(matched[w][1]) for w in chain) == int(
                options[0][0].text
            ):
                yield from _value(
                    options[0][0], join(chain), note, "Typical total width", full=join(options[0])
                )


def _totals(words, matched, note):
    """Use sums only to corroborate a separately printed total."""
    if len(matched) < 3:
        return
    tokens = {w.token for w in words}
    for start in matched:
        peers = [v for v in matched if _same_row(start, v)]
        if len(peers) < 2 or min(v.cx for v in peers) < start.cx:
            continue
        h = start.height
        end = max(peers, key=lambda v: v.cx)
        captions = {matched[v].text.upper() for v in [start, *peers]}
        if not any("CARRI" in z for z in captions):
            continue
        line = sorted(
            (
                w
                for w in words
                if start.cx - 11 * h < w.cx < end.cx + 11 * h
                and abs(w.cy - start.cy) < 0.88 * h
                and 0.72 < w.height / h < 1.28
            ),
            key=lambda w: w.left,
        )
        if not 3 <= len(line) <= 14 or not all(_NUMBER.fullmatch(w.text) for w in line):
            continue
        options = [
            w
            for w in words
            if 1.55 < (start.cy - w.cy) / h < 3.8
            and start.cx < w.cx < end.cx
            and 0.78 < w.height / h < 1.25
            and _NUMBER.fullmatch(w.text)
        ]
        if len(options) != 1:
            continue
        total = options[0]
        if any(
            w != total
            and abs(w.cy - total.cy) < h * 0.57
            and max(total.left - w.right, w.left - total.right) < h
            for w in words
        ):
            continue
        if (
            sum(int(w.text) for w in line) == int(total.text)
            and abs(2 * total.cx - line[0].cx - line[-1].cx) < 2 * h
        ):
            yield from _value(total, join(line), note, "Printed total width")
            # End pieces can repeat at both edges even though only the
            # central components have captions. Preserve each location.
            edge = [w for w in line if w not in matched]
            if (
                2 <= len(edge) <= 3
                and len({w.text for w in edge}) == 1
                and all(w.cx < start.cx or w.cx > end.cx for w in edge)
                and edge[0] == line[0]
                and edge[-1] == line[-1]
            ):
                for part in edge:
                    yield from _value(part, total, note, "Edge component width")
        elif (
            "SEPARATOR" in captions
            and {"SECTION", "BOX", "CULVERTS"} <= tokens
            and len(matched) >= 5
            and len(line) >= 7
            and int(total.text) > sum(int(w.text) for w in line)
        ):
            # The culvert section can extend beyond the highway. Require
            # the independent section label centred over that longer line.
            sections = [
                w
                for w in words
                if w.token == "SECTION"
                and abs(w.cx - total.cx) < 3 * h
                and 2 * h < total.cy - w.cy < 7 * h
            ]
            if len(sections) == 1:
                yield from _value(total, sections[0], note, "Full width on culvert section")
