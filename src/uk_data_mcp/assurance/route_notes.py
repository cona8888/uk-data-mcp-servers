"""Metric captions on civil engineering drawings, in the orientation of the ink.

Only accept bounded, named features. A location, chainage or datum next to
the words 'bridge' or 'road' is not enough to make a number a dimension.
"""

from __future__ import annotations

import re

from . import cross_sections
from . import dimensions as dim
from . import section_callouts as labels
from . import section_widths as widths
from .title_block import join

_METRES = r"(?:0|[1-9]\d{0,2})(?:\.\d{1,3})?M"
_VALUE = rf"(?:{_METRES}|(?:0|[1-9]\d{{0,2}})\.\d{{1,3}}|[1-9]\d{{2,4}})"
_MIN = r"MIN(?:IMUM)?\.?"
_UNCERTAIN = re.compile(
    r"\b(?:NOT|NO|EXCEPT|EXCLUDING|VAR\w*|TBC|ALTERNATIVE|OR|ESTIMATED|NOMINAL|"
    r"ASSUMED|LESS|MORE|GREATER|CIRCA|TYP\w*|SUBJECT|FROM|BETWEEN LEVELS)\b|[+±<>/%≤≥]"
)
_LONG = re.compile(
    rf"({_METRES}) LONG ((?:APPROACH|LINK|PIPE|ACCESS|PEDESTRIAN|ROAD|RAILWAY|FOOT)? ?"
    r"(?:BRIDGE|JETTY|RAMP|LINKSPAN|VIADUCT|WALKWAY|GANTRY|BOARDWALK)|"
    r"PONTOON BERTHS?(?: \d{1,2}(?: AND \d{1,2})?)?)\.?"
)
# Each rule specifies the complete wording around a figure. The group
# captures exactly one printed token, including any punctuation on it.
_CAPTIONS = (
    (rf"({_VALUE}) \(?OVERALL (?:BRIDGE|DECK) WIDTH\)?", "width", "Overall bridge or deck width"),
    (rf"({_VALUE}) CLEAR WIDTH BETWEEN PARAPETS", "width", "Clear width between parapets"),
    (rf"{_MIN} ({_METRES}) INTERNAL WIDTH OF BRIDGE", "width", "Minimum internal bridge width"),
    (
        rf"{_MIN} ACCEPTABLE WIDTH OF ({_METRES}) FOR THE PEDESTRIAN REFUGE(?: DUE TO SITE CONSTRAINTS)?\.?",
        "width",
        "Minimum acceptable pedestrian refuge width",
    ),
    (
        rf"({_METRES}) WIDE (?:GRASSCRETE |GRAVEL |PAVED )?ACCESS(?: TRACK| ROAD)?(?: TO BE PROVIDED INTO)?",
        "width",
        "Access width",
    ),
    (rf"({_METRES}) HIGH PEDESTRIAN FENCE(?: WITH)?", "height", "Pedestrian fence height"),
    (
        rf"(?:PROPOSED|NEW) ({_METRES}) CLEAR WIDTH (?:TIMBER )?BOARDWALK",
        "width",
        "Proposed clear boardwalk width",
    ),
    (
        rf"(?:ROUTE OF |ACCOMMODATE |PROPOSED |NEW )?({_METRES}) WIDE "
        r"(?:CYCLEWAY/FOOTPATH|FOOTPATH/CYCLEWAY|CYCLEWAY|FOOTPATH|CYCLE TRACK)"
        r"(?: TO BE AGREED ON SITE(?: TO)?)?\.?",
        "width",
        "Path or cycleway width",
    ),
    (
        rf"PROPOSED ({_METRES}) (?:PATH|FOOTPATH|CYCLEWAY/FOOTPATH|CYCLEWAY)(?: TO (?:FOLLOW|TIE INTO)(?: EXISTING PATH| PROPOSED)?)?",
        "width",
        "Proposed path or cycleway width",
    ),
    (
        rf"PATH REALIGNED WITH WIDTH OF ({_METRES})(?: TO)?",
        "width",
        "Realigned path width",
    ),
    (
        rf"NEW ROAD MARKINGS FOR ({_METRES}) CYCLEWAY(?: INSTALLED ACROSS)?",
        "width",
        "Cycleway width at new road markings",
    ),
    (
        rf"PROPOSED CYCLE SYMBOLS AND ({_METRES}) WIDE CYCLELANE MARKINGS",
        "width",
        "Proposed cycle lane at marked width",
    ),
    (
        rf"PROPOSED (?:NORTH|SOUTH|EAST|WEST)BOUND ({_METRES}) WIDE CYCLEWAY(?: ROUTED THROUGH CORNER)?",
        "width",
        "Proposed cycleway width",
    ),
    (
        rf"(?:NEW )?(BRIDGE|BOARDWALK|FOOTBRIDGE|RAMP|VIADUCT) LENGTH APPROX\.? ({_METRES}\.?)(?: BOARDWALK TO BE| PROPOSED)?",
        "length",
        "Approximate {} length",
    ),
    (
        rf"(?:PRUNED TO GIVE )?CLEARANCE OF ({_METRES}) ABOVE (?:NEW |EXISTING )?PATH",
        "clearance",
        "Clearance above path",
    ),
    (
        rf"{_MIN} ({_VALUE}) HEADROOM(?: TO (?:PROPOSED |EXISTING )?(?:CARRIAGEWAY|[AM]\d{{1,4}}))?",
        "clearance",
        "Minimum headroom",
    ),
    (rf"({_VALUE}) {_MIN} HEADROOM", "clearance", "Minimum headroom"),
    (
        rf"(?:UNDERPASS )?{_MIN} HEADROOM ({_METRES}) ABOVE FINISHED ROAD LEVEL",
        "clearance",
        "Minimum headroom above finished road level",
    ),
    (
        rf"(?:PIPE BRIDGE WITH )?{_MIN} CLEAR HEADROOM OF ({_METRES}) ABOVE GROUND LEVEL(?: AT THE LANDWARD END)?",
        "clearance",
        "Minimum clear headroom above ground level",
    ),
    (
        rf"MAX(?:IMUM)?\.? HEIGHT OF BRIDGE ABOVE GROUND LEVEL TO BE ({_METRES})",
        "height",
        "Maximum bridge height above ground level",
    ),
    (
        rf"TRAFFIC CLEARANCE ENVELOPE ({_METRES}) HIGH",
        "clearance",
        "Traffic clearance envelope height",
    ),
    (
        rf"(?:REINFORCED CONCRETE )?CIRCULAR COLUMNS? ({_METRES}) [Ø⌀]\.?",
        "diameter",
        "Circular column diameter",
    ),
    (
        rf"({_METRES}) [Ø⌀] BORED CAST IN[- ]SITU (?:REINFORCED )?CONCRETE PILES?(?:, (?:TWO|THREE|FOUR) PER PIER)?\.?",
        "diameter",
        "Bored pile diameter",
    ),
    (rf"({_VALUE}) HEADROOM", "clearance", "Headroom"),
    (rf"({_VALUE}) CLEAR SPAN", "span", "Clear span"),
    (rf"({_VALUE}) SHARED USE PATH \(CLEAR SPAN\)", "span", "Shared use path clear span"),
    (rf"({_VALUE}) CLEARANCE STRIP", "width", "Clearance strip width"),
    (
        rf"CONSTRUCTION DEPTH ({_METRES}) \(INCLUDING SURFACING\)",
        "depth",
        "Construction depth including surfacing",
    ),
    (
        rf"({_VALUE}) SEGMENTAL PRECAST CONCRETE UNITS",
        "length",
        "Extent of segmental precast concrete units",
    ),
)
_COMPILED = [(re.compile(pattern), kind, label) for pattern, kind, label in _CAPTIONS]
_SPAN = re.compile(
    rf"(?:(?P<first>~?{_VALUE}) (?P<pre>(?:CLEAR )?(?:SQUARE |SKEW )?)SPAN|"
    rf"SPAN (?P<last>~?{_VALUE})(?: \((?P<post>SKEW|SQUARE)\))?)"
)
_NAVIGATION = re.compile(
    rf"(?:BASCULE BRIDGE )?{_MIN} ({_METRES}) WIDE [X×] ({_METRES}) HIGH (?:CLEAR )?"
    r"NAVIGATION ENVELOPE(?: AT MHWS)?(?: \(BRIDGE (CLOSED|LOWERED) POSITION\))?"
)


