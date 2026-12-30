"""Read dimension captions in displayed coordinates, including vertical text.

Only transcribe numbers printed on the sheet. Never turn the distance between
two graphics into a measurement, or treat an opening as a verified clearance.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from . import dimensions as dim
from .title_block import join

_FIGURE = re.compile(r"[1-9]\d{2,5}")
_LIMIT = re.compile(
    r"\b(?:APPROX\w*|MAX\w*|MIN\w*|TYP\w*|NOM\w*|TBC|VAR\w*|CIRCA|ONLY|OR|"
    r"ASSUMED|ESTIMATED|EXCL\w*|EXCEPT|REDUCED|SUBJECT|PLUS|LESS)\b|[±+≈<>~≤≥%]",
    re.I,
)
_BRIDGE = {
    "BRIDGE",
    "BRIDGES",
    "FOOTBRIDGE",
    "OVERBRIDGE",
    "UNDERBRIDGE",
    "SUBWAY",
    "UNDERPASS",
    "CULVERT",
    "CULVERTS",
    "VIADUCT",
    "OVERPASS",
    "GANTRY",
}


def overprinted_units(words, glyphs):
    """Only repair an exactly overprinted general unit note, never the figures."""
    counts = {"".join(c * n for c in "DIMENSIONS"): n for n in range(2, 13)}
    if not any(w.token in counts for w in words):
        return words
    if len(glyphs) > 24000:
        return words
    pairs = Counter(glyphs)
    edits = {}
    for row in dim._segments(words):
        if not 4 <= len(row) <= 20:
            continue
        repeat = next((counts[w.token] for w in row if w.token in counts), None)
        if not repeat or any(w.text != "".join(c * repeat for c in w.text[::repeat]) for w in row):
            continue
        clean = [replace(w, text=w.text[::repeat]) for w in row]
        phrase = join(clean).text
        if not re.fullmatch(
            r"(?:\d{1,2}\. )?ALL DIMENSIONS (?:ARE )?IN (?:MILLIMETRES|MM|METRES|M)"
            r"(?:\.|, ALL CHAINAGES, LEVELS| UNLESS (?:NOTED|STATED) OTHERWISE\.?)?",
            phrase,
            re.I,
        ):
            continue
        evidence = join(row)
        selected = [
            c
            for c in pairs
            if evidence.left <= c.cx <= evidence.right and evidence.top <= c.cy <= evidence.bottom
        ]
        if all(pairs[c] == repeat for c in selected) and "".join(
            c.text for c in sorted(selected, key=lambda c: c.left)
        ) == phrase.replace(" ", ""):
            # Only use repaired letters in the unit parser. A list heading
            # can also be overprinted but unrelated numbers must stay literal.
            edits.update(zip(row, clean, strict=True))
    return [edits.get(w, w) for w in words] if edits else words


def overprinted_widths(words, glyphs):
    """Read a group of identical, twice-plotted road section annotations.

    Keep this pass separate from all other text and unit parsing. For example,
    a literal 11 mm annotation must never turn into a one-metre hard strip.
    An extra digit, shifted layer or missing copy invalidates a whole word.
    """
    tokens = {w.token for w in words}
    if (
        not {"LLAANNEE", "VVEERRGGEE", "HHAARRDDSSTTRRIIPP"} <= tokens
        or not {"SECTION", "SECTIONS"} & tokens
        or len(glyphs) > 24000
        or len(words) > 2600
    ):
        return []
    from .sections import excludes_width, general_metres, road_widths
    from .title_block import bbox

    notes = dim.unit_notes(words, "layout")
    if not notes or not all(general_metres(n) for n in notes):
        return []
    counts = Counter(glyphs)
    doubled = {
        w: w.text[::2]
        for w in words
        if 1.5 <= w.height <= 18
        and 2 <= len(w.text) <= 42
        and w.text == "".join(c * 2 for c in w.text[::2])
    }
    lanes = [w for w, s in doubled.items() if s.upper() == "LANE"]
    if not 2 <= len(lanes) <= 64 or len(doubled) > 300:
        return []
    # Index horizontal characters by row. Include single letters and any
    # other material in a word's box when checking for conflicting layers.
    bands = {}
    for char in counts:
        bands.setdefault(int(char.cy // 8), []).append(char)
    changes = {}
    for w, value in doubled.items():
        if not re.fullmatch(
            r"(?:\d{1,2}(?:\.\d{1,3})?m|[1-9]|verge|lane|hardstrip|hard|shoulder|cycle/footpath)",
            value,
            re.I,
        ):
            continue
        if value.isdigit() and not any(
            abs(lane.cy - w.cy) < 0.4 * w.height and 0 <= w.left - lane.right < w.height
            for lane in lanes
        ):
            continue
        letters = sorted(
            (
                c
                for row in range(int(w.top // 8), int(w.bottom // 8) + 1)
                for c in bands.get(row, ())
                if w.left <= c.cx <= w.right and w.top <= c.cy <= w.bottom
            ),
            key=lambda c: c.cx,
        )
        if (
            len(letters) == len(value)
            and all(counts[c] == 2 for c in letters)
            and "".join(c.text for c in letters) == value
            and all(a.cx < b.cx for a, b in zip(letters, letters[1:]))
            and letters[0].left == w.left
            and letters[-1].right == w.right
        ):
            changes[w] = replace(w, text=value)
    if not {"LANE", "VERGE", "HARDSTRIP"} <= {w.token for w in changes.values()}:
        return []
    # A duplicated "min" or "varies" must still veto the nearby width.
    # Only replace unverified words for exclusion, never to supply a figure
    # or caption. Preserve every other neighbouring token.
    checked = []
    for w in words:
        if w in doubled and excludes_width(short := replace(w, text=doubled[w])):
            checked.append(short)
        else:
            checked.append(changes.get(w, w))
    rows = list(dim._segments(checked))
    numeric = {tuple(bbox(w)) for w in changes.values() if w.text.endswith("m")}
    captions = {tuple(bbox(w)) for w in changes.values() if w.text.isalpha()}
    found = []
    for item in road_widths(rows, notes[0], dim._candidate):
        if tuple(item["bbox"]) not in numeric or item["unit_basis"] != "value":
            continue
        # Require the complete caption, including a lane index or a second
        # word on a separate line, to have the same two copies.
        box = tuple(item["label_bbox"])
        if box not in captions:
            x, y, r, b = box
            parts = [w for w in words if x <= w.cx <= r and y <= w.cy <= b]
            if not parts or not all(w in changes for w in parts) or tuple(bbox(join(parts))) != box:
                continue
        found.append(item)
    return found if len(found) >= 4 else []


def profile_words(words, glyphs):
    """Separate joined or exactly overprinted captions in the visible layer.

    Keep a real box for the value. Never split by estimated character width
    or deduplicate digits based on the text alone.
    """
    components = {"VERGEVERGE": 5, "EARTHWORKSHARDSTRIP": 10}
    candidates = [
        w
        for w in words
        if w.text.upper().startswith(("HEADROOM=", "HHEEAADDRROOOOMM"))
        or w.text.upper() in components
    ]
    if len(glyphs) > 24000 or not 1 <= len(candidates) <= 24:
        return words
    counts = Counter(glyphs)
    changes = {}

    def letters(word, copies):
        chars = sorted(
            (
                c
                for c in counts
                if word.left <= c.cx <= word.right and word.top <= c.cy <= word.bottom
            ),
            key=lambda c: c.left,
        )
        if (
            chars
            and all(counts[c] == copies and len(c.text) == 1 for c in chars)
            and "".join(c.text * copies for c in chars) == word.text
            and all(a.cx < b.cx for a, b in zip(chars, chars[1:]))
        ):
            return chars
        return []

    for word in candidates:
        if split := components.get(word.text.upper()):
            chars = letters(word, 1)
            # A real gap between captions, larger than the gaps in either
            # single word. Each column still needs its own aligned number.
            if chars:
                gaps = [b.left - a.right for a, b in zip(chars, chars[1:])]
                gap = gaps.pop(split - 1)
                if gap > max(0.06 * word.height, 1.75 * max(gaps)):
                    changes[word] = [join(chars[:split], ""), join(chars[split:], "")]
            continue
        if re.fullmatch(r"HEADROOM=[1-9]\d?\.\d{1,3}M", word.text.upper()):
            if chars := letters(word, 1):
                changes[word] = [
                    join(chars[:8], ""),
                    chars[8],
                    join(chars[9:], ""),
                ]
            continue
        if word.token != "HHEEAADDRROOOOMM":
            continue
        h = word.height
        row = sorted(
            (
                w
                for w in words
                if abs(w.cy - word.cy) < 0.4 * h and word.left <= w.left < word.right + 2 * h
            ),
            key=lambda w: w.left,
        )
        if len(row) != 3 or row[0] != word or row[1].text != "==":
            continue
        heading = [
            w
            for w in words
            if w.text[::2].upper() == "MINIMUM"
            and (
                (0.8 * h < word.cy - w.cy < 1.7 * h and abs(w.cx - join(row).cx) < h * 0.45)
                or (abs(word.cy - w.cy) < 0.4 * h and 0 <= word.left - w.right < 0.7 * h)
            )
        ]
        if len(heading) != 1:
            continue
        if not re.fullmatch(r"[1-9]\d?\.\d{1,3}M", row[-1].text[::2].upper()):
            continue
        # Check *every* character, including punctuation, the unit and the
        # matching header. A shifted copy or third layer is ambiguous.
        if all(letters(w, 2) for w in heading + row):
            for w in heading + row:
                changes[w] = [replace(w, text=w.text[::2])]
    return [v for w in words for v in changes.get(w, [w])] if changes else words


def _clear(group, words):
    """Decline clipped phrases, e.g. a cropped 'maximum' or a second unit."""
    box = join(group)
    h = group[0].height
    return not any(
        v not in group
        and (
            (
                abs(v.cy - group[0].cy) < 0.42 * h
                and max(group[0].left - v.right, v.left - group[0].right) < 0.46 * h
            )
            or (
                box.top - h < v.cy < box.bottom + 0.64 * h
                and box.left - 1.6 * h < v.cx < box.right + 1.6 * h
                and (
                    _LIMIT.search(v.text)
                    or v.token in {"TO", "NOT", "TOLERANCE", "MM", "METRES", "M", "FT", "CM", "OR"}
                )
            )
        )
        for v in words
    )


def _after(row, rows, *, limit=6):
    """A second, centred line in the same type size."""
    anchor = join(row)
    for other in rows:
        if not 1 <= len(other) <= limit:
            continue
        h = anchor.height
        if not (0.72 * h < other[0].cy - anchor.cy < 1.9 * h):
            continue
        if abs((other[0].left + other[-1].right) / 2 - anchor.cx) > h:
            continue
        if all(0.75 * h < w.height < 1.33 * h for w in other):
            yield other


def _headings(row, rows):
    if len(row) == 2 and row[1].token == "HEADROOM":
        # A left-aligned continuation can name the envelope on a second row.
        for other in rows:
            if (
                len(other) == 1
                and other[0].token == "ENVELOPE"
                and abs(other[0].left - row[0].left) < row[0].height * 0.55
                and 0.75 < other[0].height / row[0].height < 1.35
                and 0.9 < (other[0].cy - row[0].cy) / row[0].height < 1.85
            ):
                yield "clearance", row + other, "Headroom envelope"
        return
    if len(row) == 2 and row[1].token in {"NOM", "NOMINAL", "MIN", "MINIMUM"}:
        adjective = "Nominal " if row[1].token.startswith("NOM") else "Minimum "
        for other in _after(row, rows, limit=1):
            if (
                other[0].token == "FREEBOARD"
                or adjective == "Nominal "
                and other[0].token == "HEADROOM"
            ):
                yield "clearance", row + other, adjective + other[0].token.lower()
    if len(row) == 3 and row[1].token in {"HEADROOM", "CLEARANCE"} and row[2].token == "ENVELOPE":
        yield "clearance", row, row[1].token.capitalize() + " envelope"
        return
    if (
        len(row) == 3
        and row[1].token in {"MIN", "MINIMUM"}
        and row[2].token in {"HEADROOM", "CLEARANCE"}
    ):
        yield "clearance", row, "Minimum " + row[2].token.lower()
    if len(row) > 2 or (len(row) == 2 and row[1].token not in {"MIN", "MINIMUM"}):
        return
    prefix = "Minimum " if len(row) == 2 else ""
    for other in _after(row, rows):
        name = " ".join(w.token for w in other)
        if not prefix and name in {
            "MIN HEADROOM",
            "MINIMUM HEADROOM",
            "MIN CLEARANCE",
            "MINIMUM CLEARANCE",
        }:
            yield "clearance", row + other, "Minimum " + name.split()[-1].lower()
        if name in {"HEADROOM", "CLEARANCE"}:
            tails = [
                last
                for last in _after(other, rows)
                if len(last) == 1 and last[0].token == "ENVELOPE"
            ]
            if tails:
                for last in tails:
                    yield (
                        "clearance",
                        row + other + last,
                        (prefix + name.lower() + " envelope").capitalize(),
                    )
            elif prefix:
                yield "clearance", row + other, prefix + name.lower()
        if name in {"HEADROOM ENVELOPE", "CLEARANCE ENVELOPE"}:
            yield "clearance", row + other, (prefix + name.lower()).capitalize()
        if name == "CLEAR HEIGHT":
            yield "height", row + other, (prefix + "clear height").capitalize()
        if name == "CLEAR":
            for last in _after(other, rows):
                if len(last) == 1 and last[0].token == "HEIGHT":
                    yield "height", row + other + last, (prefix + "clear height").capitalize()
        if name == "WIDTH PROW" and prefix:
            yield "width", row + other, "Minimum width (PROW)"


def _minimums(words, rows, note):
    if len(rows) > 950:
        return
    for row in rows:
        if not 1 <= len(row) <= 3:
            continue
        fig = row[0]
        size = re.fullmatch(r"([1-9]\d{0,3}(?:\.\d{1,3})?)(mm|m)", fig.text, re.I)
        if size:
            number, unit = size[1], size[2].lower()
        elif _FIGURE.fullmatch(fig.text) and note and note["unit"] == "mm":
            number, unit = fig.text, "mm"
        else:
            continue
        if not 1.6 <= fig.height <= 13:
            continue
        matches = list(_headings(row, rows))
        if len(matches) != 1:
            continue
        kind, group, title = matches[0]
        if not _clear(group, words):
            continue
        if item := dim._candidate(
            kind,
            title,
            fig,
            number,
            unit,
            "value" if size else "sheet_note",
            "layout",
            note=None if size else note,
            ref=join(group[1:]),
        ):
            yield {
                **item,
                "raw": join(group).text,
                "context": f"{title} on the drawing. Check the section and allowances. Verify actual clearance separately.",
            }


def _parapet(row, rows, words):
    """Follow a single, aligned note. Exclude a nearby but unrelated parapet."""
    if row[1].token != "HIGH":
        return
    group = list(row)
    first = row[0]
    for depth in range(3):
        if "PARAPET" in {w.token for w in group}:
            phrase = join(group).text.upper()
            if (
                not _LIMIT.search(phrase.removesuffix(" (TYP.)"))
                and not re.search(
                    r"\b(?:WALL|RAILINGS?|FENCE|BARRIER|POSTS?|AND|EXISTING|KERB|SIGNS?)\b"
                    r".*\bPARAPET\b",
                    phrase,
                )
                and _clear(group, words)
            ):
                return join(group[1:])
            return
        if depth == 2:
            break
        last = group[-1]
        next_rows = [
            other
            for other in rows
            if len(other) <= 8
            and 0.84 < (other[0].cy - last.cy) / first.height < 1.85
            and (
                abs(other[0].left - first.left) < first.height * 0.62
                or abs(join(other).cx - join(row).cx) < first.height * 0.55
            )
            and all(0.77 < w.height / first.height < 1.25 for w in other)
        ]
        if len(next_rows) != 1:
            return
        group.extend(next_rows[0])


def _headroom(row, rows, words):
    """Keep the surface or route named in an explicit clear headroom note."""
    if len(row) not in (3, 4) or [w.token for w in row[1:3]] != ["CLEAR", "HEADROOM"]:
        return
    fig = row[0]
    size = re.fullmatch(r"([1-9]\d?(?:\.\d{1,3})?)M", fig.text.upper())
    if not size or len(row) == 4 and row[3].token != "ON":
        return
    tails = [
        other
        for other in rows
        if len(other) <= 6
        and 0.84 < (other[0].cy - fig.cy) / fig.height < 1.7
        and abs(other[0].left - fig.left) < 0.35 * fig.height
    ]
    if len(tails) != 1:
        return
    full = row + tails[0]
    caption = join(full[1:])
    if not re.fullmatch(
        r"CLEAR HEADROOM ON (?:CANAL|TOWPATH|(?:NON-VEHICULAR )?ACCESS TRACK|FOOTPATH|CYCLEWAY|CARRIAGEWAY)\.?",
        caption.text.upper(),
    ):
        return
    if not _clear(full, words):
        return
    if item := dim._candidate(
        "clearance",
        caption.text.rstrip(".").capitalize(),
        fig,
        size[1],
        "m",
        "value",
        "layout",
        ref=caption,
    ):
        yield {
            **item,
            "raw": join(full).text,
            "context": "Check the leader and surface datum. Verify clearance independently.",
        }


def _specified(rows, words, note):
    """Use complete printed phrases with an explicit dimension role."""
    metric = note and note["unit"] == "mm" and note["method"] == "layout"
    for row in rows:
        if not 1 <= len(row) <= 15 or not 2 <= row[0].height <= 14:
            continue
        phrase = join(row).text.upper()
        fig = row[0]
        if not re.search(r"\d", phrase):
            continue
        if not _clear(row, words):
            continue
        if len(row) == 1:
            if metric and (m := re.fullmatch(r"([1-9]\d{3,5})(SQUARE|SKEW)SPAN", phrase)):
                if item := dim._candidate(
                    "span",
                    m[2].capitalize() + " span",
                    fig,
                    m[1],
                    "mm",
                    "sheet_note",
                    "layout",
                    ref=fig,
                    note=note,
                ):
                    yield {**item, "context": "Check the span direction and the support lines."}
            continue
        if len(row) == 2 and re.fullmatch(r"MINIMUM [1-9]\d{2,3}MM", phrase):
            # Read all three lines of a rail clearance note.
            next_rows = [
                v for v in _after(row, rows) if join(v).text.upper() == "CLEARANCE FROM RAIL LEVEL"
            ]
            if len(next_rows) == 1:
                ends = [
                    v
                    for v in rows
                    if len(v) == 3
                    and join(v).text.upper() == "TO BRIDGE SOFFIT"
                    and 0.84 < (v[0].cy - next_rows[0][0].cy) / fig.height < 1.76
                    and abs(v[-1].right - row[-1].right) < fig.height
                ]
                if len(ends) == 1 and _clear(row + next_rows[0] + ends[0], words):
                    title = join(row + next_rows[0] + ends[0])
                    if item := dim._candidate(
                        "clearance",
                        "Minimum rail level to bridge soffit",
                        row[1],
                        row[1].text[:-2],
                        "mm",
                        "value",
                        "layout",
                        ref=title,
                    ):
                        yield {
                            **item,
                            "raw": title.text,
                            "context": "Check the stated rail datum, soffit and any alignment allowances.",
                        }
            continue
        if "CLEAR HEADROOM" in phrase:
            yield from _headroom(row, rows, words)
        if match := re.fullmatch(
            r"APPROX(?:IMATELY)?\.? ([1-9]\d{0,2}(?:\.\d{1,3})?)M CLEAR SPAN", phrase
        ):
            if item := dim._candidate(
                "span",
                "Approximate clear span",
                row[1],
                match[1],
                "m",
                "value",
                "layout",
                ref=join(row),
            ):
                yield {
                    **item,
                    "raw": join(row).text,
                    "context": "Approximate span only. Check which opening the note describes.",
                }
            continue
        if _LIMIT.search(phrase) and not re.fullmatch(
            r"\d+(?:MM)? \(?MIN\.?\)? (?:THK )?SURFACING(?: ON)?", phrase
        ):
            continue
        if re.fullmatch(r"[1-9]\d{1,3}MM SURFACING", phrase) or re.fullmatch(
            r"[1-9]\d{1,3}MM THICK IN-SITU", phrase
        ):
            surfacing = phrase.endswith("SURFACING")
            next_rows = (
                []
                if surfacing
                else [
                    v
                    for v in rows
                    if len(v) == 3
                    and join(v).text.upper() == "RC DECK SLAB"
                    and abs(v[0].left - fig.left) < fig.height * 0.55
                    and 0.9 < (v[0].cy - fig.cy) / fig.height < 1.7
                ]
            )
            if surfacing or (len(next_rows) == 1 and _clear(row + next_rows[0], words)):
                name = "Surfacing thickness" if surfacing else "In-situ RC deck slab thickness"
                title = join(row + (next_rows[0] if next_rows else []))
                if item := dim._candidate(
                    "thickness", name, fig, fig.text[:-2], "mm", "value", "layout", ref=title
                ):
                    yield {
                        **item,
                        "raw": title.text,
                        "context": "Verify the individual layer and any varying thickness.",
                    }
            continue
        if match := re.fullmatch(r"([1-9]\d{1,3})MM THICK (HEAD |WING )?WALL", phrase):
            name = " ".join(w.token for w in row[2:]).capitalize()
            if item := dim._candidate(
                "thickness",
                name + " thickness",
                fig,
                match[1],
                "mm",
                "value",
                "layout",
                ref=join(row[1:]),
            ):
                yield {**item, "context": "Check which wall the note refers to."}
        if match := re.fullmatch(r"([1-9]\d{0,2}(?:\.\d{1,3})?)M SPAN TO", phrase):
            bottom = [
                other for other in _after(row, rows) if join(other).text.upper() == "ABUTMENT FACES"
            ]
            if len(bottom) == 1 and _clear(row + bottom[0], words):
                caption = join(row[1:] + bottom[0])
                if item := dim._candidate(
                    "span",
                    "Span to abutment faces",
                    fig,
                    match[1],
                    "m",
                    "value",
                    "layout",
                    ref=caption,
                ):
                    yield {
                        **item,
                        "context": "Check the faces and whether the view is square or skew.",
                    }
        if (match := re.fullmatch(r"(\d{2,4})(?:MM)", fig.text, re.I)) and re.fullmatch(
            r"\d+MM MIN\.? SURFACING(?: ON)?", phrase
        ):
            if item := dim._candidate(
                "thickness",
                "Minimum surfacing thickness",
                fig,
                match[1],
                "mm",
                "value",
                "layout",
                ref=join(row[1:]),
            ):
                yield {
                    **item,
                    "context": "Printed minimum. Verify the layer build-up and any varying thickness.",
                }
        if (match := re.fullmatch(r"([1-9]\d{0,3}(?:\.\d{1,3})?)(MM|M)", fig.text, re.I)) and (
            caption := _parapet(row, rows, words)
        ):
            name = "Typical parapet height" if "TYP." in caption.text.upper() else "Parapet height"
            if item := dim._candidate(
                "height", name, fig, match[1], match[2].lower(), "value", "layout", ref=caption
            ):
                yield {
                    **item,
                    "raw": join([fig, caption]).text,
                    "context": "Height stated in the parapet note. Check the type and containment class.",
                }
        if not metric:
            continue
        if re.fullmatch(
            r"[1-9]\d{3,5} \((?:OVERALL|CLEAR|(?:SKEW|SQUARE)(?: CLEAR)?) SPAN\)", phrase
        ):
            yield from _stated(
                "span", fig, join(row[1:]), note, phrase.split("(", 1)[1][:-1].capitalize()
            )
        if re.fullmatch(r"[1-9]\d{2,4} \(CLEAR (?:WIDTH|BETWEEN RAILS|BETWEEN PARAPETS)\)", phrase):
            yield from _stated(
                "width", fig, join(row[1:]), note, phrase.split("(", 1)[1][:-1].capitalize()
            )
        if re.fullmatch(r"[1-9]\d{1,3} \(?MIN\.?\)? (?:THK )?SURFACING", phrase):
            yield from _stated("thickness", fig, join(row[1:]), note, "Minimum surfacing thickness")
        if re.fullmatch(r"[1-9]\d{2,3} HIGH [NH]\d/W\d(?: METAL)?", phrase) and (
            caption := _parapet(row, rows, words)
        ):
            yield from _stated("height", fig, caption, note, "Parapet height")
        if re.fullmatch(
            r"[1-9]\d{3,4} [AM]\d{1,4} (?:WEST|EAST|NORTH|SOUTH)BOUND CARRIAGEWAY", phrase
        ):
            yield from _stated("width", fig, join(row[1:]), note, join(row[1:]).text + " width")
        if re.fullmatch(r"[1-9]\d{1,3} THK\.?", phrase):
            slab = [v for v in _after(row, rows) if join(v).text.upper() == "DECK SLAB"]
            if len(slab) == 1:
                yield from _stated(
                    "thickness", fig, join(row[1:] + slab[0]), note, "Deck slab thickness"
                )
        if re.fullmatch(r"(?:GANTRY |CLEAR |BRIDGE )?SPAN: [1-9]\d{3,5}", phrase):
            fig = row[-1]
            yield from _stated("span", fig, join(row[:-1]), note)
        elif re.fullmatch(
            r"[1-9]\d{2,3} ID (?:TWIN )?(?:PC |PRECAST |PRECAST CONCRETE |CONCRETE )?PIPES?", phrase
        ):
            yield from _stated("diameter", fig, join(row[1:]), note, "Internal pipe diameter")


def _stated(kind, fig, caption, note, name=None):
    name = name or caption.text.rstrip(":").capitalize()
    if item := dim._candidate(
        kind, name, fig, fig.text, "mm", "sheet_note", "layout", note=note, ref=caption
    ):
        yield {**item, "context": f"{name}. Check the view, measurement limits and drawing issue."}


def _stacked(rows, words, note):
    captions = {
        "CENTRE TO CENTRE ABUTMENT": ("span", "Span between abutment centrelines"),
        "CENTRE TO CENTRE ABUTMENTS": ("span", "Span between abutment centrelines"),
        "OVERALL STRUCTURE WIDTH": ("width", "Overall structure width"),
        "CLEAR BETWEEN RAILS": ("width", "Clear width between rails"),
        "CLEAR BETWEEN PARAPETS": ("width", "Clear width between parapets"),
        "OVERALL LENGTH OF CULVERT": ("length", "Overall culvert length"),
        "EXISTING CULVERT": ("length", "Existing culvert length"),
        "CLEAR SPAN": ("span", "Clear span"),
        "SPAN": ("span", "Span"),
    }
    for row in rows:
        if len(row) > 4 or not _FIGURE.fullmatch(row[0].text):
            continue
        if len(row) >= 2 and all(_FIGURE.fullmatch(w.text) for w in row):
            # An extension dimension can share a baseline with an end detail.
            # Require the caption to centre on just one of the printed figures.
            for value in row:
                titles = [
                    other
                    for other in _after([value], rows)
                    if re.fullmatch(
                        r"CULVERT EXTENSION \((?:WEST|EAST|NORTH|SOUTH) END\)",
                        join(other).text.upper(),
                    )
                    and abs(join(other).cx - value.cx) < 0.5 * value.height
                ]
                if len(titles) == 1 and _clear([value] + titles[0], words):
                    name = join(titles[0])
                    yield from _stated(
                        "length", value, name, note, name.text.capitalize() + " length"
                    )
            continue
        if len(row) > 2:
            continue
        if len(row) == 2 and row[1].text.upper() not in {"(SQ)", "(SQUARE)"}:
            continue
        fig = row[0]
        if not 2.1 < fig.height < 13:
            continue
        choices = []
        for caption in _after(row, rows, limit=18):
            title = join(caption)
            text = title.text.upper()
            if text in captions:
                kind, name = captions[text]
            elif re.fullmatch(r"CULVERT EXTENSION(?: \((?:WEST|EAST|NORTH|SOUTH) END\))?", text):
                kind, name = "length", title.text.capitalize() + " length"
            elif re.fullmatch(
                r"(?:\d+X)?\d+ NOS (?:PRECAST )?BOX UNITS OF \d+(?:\.\d+)?M LENGTH"
                r"(?: AND \d+ NOS \d+(?:\.\d+)?M WIDTH BOX)?",
                text,
            ):
                # The printed overall figure can include joints, collars or
                # gaps. Do not multiply a unit length by the count.
                kind, name = "length", "Dimension over box units"
            else:
                continue
            if _clear(row + caption, words):
                if len(row) == 2:
                    name += " " + row[1].text
                choices.append((kind, title, name))
        if len(choices) == 1:
            kind, title, name = choices[0]
            yield from _stated(kind, fig, title, note, name)


def _supports(rows, words, note):
    """Two merged centreline labels or the centreline caption above them."""
    axes = []
    for row in rows:
        if join(row).text.upper().replace(" ", "") == "CLSUPPORT":
            a = row[0]
            axes.append((a.cx if len(row) == 2 else a.left + 0.25 * a.height, join(row)))
    if len(axes) != 2:
        return
    (x, first), (end, last) = sorted(axes, key=lambda a: a[0])
    h = first.height
    if not (8 < (end - x) / h < 90 and abs(first.cy - last.cy) < h * 0.45):
        return
    mid = (x + end) / 2
    options = [
        w
        for w in words
        if abs(w.cx - mid) < h * 0.49
        and abs(w.cy - first.cy) < 3.2 * h
        and 0.6 < w.height / h < 1.4
        and re.fullmatch(r"[1-9]\d{3,5}", w.text)
    ]
    if len(options) != 1 or not _clear(options, words):
        return
    fig = options[0]
    captions = [
        join(row)
        for row in _after([fig], rows)
        if join(row).text.upper()
        in {"(AT CENTRE LINE OF OVERBRIDGE)", "(AT CENTRE LINE OF BRIDGE)"}
    ]
    if fig.cy < first.cy and len(captions) != 1:
        return
    title = "Span between support axes" + (" at bridge centreline" if captions else "")
    yield from _stated("span", fig, join([first, last, *captions]), note, title)


def _allowances(lines, words, tokens, note):
    """An elevation can show a headroom term plus unresolved allowances.

    Keep the expression and its minimum qualifier visible. Do not evaluate
    the expression, set S to zero, or report a total opening.
    """
    if not (
        {"BRIDGE", "ELEVATION", "ABUTMENTS", "CARRIAGEWAY", "PARAPET"} <= tokens
        and tokens & {"SUPPORT", "CLSUPPORT"}
    ):
        return
    for row in lines:
        if len(row) != 5 or not re.fullmatch(
            r"[1-9]\d{3} \+ ['’]S['’] \+ [1-9]\d{1,2}", join(row).text
        ):
            continue
        label = [
            group for group in _after(row, lines) if len(group) == 1 and group[0].token == "MINIMUM"
        ]
        if len(label) != 1 or not _clear(row + label[0], words):
            continue
        fig = row[0]
        full = join(row + label[0])
        if item := dim._candidate(
            "clearance",
            "Base term only in minimum headroom expression",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
            ref=full,
        ):
            yield {
                **item,
                "raw": full.text,
                "context": "The value in millimetres is the printed first term only. Check all allowances. No total or usable clearance is established.",
            }


def _fresh(candidate, existing):
    x, y, r, b = candidate["bbox"]
    return not any(
        v["kind"] != "unassigned"
        and abs(x + r - sum(v["bbox"][::2])) < 4
        and abs(y + b - sum(v["bbox"][1::2])) < 4
        for v in existing
    )


def _box_units(rows, words, tokens, note):
    if not ({"BOX", "SECTION", "UNITS"} <= tokens and tokens & {"CULVERT", "CULVERTS"}):
        return
    for row in rows:
        # A separately printed outer length below the box count has its
        # own section title. Do not reconstruct it from module or gap sizes.
        if re.fullmatch(
            r"(?:\d+X)?\d+ NOS PRECAST BOX UNITS OF \d+(?:\.\d+)?M LENGTH", join(row).text.upper()
        ):
            caption = join(row)
            below = [
                line[0] for line in _after(row, rows, limit=1) if _FIGURE.fullmatch(line[0].text)
            ]
            above = [
                z
                for z in words
                if abs(z.cx - caption.cx) < caption.height * 0.5
                and 0.88 < (caption.cy - z.cy) / caption.height < 1.82
                and _FIGURE.fullmatch(z.text)
            ]
            if len(above) != 1 or len(below) != 1 or int(below[0].text) <= int(above[0].text):
                continue
            fig = below[0]
            if _clear([fig], words) and any(
                v.token == "SECTION"
                and abs(v.cx - fig.cx) < 6 * fig.height
                and 1.5 < (v.cy - fig.cy) / fig.height < 5
                for v in words
            ):
                yield from _stated("length", fig, caption, note, "Outer length over box units")
        # A symmetric set of three dimensions under a precast box, with
        # its own printed total. Both walls must have the same value.
        if len(row) != 3 or any(not _FIGURE.fullmatch(v.text) for v in row):
            continue
        a, mid, b = row
        if not (
            a.text == b.text
            and int(mid.text) > 3 * int(a.text)
            and abs(a.cx + b.cx - 2 * mid.cx) < 0.55 * mid.height
            and _clear(row, words)
        ):
            continue
        totals = [z[0] for z in _after(row, rows, limit=1) if _FIGURE.fullmatch(z[0].text)]
        if len(totals) != 1 or sum(int(w.text) for w in row) != int(totals[0].text):
            continue
        title = [
            join(z)
            for z in rows
            if len(z) <= 4
            and join(z).token == "PRECASTBOXUNIT"
            and abs(z[0].cy - mid.cy) < 3 * mid.height
            and abs(z[0].cx - mid.cx) < 18 * mid.height
        ]
        if len(title) == 1 and _clear(totals, words):
            yield from _stated("width", mid, title[0], note, "Box opening width")
            yield from _stated("width", totals[0], join(row), note, "Printed overall box width")


def _pile_spacing(rows, words, tokens, note):
    if not {"BORED", "PILE", "CAP", "DIA", "ELEVATION"} <= tokens:
        return
    for row in rows:
        if not (len(row) == 2 and _FIGURE.fullmatch(row[0].text) and row[1].text.upper() == "C/C"):
            continue
        if not _clear(row, words):
            continue
        value = join(row)
        diameters = [
            r
            for r in rows
            if len(r) == 2
            and r[1].token == "DIA"
            and _FIGURE.fullmatch(r[0].text)
            and abs(r[0].cx - value.cx) < 8 * value.height
            and 2 < (r[0].cy - value.cy) / value.height < 8
        ]
        if len(diameters) != 2:
            continue
        a, b = sorted((join(q) for q in diameters), key=lambda z: z.cx)
        if (
            a.text == b.text
            and a.cx < value.cx < b.cx
            and abs(a.cy - b.cy) < value.height * 0.35
            and abs(a.cx + b.cx - 2 * value.cx) < value.height
            and any(
                v.token == "PILE"
                and abs(v.cx - value.cx) < 13 * value.height
                and abs(v.cy - value.cy) < 5 * value.height
                for v in words
            )
        ):
            if item := dim._candidate(
                "width",
                "Centre-to-centre pile spacing",
                row[0],
                row[0].text,
                "mm",
                "sheet_note",
                "layout",
                ref=join([row[1], a, b]),
                note=note,
            ):
                yield {
                    **item,
                    "raw": value.text,
                    "context": "Spacing across two pile centrelines. Check the pile cap detail and the edge dimensions separately.",
                }


def read(words, vertical, note, existing, restore):
    """Do not give a previously read figure a second role."""
    tokens = {v.token for v in words}
    if not (
        tokens & _BRIDGE
        or {"PIER", "SUPERSTRUCTURE", "ELEVATION", "SECTION"} <= tokens
        or {"RETAINING", "WALLS", "CROSS", "SECTIONS", "CENTRAL", "RESERVE", "VERGE"} <= tokens
    ):
        return
    rows = list(dim._segments(words))
    if len(rows) > 950:
        return
    for item in _specified(rows, words, note):
        if _fresh(item, existing):
            yield item
    from . import section_widths

    for item in section_widths.road_labels(rows, words, _clear):
        if _fresh(item, existing):
            yield item
    if note and note["unit"] in ("mm", "m") and note["method"] == "layout":
        for item in section_widths.read(rows, words, note):
            if _fresh(item, existing):
                yield item
    metric = note if note and note["unit"] == "mm" and note["method"] == "layout" else None
    if metric:
        from . import structure_sizes

        for item in structure_sizes.read(rows, words, metric, tokens, _clear):
            if _fresh(item, existing):
                yield item
        if "ELEVATION" in tokens and tokens & {"BRIDGE", "OVERBRIDGE", "UNDERBRIDGE", "VIADUCT"}:
            from . import span_rows

            for item in span_rows.read(rows, words, metric, _clear):
                if _fresh(item, existing):
                    yield item
        for rule in (_box_units, _pile_spacing):
            for item in rule(rows, words, tokens, metric):
                if _fresh(item, existing):
                    yield item
        for item in _stacked(rows, words, metric):
            if _fresh(item, existing):
                yield item
        for item in _supports(rows, words, metric):
            if _fresh(item, existing):
                yield item
    for turn, group in [(0, words), *(vertical or {}).items()]:
        if not any(
            w.token in {"HEADROOM", "HEAD", "CLEAR", "CLEARANCE", "PROW", "MINIMUM", "FREEBOARD"}
            for w in group
        ):
            continue
        lines = rows if not turn else list(dim._segments(group))
        if len(lines) > 950:
            continue
        readings = list(_minimums(group, lines, metric))
        if metric:
            readings.extend(structure_sizes.clearances(lines, group, metric, tokens, _clear))
        if turn and metric:
            readings.extend(_allowances(lines, group, tokens, metric))
        for item in readings:
            if turn:
                for key in ("bbox", "label_bbox"):
                    item[key] = restore(item[key], turn)
                item["rotate_ccw"] = turn
            if _fresh(item, existing):
                yield item