def _text(row):
    return " ".join(w.text.upper() for w in row)


def _marked(group, words, note, kind, label, fig):
    """The unit comes from the same token or an unambiguous sheet note."""
    raw = fig.text.upper().rstrip(".").removeprefix("~")
    explicit = raw.endswith("M")
    if not explicit:
        if not note or note["unit"] not in {"mm", "m"}:
            return
        if note["unit"] == "m" and not re.fullmatch(r"(?:0|[1-9]\d{0,2})\.\d{1,3}", raw):
            return
        if note["unit"] == "mm" and not re.fullmatch(r"[1-9]\d{2,5}", raw):
            return
    if not labels._clear(group, words):
        # On a wrapped sentence, "to accommodate" and "typical high
        # water" can occur above the note without qualifying the size.
        # Require the exact predecessor and re-check all other neighbours.
        start = group[0]
        if start.token not in {"ACCOMMODATE", "BOARDWALK"}:
            return
        line = sorted(
            (
                v
                for v in words
                if 0.8 < (start.cy - v.cy) / start.height < 1.55
                and start.left - start.height < v.cx < group[-1].right + 4 * start.height
            ),
            key=lambda w: w.cx,
        )
        if not re.fullmatch(
            r"(?:STRUCTURE \(SEE APPENDIX \d+/\d+\) TO|TO LIMIT OF TYPICAL HIGH WATER FLOOD\. NEW)",
            _text(line),
        ) or not labels._clear(group, [v for v in words if v not in line]):
            return
    if item := dim._candidate(
        kind,
        label,
        fig,
        raw[:-1] if explicit else raw,
        "m" if explicit else note["unit"],
        "value" if explicit else "sheet_note",
        "layout",
        note=None if explicit else note,
        ref=join(group),
    ):
        item["context"] = (
            f"{label} as annotated. Check the feature, extent, qualifiers and issue on the sheet."
        )
        yield item


def _caption(group, words, note):
    text = _text(group)
    if _UNCERTAIN.search(text.replace("CYCLEWAY/FOOTPATH", "").replace("FOOTPATH/CYCLEWAY", "")):
        return
    if re.fullmatch(rf"{_MIN} HEADROOM(?: CLEARANCE)? = {_METRES}", text):
        # Keep an equality literal. A continuation can turn a stated minimum
        # into one term of a calculation or an alternative.
        fig, first = group[-1], group[0]
        h = fig.height
        if not any(
            w not in group
            and first.left - 2 * h < w.cx < fig.right + 3 * h
            and abs(w.cy - fig.cy) < 1.6 * h
            and (
                abs(w.cy - fig.cy) < 0.51 * h
                or _UNCERTAIN.search(w.text.upper())
                or re.fullmatch(
                    r"[+−*/=-]|M|MM|CM|FT|IN|AOD|PLUS|LESS|ALLOWANCE", w.token or w.text
                )
            )
            for w in words
        ):
            yield from _marked(group, words, note, "clearance", "Minimum headroom", fig)
        return
    if re.fullmatch(rf"{_VALUE} {_MIN} CLEAR", text):
        # 'Clear' can also refer to headroom. Require the two adjacent
        # verge captions to establish the horizontal direction.
        fig = group[0]
        if all(
            any(
                v.token == "VERGE"
                and 1.3 < (fig.cy - v.cy) / fig.height < 4.2
                and 2 < sign * (v.cx - fig.cx) / fig.height < 10
                for v in words
            )
            for sign in (-1, 1)
        ):
            yield from _marked(
                group, words, note, "width", "Minimum clear width between verges", fig
            )
        return
    if match := _LONG.fullmatch(text):
        label = match[2].rstrip(".").capitalize() + " length"
        yield from _marked(group, words, note, "length", label, group[0])
        return
    if match := _SPAN.fullmatch(text):
        fig = group[0 if match["first"] else 1]
        part = (match["pre"] or match["post"] or "").strip()
        label = (part.lower() + " " if part else "") + "span"
        if fig.text.startswith("~"):
            label = "approximate " + label
        yield from _marked(group, words, note, "span", label.capitalize(), fig)
        return
    if match := _NAVIGATION.fullmatch(text):
        position = f", bridge {match[3].lower()}" if match[3] else ""
        if " AT MHWS" in text:
            position += " at MHWS"
        for index, kind, dimension in [(1, "width", "width"), (2, "clearance", "height")]:
            label = f"Minimum navigation {dimension}{position}"
            fig = group[text[: match.start(index)].count(" ")]
            yield from _marked(group, words, note, kind, label, fig)
        return
    for regex, kind, label in _COMPILED:
        if match := regex.fullmatch(text):
            if match.lastindex == 2:
                label = label.format(match[1].lower())
            fig = group[text[: match.start(match.lastindex)].count(" ")]
            yield from _marked(group, words, note, kind, label, fig)
            return


def _chunks(row):
    # Segmentation can join two length captions on a single baseline.
    start = 0
    for i, (a, b) in enumerate(zip(row, row[1:]), 1):
        if b.left - a.right > 1.35 * min(a.height, b.height):
            yield row[start:i]
            start = i
    yield row[start:]


def _following(row, rows):
    """Only follow one unambiguous left-aligned or centred line."""
    anchor = join(row)
    h = row[0].height
    near = []
    for other in rows:
        if not 0.72 * h < other[0].cy - row[0].cy < 1.78 * h:
            continue
        if not all(0.68 < v.height / h < 1.35 for v in other):
            continue
        offset = min(
            abs(anchor.left - other[0].left),
            abs(anchor.cx - join(other).cx),
            abs(anchor.right - other[-1].right),
        )
        if offset < 0.85 * h:
            near.append(other)
    if len(near) == 1:
        return near[0]


_EARTHWORK = re.compile(
    r"APPROXIMATE (HEIGHT|DEPTH) OF (EMBANKMENT|CUTTING|STRUCTURE \(ROAD LEVEL\)) "
    r"(ABOVE|BELOW) EXISTING GROUND LEVEL"
    r"(?: AT CH(?:AINAGE)?\.? ([0-9]{1,6}(?:\.[0-9]{1,3})?M))?"
    rf" = ({_METRES})"
)


def _courses(rows, words):
    """Only select the stated course thickness, never aggregate size or binder grade."""
    for row in rows:
        if not 5 <= len(row) <= 34 or row[0].token not in {"BASE", "BINDER", "SURFACE", "SUBBASE"}:
            continue
        ix = [i for i, w in enumerate(row[:9]) if re.fullmatch(r"[1-9]\d{1,2}mm", w.text, re.I)]
        if not ix:
            continue
        i = ix[0]
        if not 2 <= i <= 6 or row[i - 1].text != "-" or i + 1 >= len(row):
            continue
        # Some CAD fonts leave expanded spaces inside COURSE and THICK.
        key = "".join(w.text.upper() for w in row[: i - 1])
        names = {
            "BASE": "Base",
            "BINDERCOURSE": "Binder course",
            "SURFACECOURSE": "Surface course",
            "SUB-BASE": "Sub-base",
        }
        if key not in names:
            continue
        j = i + 1
        while j < len(row) and j <= i + 4 and len("".join(w.text for w in row[i + 1 : j])) < 5:
            j += 1
        if "".join(w.text.upper() for w in row[i + 1 : j]) != "THICK":
            continue
        ref = row[:j]
        if (
            any(b.left - a.right > max(a.height, b.height) * 0.85 for a, b in zip(ref, ref[1:]))
            or any(
                v.token
                in {"NOT", "MIN", "MINIMUM", "MAX", "MAXIMUM", "NOMINAL", "APPROX", "VARIABLE"}
                for v in row[j : j + 1]
            )
            or not labels._clear(ref, words)
        ):
            continue
        value = row[i]
        if item := dim._candidate(
            "thickness",
            names[key] + " thickness",
            value,
            value.text[:-2],
            "mm",
            "value",
            "layout",
            ref=join(ref),
        ):
            item["context"] = (
                "Stated layer thickness. Check material, build-up and any subgrade conditions on the sheet."
            )
            yield item


def _features(chunks, words, note):
    """Keep the feature, stage and qualification on a wrapped sectional note."""
    tokens = {w.token for w in words}
    sections = bool(tokens & {"SECTION", "SECTIONS"})
    if not sections and "ELEVATION" not in tokens:
        return
    for group in chunks:
        if group[0].token not in {"EXISTING", "PROPOSED", "TYPICAL"} and not re.fullmatch(
            _METRES, group[0].text.upper()
        ):
            continue
        last = group
        phrase = group[:]
        for _ in range(3):
            t = _text(phrase)
            label = None
            if (
                sections
                and note
                and note["unit"] == "m"
                and {"FOOTWAYCYCLEWAY", "SHARED"} <= tokens
                and (
                    m := re.fullmatch(
                        rf"(PROPOSED) {_METRES} (SHARED FOOTWAY/CYCLEWAY|VERGE|ISLAND|CARRIAGEWAY)",
                        t,
                    )
                )
            ):
                label = f"Proposed {m[2].lower()} width"
                kind, fig = "width", phrase[1]
            elif (
                sections
                and note
                and note["unit"] == "m"
                and "SHARED" in tokens
                and re.fullmatch(rf"EXISTING {_METRES} DRAINAGE DITCH", t)
            ):
                label = "Existing drainage ditch width in section"
                kind, fig = "width", phrase[1]
            elif sections and re.fullmatch(rf"{_METRES} HIGH POST AND RAIL FENCING(?: TYPE)?", t):
                label = "Post and rail fence height"
                kind, fig = "height", phrase[0]
            elif re.fullmatch(rf"{_METRES} HIGH ACOUSTIC BARRIER(?: \(SHOWN INDICATIVELY\))?", t):
                label = ("Indicative " if t.endswith(")") else "") + "acoustic barrier height"
                kind, fig = "height", phrase[0]
            elif re.fullmatch(
                rf"TYPICAL [A-Z]\d[A-Z]? PARAPET {_METRES} HIGH WITH FULL HEIGHT INFILL", t
            ):
                label = "Typical parapet height with full-height infill"
                kind, fig = "height", phrase[3]
            if label:
                yield from _marked(phrase, words, note, kind, label[0].upper() + label[1:], fig)
                break
            last = _following(last, chunks)
            if not last or len(last) + len(phrase) > 13:
                break
            phrase += last


def _earthwork(first, chunks, words):
    """Keep a relative height separate from the station and from absolute levels."""
    group = first[:]
    last = first
    for _ in range(3):
        if any(w.text == "=" for w in last):
            break
        last = _following(last, chunks)
        if (
            not last
            or abs(last[0].left - first[0].left) > first[0].height
            or len(group) + len(last) > 20
        ):
            return
        group.extend(last)
    match = _EARTHWORK.fullmatch(_text(group))
    if not match or not labels._clear(group, words):
        return
    name, feature, side, station, value = match.groups()
    if (name == "HEIGHT") != (side == "ABOVE"):
        return
    if feature in {"CUTTING", "EMBANKMENT"} and (feature == "CUTTING") != (name == "DEPTH"):
        return
    # Only the complete, explicit result after the equals sign is a size.
    # A cumulative distance in metres may be larger by several orders of magnitude.
    fig = group[-1]
    if len(last) < 2 or last[-2].text != "=" or fig.text.upper() != value:
        return
    if fig.left - last[-2].right > fig.height or any(
        v not in group
        and abs(v.cy - fig.cy) < fig.height * 0.52
        and -fig.height < v.left - fig.right < fig.height * 2.5
        for v in words
    ):
        return
    item = dim._candidate(
        name.lower(),
        f"Approximate {name.lower()} of {feature.lower()}",
        fig,
        value[:-1],
        "m",
        "value",
        "layout",
        ref=join(group),
    )
    if item:
        where = f" at chainage {station[:-1]} m" if station else ""
        item["context"] = (
            f"Approximate {name.lower()} {side.lower()} existing ground level{where}. "
            "Check the profile, datum and issue before using this value."
        )
        yield item


def _paragraphs(rows, words, note):
    chunks = [g for row in rows for g in _chunks(row) if len(g) <= 16]
    if len(chunks) > 950:
        return
    yield from _features(chunks, words, note)
    starts = {
        "NEW",
        "PROPOSED",
        "CLEARANCE",
        "PRUNED",
        "UNDERPASS",
        "PIPE",
        "TRAFFIC",
        "BASCULE",
        "CIRCULAR",
        "MINIMUM",
        "MIN",
        "MAXIMUM",
        "MAX",
        "FOOTPATH",
        "CONSTRUCTION",
    }
    for group in chunks:
        if group[0].text in {"·", "•"}:
            group = group[1:]
        if not group:
            continue
        if group[0].token == "APPROXIMATE" and note and note["unit"] == "m":
            yield from _earthwork(group, chunks, words)
        multi = (
            group[0].token in starts
            or (
                len(group) == 1
                and re.fullmatch(_VALUE, group[0].text.upper())
                and any(w.token in {"HEADROOM", "SEGMENTAL"} for w in words)
            )
            or (
                re.fullmatch(_VALUE, group[0].text.upper())
                and len(group) >= 2
                and group[1].text.upper()
                in {
                    "MIN",
                    "MIN.",
                    "MINIMUM",
                    "Ø",
                    "⌀",
                    "WIDE",
                    "CLEAR",
                    "SHARED",
                    "CLEARANCE",
                }
            )
        )
        if not (multi or any(w.text[:1].isdigit() or w.text.startswith("~") for w in group)):
            continue
        if multi:
            full = group.copy()
            row = group
            for _ in range(3):
                row = _following(row, chunks)
                if not row:
                    break
                full += row
                if len(full) > 20:
                    break
                if group[0].token == "FOOTPATH" and len(full) == 2 and note and note["unit"] == "m":
                    fig = full[1]
                    if (
                        re.fullmatch(r"\(\d{1,2}\.\d{1,3}\)", fig.text)
                        and abs(fig.cx - group[0].cx) < fig.height * 0.42
                        and labels._clear(full, words)
                    ):
                        yield from widths._value(
                            fig,
                            group[0],
                            note,
                            "Parenthesised footpath width",
                            number=fig.text[1:-1],
                        )
                        break
                if group[0].token == "BASCULE" and "POSITION)" not in _text(full) and _ < 2:
                    continue
                found = list(_caption(full, words, note))
                if found:
                    yield from found
                    break
        if len(group) > 1:
            yield from _caption(group, words, note)


def _stacked_headroom(words, note):
    """Read a complete centred minimum, including a literal metre unit."""
    for head in words:
        if head.text.upper() != "HEADROOM" or not 1.5 < head.height < 18:
            continue
        h = head.height
        nearby = [
            w
            for w in words
            if abs(w.cy - head.cy) < 3 * h and max(head.left - w.right, w.left - head.right) < 6 * h
        ]
        same = sorted(
            (
                w
                for w in nearby
                if abs(w.cy - head.cy) < h * 0.5 and head.left <= w.left < head.right + 2.2 * h
            ),
            key=lambda w: w.cx,
        )
        if same == [head]:
            below = [
                w
                for w in nearby
                if 0.85 < (w.cy - head.cy) / h < 1.65 and abs(w.cx - head.cx) < 0.42 * h
            ]
            if len(below) != 1:
                continue
            line = [head, *below]
        elif (
            len(same) == 3
            and same[0] == head
            and same[1].text == "="
            and all(-0.08 * h <= b.left - a.right < 0.72 * h for a, b in zip(same, same[1:]))
        ):
            line = same
        else:
            continue
        fig = line[-1]
        if not re.fullmatch(r"[1-9]\d?\.\d{1,3}M", fig.text.upper()):
            continue
        box = join(line)
        above = [
            w
            for w in nearby
            if 0.85 < (head.cy - w.cy) / h < 1.65 and abs(w.cx - box.cx) < 0.45 * h
        ]
        if len(above) != 1 or above[0].text.upper() != "MINIMUM":
            continue
        group = above + line
        if not all(0.75 < v.height / h < 1.33 for v in (above[0], fig)):
            continue
        if any(
            w not in group
            and max(box.left - w.right, w.left - box.right) < 1.8 * h
            and above[0].cy - 1.55 * h < w.cy < fig.cy + 1.6 * h
            and (
                above[0].cy - 0.6 * h < w.cy < fig.cy + 0.6 * h
                or _UNCERTAIN.search(w.text.upper())
                or re.search(r"[\d+−*/=≤≥><-]", w.text)
                or w.token in {"M", "MM", "FT", "IN", "AOD", "LESS", "ALLOWANCE", "PLUS"}
            )
            for w in nearby
        ):
            continue
        yield from _marked(group, words, note, "clearance", "Minimum headroom", fig)


def _in_orientation(words, note, tokens, turn, vertical, restore):
    rows = list(dim._segments(words))
    if len(rows) > 950:
        return
    if {"MINIMUM", "HEADROOM"} <= tokens and sum(w.token == "HEADROOM" for w in words) <= 32:
        yield from _stacked_headroom(words, note)
    if not turn:
        if {"CONSTRUCTION", "PAVEMENT"} <= tokens or (
            {"CONSTRUCTION", "SUBBASE"} <= tokens and tokens & {"HRA", "SMA"}
        ):
            from . import pavement_layers

            yield from pavement_layers.read(rows, words)
        if {"COURSE", "THICK"} <= tokens:
            yield from _courses(rows, words)
        yield from widths.labelled_metres(words, tokens)
        if tokens & {"SECTION", "SECTIONS"} and tokens & {"CARRIAGEWAY", "LANE"}:
            from . import road_profiles

            yield from road_profiles.read(words)
        if note:
            from . import deck_details

            yield from deck_details.read(rows, words, note, tokens, vertical, restore)
            yield from cross_sections.read(rows, words, tokens, note, vertical, restore)
            if {
                "CARRIAGEWAY",
                "STRIP",
                "VERGE",
                "SECTION",
            } <= tokens and not tokens & labels._BRIDGE:
                yield from widths.read(rows, words, note)
        if (
            note
            and note["unit"] in {"m", "mm"}
            and (tokens & labels._BRIDGE or {"RETAINING", "WALL"} <= tokens)
        ):
            from . import span_rows

            yield from span_rows.intervals(rows, words, note, labels._clear)
    if turn and note and note["unit"] == "m" and sum(w.token == "CARRIAGEWAY" for w in words) >= 2:
        yield from widths.read(rows, words, note)
        yield from cross_sections._turned_components(rows, words, note)
    yield from _paragraphs(rows, words, note)


def read(words, vertical, note, existing, restore):
    tokens = {w.token for w in words}
    if not tokens & (
        labels._BRIDGE
        | {
            "CYCLEWAY",
            "CYCLEWAYFOOTPATH",
            "SECTION",
            "SECTIONS",
            "LANE",
            "BOARDWALK",
            "FOOTPATH",
            "PEDESTRIAN",
            "CARRIAGEWAY",
            "RETAINING",
            "JETTY",
            "EMBANKMENT",
            "CUTTING",
            "PIER",
            "PAVEMENT",
        }
    ):
        return
    if note and note["method"] != "layout":
        note = None
    seen = list(existing)
    for turn, group in [(0, words), *(vertical or {}).items()]:
        if not group or len(group) > 2600:
            continue
        for item in _in_orientation(group, note, tokens, turn, vertical, restore):
            if turn:
                for key in ("bbox", "label_bbox"):
                    item[key] = restore(item[key], turn)
                item["rotate_ccw"] = turn
            if labels._fresh(item, seen):
                seen.append(item)
                yield item
