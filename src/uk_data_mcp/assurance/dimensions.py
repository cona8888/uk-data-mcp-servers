"""Review-only metric annotations. Pixel positions locate ink, never supply a distance."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace

from PIL import Image

from .drawing import measurement, mm
from .title_block import bbox, join, lines, reliable

MAX_PER_PAGE = 28
MAX_SECTION_FIGURES = 56
MAX_PER_DOCUMENT = 64
UNITS = {
    "millimetres": "mm",
    "millimeters": "mm",
    "metres": "m",
    "meters": "m",
    "centimetres": "cm",
    "centimeters": "cm",
    "mm": "mm",
    "cm": "cm",
    "m": "m",
    "km": "km",
}
NAMES = {
    "width": "width",
    "length": "length",
    "height": "height",
    "depth": "depth",
    "thickness": "thickness",
    "diameter": "diameter",
    "dia": "diameter",
    "span": "span",
    "clearance": "clearance",
    "radius": "radius",
    "cover": "cover",
    "bore": "bore",
}
QUALIFIERS = {
    "overall",
    "total",
    "clear",
    "internal",
    "external",
    "deck",
    "carriageway",
    "footway",
    "road",
    "lane",
    "pipe",
    "wall",
    "slab",
    "kerb",
    "post",
    "vehicle",
    "track",
    "ground",
    "body",
    "turning",
    "outside",
    "inside",
}
RESTRICT = re.compile(
    r"(?:min(?:imum)?|max(?:imum)?|nom(?:inal)?|approx(?:imate(?:ly)?)?|typ(?:ical)?|"
    r"var(?:ies|iable)?|not|less|greater|more|over|under|to|tolerance|about|scale|"
    r"up|between|or|if|unless|except|from|at|x|fall|pitch|centres|chainage|aod|level|each|c/c|"
    r"above|below|bgl|invert|ft|feet|foot|inch(?:es)?|in|yds?|yards?|[\x22\x27′″])\.?",
    re.I,
)
VALUE = re.compile(r"((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,8})(?:\.[0-9]{1,6})?)(mm|cm|km|m)?", re.I)
LABEL = re.compile(
    r"(width|length|height|depth|thickness|diameter|dia|span|clearance|radius|cover|bore)\.?(?:\((mm|cm|m|km)\))?[:=]?",
    re.I,
)


def _segments(words):
    """Split columns before seeking a value. Preserve nearby punctuation and qualifiers."""
    # A small 'm' can sit lower than a number. Match against the neighbouring
    # word instead of a baseline determined on the far side of the sheet.
    # Expire and compare only rows in nearby vertical bands. A dense map can
    # have hundreds of unrelated labels sharing an easting.
    bands = defaultdict(list)
    for w in sorted(words, key=lambda a: (a.left, a.top)):
        band = int(w.cy // 10)
        reach = 1 + int(w.height * 0.53 / 10)
        best = None
        dist = float("inf")
        for key in range(band - reach, band + reach + 1):
            live = []
            for seq in bands[key]:
                tail = seq[-1]
                dx = w.left - tail.right
                if dx > max(5, tail.height * 3.25):
                    yield seq
                    continue
                live.append(seq)
                small = min(w.height, tail.height)
                dy = abs(w.cy - tail.cy)
                if (
                    dx >= -0.25 * small
                    and dx <= max(5, small * 3.25)
                    and dy <= max(0.6, small * 0.53)
                    and (
                        max(w.height, tail.height) <= 2.45 * small
                        or (
                            w.text.lower() in {"mm", "cm", "km", "m"}
                            and tail.text[:1].isdigit()
                            and 0 <= dx < small
                            and tail.height < 3.5 * w.height
                        )
                    )
                    and dy < dist
                ):
                    dist = dy
                    best = key, len(live) - 1
            bands[key] = live
        if best is not None:
            seq = bands[best[0]].pop(best[1])
            seq.append(w)
            bands[band].append(seq)
        else:
            bands[band].append([w])
        if len(bands[band]) > 256:
            raise ValueError("Too many overlapping dimension rows")
    for group in bands.values():
        yield from group


def _wrapped_units(row, starts):
    """Join a general unit note across a line break only with an explicit ending."""
    if (
        len(row) < 4
        or row[-1].token != "IN"
        or not re.search(
            r"(?:^|(?:\d+\.|therefore|notes:?) )all dimensions (?:are )?(?:shown |given )?in$",
            " ".join(v.text for v in row),
            re.I,
        )
    ):
        return row
    h = row[0].height
    ends = [
        line
        for line in starts
        if abs(line[0].left - row[0].left) < 2 * h
        and 0.7 * h < line[0].cy - row[0].cy < 1.7 * h
        and 0.75 * h < line[0].height < 1.3 * h
    ]
    return row + ends[0] if len(ends) == 1 else row


def _shared_units(row, rows):
    """A general declaration with chainages or levels in the same clause."""
    if not row or len(row) > 12:
        return
    start = 1 if re.fullmatch(r"\d{1,2}\.", row[0].text) else 0
    group = row[start:]
    text = " ".join(v.text for v in group)
    match = re.fullmatch(
        r"ALL DIMENSIONS (?:&|AND) (?:CHAINAGES|LEVELS) ARE IN (?:METRES|METERS) UNLESS"
        r"( STATED)?( OTHERWISE\.?)?",
        text,
        re.I,
    )
    if not match:
        return
    if match[2] and not match[1]:
        return
    if not match[2]:
        anchor = group[0]
        continuations = [
            other
            for other in rows
            if len(other) <= 2
            and 0.72 < (other[0].cy - anchor.cy) / anchor.height < 1.75
            and abs(other[0].left - anchor.left) < 0.66 * anchor.height
            and re.fullmatch(
                r"OTHERWISE\.?" if match[1] else r"STATED ?OTHERWISE\.?",
                " ".join(v.text for v in other),
                re.I,
            )
        ]
        if len(continuations) != 1:
            return
        group = group + continuations[0]
    return join(group)


def _continued_units(row, rows):
    """A complete three-line unit declaration with the exception on its own line."""
    if not re.fullmatch(
        r"(?:\d{1,2}\. )?ALL DIMENSIONS (?:ARE )?(?:(?:SHOWN|GIVEN) )?IN",
        " ".join(w.text for w in row),
        re.I,
    ):
        return row
    anchor = row[0]
    h = anchor.height
    continued = []
    for line in rows:
        start = line[0]
        if (
            abs(start.left - anchor.left) < 0.9 * h
            and 0.7 < (start.cy - anchor.cy) / h < 3.4
            and 0.8 < start.height / h < 1.25
        ):
            continued.append(line)
    if len(continued) != 2:
        return row
    a, b = sorted(continued, key=lambda z: z[0].cy)
    if (
        len(a) == 3
        and len(b) == 1
        and a[0].text.lower() in UNITS
        and re.fullmatch(r"UNLESS (?:STATED|NOTED|SHOWN) OTHERWISE\.?", join(a[1:] + b).text, re.I)
        and 0.72 < (a[0].cy - anchor.cy) / h < 1.67
        and 0.72 < (b[0].cy - a[0].cy) / h < 1.67
    ):
        return row + a + b
    return row


def check_large_sizes(words, vertical, issues):
    """Flag unscaled bridge details under a combined metres note.

    Dimensions printed without units in a drawing that also labels levels
    and chainages in metres cannot safely be interpreted as millimetres.
    Do not convert these figures or suppress explicit units elsewhere.
    """
    tokens = {v.token for v in words}
    if {"DIMENSIONS", "CHAINAGES", "LEVELS", "METRES"} <= tokens and any(
        re.fullmatch(r"[1-9]\d{4,5}", w.text) for w in words
    ):
        for group in (vertical or {}).values():
            if any(w.token == "CLEARANCE" for w in group) and any(
                re.fullmatch(r"[1-9]\d{3,4}", w.text) for w in group
            ):
                issues.append("check_dimension_scale")
                return


def unit_notes(words, method):
    """Only a general dimensions note can supply the unit on a separate figure."""
    notes = []
    rows = list(_segments(words))
    starts = [
        row
        for row in rows
        if method == "layout"
        and len(row) == 4
        and row[0].text.lower() in UNITS
        and re.fullmatch(
            r"unless (?:shown|stated|noted) otherwise[.]?", " ".join(v.text for v in row[1:]), re.I
        )
    ]
    for row in rows:
        if 0 < len(starts) < 20:
            row = _wrapped_units(row, starts)
        if method == "layout" and len(rows) <= 950 and 3 <= len(row) <= 6 and row[-1].token == "IN":
            row = _continued_units(row, rows)
        # Some title strips specify the dimensions unit beside the paper
        # size. Require the entire printed label and keep any conflicting
        # general note so the caller can decline to infer a unit.
        if (
            method == "layout"
            and 7 <= len(row) <= 10
            and re.fullmatch(
                r"ORIGINAL DRAWING SIZE ?: ?A[0-4] DIMENSIONS ?: ?MILLIMET(?:RE|ER)S\.?",
                join(row).text,
                re.I,
            )
        ):
            title = join(row)
            if title.top > 700 and title.left > 530:
                notes.append(
                    {
                        "unit": "mm",
                        "raw": title.text,
                        "bbox": bbox(title),
                        "method": method,
                        "confidence": title.confidence,
                    }
                )
        if method == "layout" and len(row) > 1 and row[0].text == "•" and row[1].token == "ALL":
            row = row[1:]
        if method == "layout" and len(rows) <= 950 and len(row) >= 7:
            shared = _shared_units(row, rows)
            if shared and reliable(shared, 86):
                notes.append(
                    {
                        "unit": "m",
                        "raw": shared.text,
                        "bbox": bbox(shared),
                        "method": method,
                        "confidence": shared.confidence,
                    }
                )
        # Some CAD exports merge an entire note into one text object.
        # Keep the original ink box and the actual raw note. Never use
        # the unit of the subsequent chainage/level clause for a size.
        if (
            method == "layout"
            and len(row) in (1, 2)
            and (len(row) == 1 or re.fullmatch(r"\d{1,2}[.]", row[0].text))
            and re.fullmatch(
                r"ALLDIMENSIONS(?:ARE)?INMILLIMETRES,ALLCHAINAGES,LEVELS", row[-1].text, re.I
            )
        ):
            notes.append(
                {
                    "unit": "mm",
                    "raw": row[-1].text,
                    "bbox": bbox(row[-1]),
                    "method": method,
                    "confidence": row[-1].confidence,
                }
            )
        for i, word in enumerate(row):
            if word.token not in {"DIMENSIONS", "DIMS"} and not (
                method == "layout"
                and word.token == "DIMENSION"
                and i in (1, 2)
                and re.fullmatch(
                    r"ALL DIMENSION ARE IN MILLIMET(?:ER|RE)S UNLESS (?:NOTED|STATED) OTHERWISE\.?",
                    " ".join(w.text for w in row[i - 1 :]),
                    re.I,
                )
            ):
                continue
            start = i - 1 if i and row[i - 1].token == "ALL" else i
            j = i + 1
            if j < len(row) and row[j].token in {"ARE", "GIVEN", "SHOWN"}:
                first = row[j].token
                j += 1
                # Both "are shown in" and "shown are in" occur in general notes.
                if j < len(row) and (
                    (first == "ARE" and row[j].token in {"GIVEN", "SHOWN"})
                    or (first in {"GIVEN", "SHOWN"} and row[j].token == "ARE")
                ):
                    j += 1
            if j + 1 >= len(row) or row[j].token != "IN":
                continue
            unit = UNITS.get(row[j + 1].token.lower())
            if (
                not unit
                or not re.fullmatch(r"[A-Za-z]+[.,:;]?", row[j + 1].text)
                or (
                    start
                    and row[start - 1].token
                    not in {"NOTES", "GENERAL", "OTHERWISE", "STATED", "NOTED", "THEREFORE"}
                    and not re.fullmatch(r"0?[1-9]", row[start - 1].token)
                )
            ):
                continue
            tail = row[j + 2 : j + 5]
            if any(w.token in {"SCALED", "EXCEPT", "OR", "TO", "NOT", "ONLY"} for w in tail):
                continue
            if any(w.token.lower() in UNITS and UNITS[w.token.lower()] != unit for w in tail):
                continue
            evidence = join(row[start : j + 2])
            if reliable(evidence, 86) and len(evidence.text) <= 100:
                notes.append(
                    {
                        "unit": unit,
                        "raw": evidence.text,
                        "bbox": bbox(evidence),
                        "method": method,
                        "confidence": evidence.confidence,
                    }
                )
    return notes


def _candidate(kind, label, fig, number, unit, basis, method, *, note=None, ref=None):
    # A speck can turn a metric decimal into a thousands separator.
    # OCR cannot distinguish e.g. 11.600m from 11,600m reliably.
    if method == "ocr" and unit in {"m", "km"} and "," in number:
        return
    try:
        converted = mm(measurement(number + unit, kind))
    except ValueError:
        return
    out = {
        "kind": kind,
        "label": label,
        "raw": fig.text,
        "value_mm": converted,
        "unit": "mm",
        "printed_unit": unit,
        "unit_basis": basis,
        "method": method,
        "bbox": bbox(fig),
        "confidence": fig.confidence,
        "review_required": True,
    }
    x, y, r, b = out["bbox"]
    if x >= r or y >= b:
        return
    if ref:
        out["label_bbox"] = bbox(ref)
        if ref.confidence is not None:
            out["confidence"] = min(ref.confidence, fig.confidence)
    if note:
        out["unit_note"] = note
        if note["confidence"] is not None:
            out["confidence"] = min(out["confidence"] or 100, note["confidence"])
    return out


def _unsafe(w):
    t = w.text.strip("()[]: ")
    return bool(RESTRICT.fullmatch(t) or re.search(r"[<>~≈±×%°=÷≤≥]|^[-–—+*/]|^[0-9]", t))


def _label_readings(row, method, note, threshold):
    for i, w in enumerate(row):
        match = LABEL.fullmatch(w.text)
        if not match:
            continue
        short_dia = match[1].lower() == "dia"
        key = NAMES[match[1].lower()]
        if (
            key == "height"
            and i
            and row[i - 1].token in {"TREE", "CANOPY", "TOP", "LETTER", "LETTERING", "FONT", "TEXT"}
        ):
            # A level or lettering size is not a feature height.
            continue
        if short_dia and any(
            v.token in {"TSRGD", "TSM", "SIGN", "SIGNS", "DIAGRAM", "DWG", "DRG"}
            for v in row[max(0, i - 4) : i]
        ):
            # "Dia" also introduces traffic sign and road marking references.
            continue
        start = i
        while start > 0 and i - start < 3 and row[start - 1].text.lower() in QUALIFIERS:
            start -= 1
        if start and (
            _unsafe(row[start - 1])
            or any(
                RESTRICT.fullmatch(v.text.strip("()[]: ")) for v in row[max(0, start - 3) : start]
            )
        ):
            continue
        j = i + 1
        unit = match[2].lower() if match[2] else None
        if j < len(row) and (m := re.fullmatch(r"\((mm|cm|m|km)\)[:=]?", row[j].text, re.I)):
            if unit:
                continue
            unit = m[1].lower()
            j += 1
        if j < len(row) and row[j].text in {":", "="}:
            j += 1
        if j >= len(row):
            continue
        number = VALUE.fullmatch(row[j].text)
        if not number:
            continue
        end = j + 1
        suffix = number[2].lower() if number[2] else None
        if not suffix and end < len(row) and row[end].text.lower() in {"mm", "m", "cm", "km"}:
            suffix = row[end].text.lower()
            end += 1
        if suffix and unit and unit != suffix:
            continue
        if end < len(row) and (
            _unsafe(row[end])
            or row[end].token in {"MAX", "MIN", "TYP", "BY", "MM", "M", "CM", "KM"}
            or re.match(r"^(?:DEG(?:REE)?S?|RAD(?:IANS?)?)\b", row[end].text, re.I)
            or (not suffix and re.match(r"^(mm|cm|km|m)[^a-z]", row[end].text, re.I))
        ):
            continue
        units = suffix or unit or (note and note["unit"])
        if not units:
            continue
        label = join(row[start:j])
        fig = join(row[j:end])
        if (
            not reliable(label, 78)
            or not reliable(fig, threshold)
            or not 0.35 < fig.height / w.height < 2.8
        ):
            continue
        if abs(fig.cy - w.cy) > 0.51 * max(fig.height, w.height):
            continue
        desc = " ".join(x.text for x in row[start:i] + [replace(w, text=match[1])]).strip()
        basis = "value" if suffix else "label" if unit else "sheet_note"
        if basis == "sheet_note" and (
            short_dia or key in {"span", "bore", "cover"} or len(number[1]) < 2
        ):
            # A label such as "Span 3" is often an identifier.
            continue
        record = _candidate(
            key,
            desc,
            fig,
            number[1],
            units,
            basis,
            method,
            ref=label,
            note=note if basis == "sheet_note" else None,
        )
        if record:
            yield record


def _header_pairs(rows, method, threshold):
    """A Dimensions (mm) heading belongs only to the adjacent Width / Height line."""
    headers = [
        (join(row), m[1].lower())
        for row in rows
        if len(row) in {2, 3}
        and row[0].token == "DIMENSIONS"
        and (
            m := re.fullmatch(
                r"\((?:in )?(mm|cm|m|km)\):?", " ".join(v.text for v in row[1:]), re.I
            )
        )
        and reliable(join(row), 86)
    ][:24]
    if not headers:
        return
    for row in rows:
        if len(row) != 4 or row[0].token != "WIDTH" or row[2].token != "HEIGHT":
            continue
        left, first, right, second = row
        if not (left.text.endswith(":") and right.text.endswith(":") and first.text.endswith(",")):
            continue
        candidates = [
            (head, unit)
            for head, unit in headers
            if abs(left.left - head.left) <= head.height
            and 0.7 * head.height <= left.cy - head.cy <= 2.1 * head.height
            and 0.6 < left.height / head.height < 1.8
        ]
        if len(candidates) != 1 or not reliable(join(row), min(threshold, 78)):
            continue
        head, unit = candidates[0]
        figures = (replace(first, text=first.text[:-1]), second)
        if any(
            not (m := VALUE.fullmatch(w.text)) or m[2] or not reliable(w, threshold)
            for w in figures
        ):
            continue
        note = {
            "unit": unit,
            "raw": head.text,
            "bbox": bbox(head),
            "method": method,
            "confidence": head.confidence,
        }
        for label, figure in zip((left, right), figures):
            item = _candidate(
                label.token.lower(),
                label.text[:-1],
                figure,
                figure.text,
                unit,
                "table_heading",
                method,
                ref=label,
                note=note,
            )
            if item:
                yield item


def _stacked_pairs(rows, method, threshold):
    """Read a two-line Width / Height list under its own Dimensions (mm) heading."""
    headings = [
        join(row[-2:])
        for row in rows
        if len(row) in {2, 3, 4}
        and row[-2].token == "DIMENSIONS"
        and row[-1].text.rstrip(":").lower() == "(mm)"
        and (len(row) == 2 or re.fullmatch(r"[A-Z$0-9]{1,3}", row[0].text))
        and (len(row) < 4 or row[1].text in {"-", "–", ":"})
        and reliable(join(row[-2:]), 85)
    ][:16]
    for head in headings:
        pair = sorted(
            [
                row
                for row in rows
                if len(row) == 2
                and row[0].text.lower() in {"width:", "height:"}
                and abs(row[0].left - head.left) < 2.8 * head.height
                and 0.5 * head.height < row[0].cy - head.cy < 5.4 * head.height
                and re.fullmatch(r"[1-9]\d{1,5}", row[1].text)
                and reliable(join(row), max(threshold, 85))
            ],
            key=lambda row: row[0].cy,
        )
        if len(pair) != 2:
            continue
        (a, u), (b, v) = pair
        if not (
            a.token == "WIDTH"
            and b.token == "HEIGHT"
            and abs(a.left - b.left) < a.height * 0.6
            and 0.65 * a.height < b.cy - a.cy < 2.2 * a.height
            and abs(u.left - v.left) < a.height
        ):
            continue
        # Avoid using a heading from the preceding or adjacent sign.
        if any(
            head.bottom < w.cy < a.top and a.left - 5 <= w.cx <= head.right and w.token
            for row in rows
            for w in row
        ):
            continue
        note = {
            "raw": head.text,
            "unit": "mm",
            "method": method,
            "bbox": bbox(head),
            "confidence": head.confidence,
        }
        for name, fig in pair:
            item = _candidate(
                name.text[:-1].lower(),
                name.text[:-1],
                fig,
                fig.text,
                "mm",
                "table_heading",
                method,
                ref=name,
                note=note,
            )
            if item:
                yield item


def _pipe_detail(row, method):
    """A complete parenthesised pipe annotation carries its own unit."""
    if len(row) not in (4, 5) or [w.token for w in row[:2]] != ["ROCKER", "PIPE"]:
        return
    if not reliable(join(row), 85) or not re.fullmatch(r"length\)", row[-1].text, re.I):
        return
    fig = join(row[2:-1])
    number = re.fullmatch(r"\((\d{1,5}(?:\.\d{1,3})?) ?(mm|m|cm)", fig.text, re.I)
    if not number:
        return
    item = _candidate(
        "length",
        "Rocker pipe length",
        fig,
        number[1],
        number[2].lower(),
        "value",
        method,
        ref=join(row),
    )
    if item:
        yield {**item, "context": "Pipe detail"}


def pipe_details(words, method):
    if any(w.token == "ROCKER" for w in words):
        for row in _segments(words):
            yield from _pipe_detail(row, method)


def course_stack(words):
    """Thickness with an aligned pavement layer heading and a material description.

    Use within a paired OCR read. Avoid inferring thickness from aggregate
    sizes, pen grades, a conditional CBR schedule or a stated minimum.
    """
    names = {
        "SURFACE": ("Surface course", r"(?:of )?(?:ac\d+ dense surf|hra (?:\(black\) )?\d+/\d+)"),
        "BINDER": ("Binder course", r"ac\d+ dense bin"),
        "BASE": ("Base", r"(?:ac\d+ dense base|lean mix concrete)"),
        "SUBBASE": ("Sub-base", r"type 1 granular material"),
        "CAPPING": ("Capping", r"(?:site sourced )?[1-9]f[1-9] category material"),
    }
    reject = r"\b(?:min(?:imum)?|max(?:imum)?|approx|typical|or|less|more|variable|nominal|if|unless|not)\b|[~<>≤≥±%]"
    for heading in [v for v in words if v.token in names and reliable(v, 85)][:32]:
        label, description = names[heading.token]
        heads = [heading]
        if heading.token in {"BINDER", "SURFACE"}:
            course = [
                w
                for w in words
                if w.token == "COURSE"
                and reliable(w, 85)
                and abs(w.cy - heading.cy) < heading.height * 0.45
                and -1 < w.left - heading.right < heading.height
            ]
            if len(course) != 1:
                continue
            heads.extend(course)
        values = [
            w
            for w in words
            if abs(w.left - heading.left) < 4
            and 0.8 * heading.height < w.cy - heading.cy < 2.3 * heading.height
            and re.fullmatch(r"[1-9]\d{0,2}mm", w.text, re.I)
            and reliable(w, 88)
        ]
        if len(values) != 1:
            continue
        fig = values[0]
        row = sorted(
            (
                w
                for w in words
                if abs(w.cy - fig.cy) < 0.48 * fig.height and -12 < w.left - fig.left < 95
            ),
            key=lambda v: v.left,
        )
        if row[0] != fig:
            continue
        phrase = []
        for w in row[1:]:
            prev = phrase[-1] if phrase else fig
            if not -1 < w.left - prev.right < 1.1 * fig.height:
                break
            phrase.append(w)
        if not phrase or any(not reliable(w, 82) for w in phrase[:3]):
            continue
        text = join(phrase).text.lower()
        if not re.match(description + r"\b", text) or re.search(reject, text):
            continue
        if any(
            heading.left - 18 < w.left < heading.left + 52
            and abs(w.cy - heading.cy) < heading.height * 0.5
            and re.search(reject, w.text, re.I)
            for w in words
        ):
            continue
        item = _candidate(
            "thickness",
            label + " thickness",
            fig,
            fig.text[:-2],
            "mm",
            "value",
            "ocr",
            ref=join(heads),
        )
        if item:
            yield {
                **item,
                "context": "Layer specification, confirm the installed thickness",
                "pass": "detail",
            }


def _course(row, method, *, paired=False):
    """A material designation is not a second size. Keep all layers as specifications."""
    if (method != "layout" and not paired) or len(row) < 3:
        return
    text = [v.text.lower().rstrip(":") for v in row]
    # A list bullet is accepted only for a complete specification with
    # both a course name and material, never a signed measurement alone.
    bullet = text[0] in {"-", "•", "–"}
    start = int(bullet)
    if text[:2] in (["surface", "course"], ["binder", "course"], ["surfacing", "course"]):
        start = 2
    elif text[0] in {"base", "sub-base", "capping"}:
        start = 1
    if start and start < len(row) and text[start] == "-":
        start += 1
    if start >= len(row):
        return
    fig = row[start]
    size = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)mm", fig.text, re.I)
    if not size:
        return
    description = " ".join(text[start + 1 :])
    layers = (
        (r"(?:of )?(?:surface|binder|base|surfacing|wearing) course", "Pavement course"),
        (r"(?:of )?hot rolled asphalt", "Hot rolled asphalt"),
        (r"imported type 1", "Imported Type 1"),
        (r"c\d{2}/\d{2} concrete(?: slab)?", "Concrete layer"),
        (
            r"(?:thick )?ac ?\d{1,2} (?:(?:hdm|dense) )?(?:surf(?:ace)?|bin(?:der)?|base)"
            r"(?: course)?(?: \d{1,3}/\d{1,3})?",
            "Asphalt course",
        ),
        (
            r"hra \d{1,2}/\d{1,2}c? (?:c )?surf(?: pmb)? \d{1,3}/\d{1,3}(?: des \d+\+ psv)?",
            "Hot rolled asphalt",
        ),
        (r"type 1 sub[- ]?base", "Sub-base"),
        (r"sub[- ]?base type 1 material as per clause \d{2,4}", "Sub-base"),
        (r"\df\d capping", "Capping"),
        (r"capping class ['’]?[0-9][a-z][0-9]['’]?", "Capping"),
    )
    name = next(
        (
            label
            for pattern, label in layers
            if re.fullmatch(
                pattern
                + r"(?: to bs en ?\d{4,5}-\d| clause \d{2,4}(?: \(laid in two layers?\)?| \(laid in two)?"
                r"| to (?:clause \d{2,4}(?: of)? )?shw(?: and bs en \d{4,5}(?:-\d)?)?"
                r"| to clause \d{2,4})?",
                description,
            )
        ),
        None,
    )
    if not name and text[0] == "sub-base" and description == "type 1":
        name = "Sub-base"
    if not name and start == 2 and not description and row[1].text.endswith(":"):
        name = row[0].text.capitalize() + " course"
    if not name:
        return
    if any(b.left - a.right > 1.5 * fig.height for a, b in zip(row, row[1:])):
        return
    item = _candidate(
        "thickness",
        name + " thickness",
        fig,
        size[1],
        "mm",
        "value",
        method,
        ref=join(row[:start] + row[start + 1 :]),
    )
    if item:
        item["context"] = "Layer specification, confirm the installed thickness"
        yield item


def _plates(rows, method, threshold):
    """Recognise '12 mm thick' linked to the named plate on the same or next line."""
    pairs = []
    for row in rows:
        for i, w in enumerate(row[:-1]):
            if (
                w.token in {"BUCKLE", "BEARING", "REPAIR", "COVER", "BASE", "STEEL", "END"}
                and row[i + 1].token == "PLATE"
            ):
                if 0 <= row[i + 1].left - w.right < w.height:
                    pairs.append(join(row[i : i + 2]))
    if not pairs or len(pairs) > 100:
        return
    for row in rows:
        for i, fig in enumerate(row[:-1]):
            value = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)mm", fig.text, re.I)
            thick = row[i + 1]
            if (
                not value
                or thick.token != "THICK"
                or not reliable(fig, threshold)
                or not reliable(thick, 82)
            ):
                continue
            if not -1 <= thick.left - fig.right < fig.height:
                continue
            if (
                i
                and fig.left - row[i - 1].right < 2.4 * fig.height
                and [v.token for v in row[max(0, i - 2) : i]] != ["OFFER", "UP"]
                and any(
                    _unsafe(v) or v.token in {"EXISTING", "MIN", "REMOVE"}
                    for v in row[max(0, i - 3) : i]
                )
            ):
                continue
            names = [
                p
                for p in pairs
                if reliable(p, 82)
                and 0.65 < p.height / fig.height < 1.65
                and (
                    (
                        0 <= p.left - thick.right < fig.height
                        and abs(p.cy - fig.cy) < 0.4 * fig.height
                    )
                    or (
                        abs(p.left - fig.left) < fig.height * 0.65
                        and 0.8 * fig.height < p.cy - fig.cy < 1.8 * fig.height
                        and (i + 2 == len(row) or row[i + 2].left - thick.right > 1.7 * fig.height)
                    )
                )
            ]
            if len(names) != 1:
                continue
            item = _candidate(
                "thickness",
                names[0].text.capitalize() + " thickness",
                fig,
                value[1],
                "mm",
                "value",
                method,
                ref=join([thick, names[0]]),
            )
            if item:
                item["context"] = "Plate detail or repair instruction, verify in context"
                yield item


def _postfix(row, method, threshold):
    """Keep units and the named object in callouts such as '130mm diameter bit'."""
    for i, fig in enumerate(row[:-1]):
        number = VALUE.fullmatch(fig.text)
        if not number or not number[2] or not reliable(fig, threshold):
            continue
        word = row[i + 1]
        # A diameter can be a specification in a construction note. Keep
        # that wording visible. Do not borrow the gradient or the level.
        if (
            word.text.casefold() in {"dia.", "dia", "diameter"}
            and i >= 3
            and [w.token for w in row[i - 3 : i]] == ["DRAINAGE", "TO", "BE"]
            and i + 2 < len(row)
            and row[i + 2].token in {"LAID", "PIPE", "DRAIN"}
            and reliable(join(row[i - 3 : i + 3]), 86)
            and not any(_unsafe(v) for v in row[max(0, i - 5) : i - 3])
        ):
            item = _candidate(
                "diameter",
                "Drainage diameter",
                fig,
                number[1],
                number[2].lower(),
                "value",
                method,
                ref=join(row[i - 3 : i + 2]),
            )
            if item:
                item["context"] = "Specified in a drainage note"
                yield item
            continue
        if (
            i
            and row[i - 1].token == "PROPOSED"
            and [w.token for w in row[i + 1 : i + 5]] == ["HIGH", "STREET", "LIGHTING", "COLUMN"]
            and (i == 1 or not _unsafe(row[i - 2]))
            and (i + 5 == len(row) or not _unsafe(row[i + 5]))
            and reliable(join(row[i - 1 : i + 5]), 86)
        ):
            item = _candidate(
                "height",
                "Street lighting column height",
                fig,
                number[1],
                number[2].lower(),
                "value",
                method,
                ref=join(row[i - 1 : i + 5]),
            )
            if item:
                item["context"] = "Proposed, confirm the installed height"
                yield item
            continue
        if word.text.lower() not in {"deep", "diameter", "thick", "wide", "long", "high"}:
            continue
        key = {
            "deep": "depth",
            "thick": "thickness",
            "wide": "width",
            "long": "length",
            "high": "height",
            "diameter": "diameter",
        }[word.text.lower()]
        before = row[i - 1] if i else None
        after = row[i + 2] if i + 2 < len(row) else None
        if (before and (_unsafe(before) or LABEL.fullmatch(before.text))) or (
            after and (_unsafe(after) or after.token in {"BY", "TYP"})
        ):
            continue
        if before and before.token in {"HOLE", "BORE", "TRENCH", "SLOT", "RECESS"}:
            label, first, last = before.token.title() + " " + key, i - 1, i + 1
        elif after and after.token in {
            "BIT",
            "TUBE",
            "PIPE",
            "DUCT",
            "HOLE",
            "SLAB",
            "PLATE",
            "STRIP",
            "WALL",
            "BEAM",
            "PILE",
            "LANE",
        }:
            label, first, last = after.token.title() + " " + key, i + 1, i + 2
        else:
            continue
        if first and first < i and _unsafe(row[first - 1]):
            continue
        if last + 1 < len(row) and _unsafe(row[last + 1]):
            # Two neighbouring pipe callouts at the same level can share
            # a text baseline. Only separate two complete, spaced captions.
            if not (
                method == "layout"
                and label == "Pipe diameter"
                and i == 0
                and len(row) == 6
                and re.fullmatch(
                    r"[1-9]\d{1,3}mm DIAMETER PIPE [1-9]\d{1,3}mm DIAMETER PIPE",
                    join(row).text,
                    re.I,
                )
                and row[3].left - row[2].right > 1.8 * fig.height
            ):
                continue
        ref = join(row[first : last + 1])
        if not reliable(ref, 82):
            continue
        item = _candidate(key, label, fig, number[1], number[2].lower(), "value", method, ref=ref)
        if item:
            item["context"] = "Printed description or instruction"
            yield item


def _table_pairs(rows, method, threshold):
    """Bridge a column gap only with two aligned, named and unit-bearing rows."""
    headers = {
        "overalllength": "length",
        "overallwidth": "width",
        "overallbodyheight": "height",
        "trackwidth": "width",
        "walltowallturningradius": "radius",
        "width": "width",
        "height": "height",
        "mountheight": "height",
        "mountingheight": "height",
    }
    names = []
    values = []
    cells = []
    for row in rows:
        # Adjacent schedules often place the next label immediately after
        # the preceding table's numeric column.
        if (
            len(row) == 7
            and [w.token for w in row[:3]] == ["OVERALL", "BODY", "HEIGHT"]
            and [w.token for w in row[4:]] == ["OVERALL", "BODY", "HEIGHT"]
            and (m := VALUE.fullmatch(row[3].text))
            and m[2]
            and min(row[3].left - row[2].right, row[4].left - row[3].right) >= row[3].height
        ):
            cells.extend((row[:3], row[3:4], row[4:]))
        elif (
            len(row) == 3
            and row[0].token in {"MOUNT", "MOUNTING"}
            and row[1].token == "HEIGHT"
            and (m := VALUE.fullmatch(row[2].text))
            and m[2]
        ):
            cells.extend((row[:2], row[2:]))
        elif (
            len(row) == 2
            and row[0].token in {"WIDTH", "HEIGHT"}
            and (m := VALUE.fullmatch(row[1].text))
            and m[2]
        ):
            # A ruled schedule can have one compact row and a wider
            # neighbour. Use both to check alignment and unit consistency.
            cells.extend(([row[0]], [row[1]]))
        elif (
            len(row) in {3, 4}
            and (m := VALUE.fullmatch(row[0].text))
            and m[2]
            and row[1].token == "OVERALL"
            and row[1].left - row[0].right >= row[0].height
        ):
            cells.extend(([row[0]], row[1:]))
        else:
            cells.append(row)
    for row in cells:
        name = "".join(w.text for w in row).lower()
        if not name[:1].isdigit():
            name = name.rstrip(":")
        if name in headers and reliable(join(row), 78):
            names.append((name, join(row)))
        elif (
            len(row) <= 2
            and (m := VALUE.fullmatch(name))
            and m[2]
            and reliable(join(row), threshold)
        ):
            # Do not join two distinct numbers split across neighbouring cells.
            if len(row) == 1 or row[1].text.lower() == m[2]:
                values.append((join(row), m[1], m[2]))
    if not names or len(names) > 60 or len(values) > 500:
        return
    matches = []
    for name, label in names:
        h = label.height
        vehicle = name.startswith("overall") or name in {"trackwidth", "walltowallturningradius"}
        reach = min(180, (29 if method == "layout" and vehicle else 18) * h)
        aligned = [
            (fig, value, unit)
            for fig, value, unit in values
            if 0 < fig.left - label.right < reach
            and abs(fig.cy - label.cy) <= 0.43 * h
            and 0.5 < fig.height / h < 1.75
        ]
        if len(aligned) > 1 and name.startswith("overall"):
            # A second aligned vehicle schedule is not an alternative
            # value for this vehicle. Never bridge its repeated heading.
            aligned = [
                item
                for item in aligned
                if not any(
                    k == name
                    and label.right < other.left < item[0].left
                    and abs(other.cy - label.cy) < 0.45 * h
                    for k, other in names
                )
            ]
        if len(aligned) != 1:
            continue
        fig, value, unit = aligned[0]
        if any(
            w.text.strip("|")
            and abs(w.cy - label.cy) <= 0.45 * h
            and (
                label.right < w.cx < fig.left
                or (
                    0 <= label.left - w.right < 3 * h
                    and _unsafe(w)
                    and not (
                        name.startswith("overall")
                        and VALUE.fullmatch(w.text)
                        and label.left - w.right >= h
                        and w.text.lower().endswith("m")
                    )
                )
                or (0 <= w.left - fig.right < 3 * h and _unsafe(w))
            )
            for row in rows
            for w in row
        ):
            continue
        matches.append((name, label, fig, value, unit))
    neighbours = {
        "overalllength": "overallwidth",
        "overallwidth": "overalllength",
        "overallbodyheight": "overallwidth",
        "width": "height",
        "height": "width",
    }
    for name, label, fig, value, unit in matches:
        h = label.height
        if name in {"trackwidth", "walltowallturningradius"}:
            # Vehicle envelopes contain several widths and sometimes a minimum
            # ground clearance. Keep the distinct labels, omit qualified values.
            aligned = {
                k
                for k, w, q, _, u in matches
                if k in {"overalllength", "overallwidth", "overallbodyheight"}
                and u == unit
                and abs(w.left - label.left) < label.height
                and abs(q.left - fig.left) < label.height
                and 0.5 * label.height < label.cy - w.cy < 11 * label.height
            }
            if len(aligned) == 3:
                item = _candidate(
                    headers[name], label.text, fig, value, unit, "value", method, ref=label
                )
                if item:
                    yield {**item, "context": "Vehicle schedule, verify the vehicle and swept path"}
            continue
        if name in {"mountheight", "mountingheight"}:
            aligned = {
                k
                for k, w, q, _, u in matches
                if k in {"height", "width"}
                and u == unit
                and abs(w.left - label.left) < label.height
                and abs(q.left - fig.left) < label.height
                and 1.5 * label.height < label.cy - w.cy < 8 * label.height
            }
            if aligned == {"height", "width"}:
                item = _candidate(
                    "height", "Mounting height", fig, value, unit, "value", method, ref=label
                )
                if item:
                    item["context"] = "Mounting height in schedule"
                    yield item
            continue
        if (
            sum(
                key == neighbours[name]
                and unit == u
                and 0.48 * label.height < abs(word.cy - label.cy) < 2.7 * label.height
                and abs(word.left - label.left) < label.height * 0.65
                and min(abs(fig.left - other.left), abs(fig.right - other.right))
                < label.height * 0.8
                for key, word, other, _, u in matches
            )
            != 1
        ):
            continue
        candidate = _candidate(
            headers[name], label.text, fig, value, unit, "value", method, ref=label
        )
        if candidate:
            if name.startswith("overall") and any(
                k == "overallbodyheight"
                and abs(w.left - label.left) < h
                and abs(w.cy - label.cy) < 5 * h
                and abs(q.left - fig.left) < h
                for k, w, q, _, _ in matches
            ):
                candidate["context"] = "Vehicle schedule, verify the vehicle and swept path"
            yield candidate


def sign_grid(words):
    """Read a post and foundation schedule with a separate units column.

    A repeated label such as Length has different meanings in the two
    sections. Require both sections and a common numeric and units column.
    The caller must confirm each result on a separate rendering.
    """

    def heading(token):
        found = [w for w in words if w.token == token and reliable(w, 85)]
        return found[0] if len(found) == 1 else None

    post = heading("POSTS")
    base = heading("FOUNDATIONS")
    if not (post and base and 4 < post.height < 20):
        return
    h = post.height
    if not (abs(post.left - base.left) < h and 4 * h < base.cy - post.cy < 16 * h):
        return

    # Only complete label, value and unit cells on a single baseline.
    def row(word, end=None):
        right = end or word.left + min(350, 48 * h)
        if any(
            v.token in {"MIN", "MAX", "MINIMUM", "MAXIMUM", "APPROX", "NOMINAL", "NOT"}
            and abs(v.cy - word.cy) < 0.5 * h
            and 0 <= word.left - v.right < 3 * h
            for v in words
        ):
            return []
        return sorted(
            [
                v
                for v in words
                if v.text.strip("|")
                and abs(v.cy - word.cy) < 0.49 * word.height
                and word.left - 2 < v.cx < right
            ],
            key=lambda v: v.left,
        )

    def read(label, cells, kind, name):
        if len(cells) != 2:
            return
        fig, unit = cells
        if not (
            unit.text.lower() == "mm"
            and re.fullmatch(r"[1-9]\d{0,5}(?:\.\d{1,2})?", fig.text)
            and min(fig.left - label.right, unit.left - fig.right) > h
            and all(reliable(w, 82) and 0.5 < w.height / h < 1.7 for w in (label, fig, unit))
        ):
            return
        note = {
            "unit": "mm",
            "raw": unit.text,
            "method": "ocr",
            "bbox": bbox(unit),
            "confidence": unit.confidence,
        }
        return _candidate(kind, name, fig, fig.text, "mm", "row_unit", "ocr", note=note, ref=label)

    sections = {"Post": {}, "Foundation": {}}
    for word in words:
        key = word.text.lower().rstrip(":")
        if key not in {"diameter", "length", "width", "depth"} or not (
            post.cy + h < word.cy < base.cy + 7 * h
            and base.right + h < word.left < base.right + 24 * h
        ):
            continue
        section = "Post" if word.cy < base.cy - h else "Foundation"
        if key in sections[section]:
            return
        parts = row(word)
        if not parts or parts[0] != word:
            continue
        result = read(word, parts[1:], key, f"{section} {key}")
        if result:
            sections[section][key] = result
    posts, bases = sections.values()
    if not (
        {"diameter", "length"} <= posts.keys() and {"length", "width", "depth"} <= bases.keys()
    ):
        return
    matched = [posts["diameter"], posts["length"], bases["length"], bases["width"], bases["depth"]]
    if any(
        max(col) - min(col) >= h * 0.8
        for col in (
            [item["bbox"][0] for item in matched],
            [item["label_bbox"][0] for item in matched],
            [item["unit_note"]["bbox"][0] for item in matched],
        )
    ) or any(
        not 0.8 * h < b["bbox"][1] - a["bbox"][1] < 5 * h for a, b in zip(matched, matched[1:])
    ):
        return
    for item in matched:
        yield {**item, "context": "Sign support schedule, check the post and foundation detail"}
    height = [
        a
        for a in words
        if a.token == "MOUNTING" and abs(a.left - post.left) < h and 2 * h < post.cy - a.cy < 15 * h
    ]
    if len(height) != 1:
        return
    cells = row(height[0], matched[0]["unit_note"]["bbox"][2] + h)
    if (
        len(cells) == 4
        and cells[0] == height[0]
        and cells[1].token == "HEIGHT"
        and 0 <= cells[1].left - cells[0].right < h
        and abs(cells[3].left - matched[0]["unit_note"]["bbox"][0]) < h
    ):
        result = read(join(cells[:2]), cells[2:], "height", "Mounting height")
        if result:
            yield {**result, "context": "Sign mounting height"}


def _scheduled(kind, label, fig, name):
    note = {
        "unit": "mm",
        "raw": label.text,
        "method": "layout",
        "bbox": bbox(label),
        "confidence": None,
    }
    item = _candidate(
        kind, name, fig, fig.text, "mm", "table_heading", "layout", ref=label, note=note
    )
    if item:
        item["context"] = "Schedule entry, check row and issue before use"
        return item


def _trench_table(rows):
    """Read only paired rows below explicit pipe and trench headings in mm."""
    heads = [
        join(r)
        for r in rows
        if len(r) == 2 and r[0].token in {"PIPE", "TRENCH"} and r[1].token in {"DIAMETER", "WIDTH"}
    ]
    if len(heads) > 24:
        return
    for a in heads:
        if a.token != "PIPEDIAMETER":
            continue
        h = a.height
        opposite = [
            b
            for b in heads
            if b.token == "TRENCHWIDTH"
            and abs(b.cy - a.cy) < h * 0.35
            and 2 * h < b.cx - a.cx < 24 * h
        ]
        if len(opposite) != 1:
            continue
        b = opposite[0]
        columns = []
        for heading in (a, b):
            unit = [
                join(r)
                for r in rows
                if len(r) in (1, 2)
                and r[-1].text.lower() == "(mm)"
                and (len(r) == 1 or re.fullmatch(r"['’]?[A-Z]['’]?", r[0].text))
                and 0.7 * h < r[0].cy - heading.cy < 2 * h
                and abs(join(r).cx - heading.cx) < h
            ]
            if len(unit) == 1:
                columns.append(join([heading, unit[0]]))
        if len(columns) != 2:
            continue
        area = [
            w
            for row in rows
            for w in row
            if a.cx - 3 * h < w.cx < b.cx + 3 * h and 2 * h < w.cy - a.cy < 38 * h
        ]
        if len(area) > 100:
            continue
        pairs = []
        for row in lines(area):
            if len(row) != 2 or not all(
                re.fullmatch("[1-9][0-9]{1,3}", w.text)
                and 0.65 * h < w.height < 1.4 * h
                and abs(w.cx - label.cx) < 1.2 * h
                for w, label in zip(row, columns)
            ):
                break
            x, y = row
            if int(x.text) >= int(y.text) or abs(x.cy - y.cy) > h * 0.3:
                break
            if pairs:
                previous = pairs[-1]
                if not 1 * h < x.cy - previous[0].cy < 6 * h or int(x.text) <= int(
                    previous[0].text
                ):
                    break
            elif x.cy - a.cy > 7 * h:
                break
            pairs.append(row)
        if len(pairs) < 2:
            continue
        for x, y in pairs:
            for kind, label, fig, name in (
                ("diameter", columns[0], x, "Pipe diameter"),
                ("width", columns[1], y, "Trench width"),
            ):
                if item := _scheduled(kind, label, fig, name):
                    item["context"] = (
                        f"Table row for {x.text} mm pipe and {y.text} mm trench. "
                        "Check the row and its applicability."
                    )
                    yield item


def schedule_row(words, columns):
    """Only the first unqualified row below multiple explicitly unit-labelled columns."""
    if len(columns) < 2:
        return
    matches = []
    for kind, label in columns:
        width = label.right - label.left
        candidates = [
            w
            for w in words
            if 0 < w.cy - label.bottom <= min(75, 14 * width)
            and abs(w.cx - label.cx) < max(3, width)
            and w.token
        ]
        if not candidates:
            continue
        fig = min(candidates, key=lambda w: w.cy)
        if (
            not re.fullmatch(r"[1-9]\d{1,5}", fig.text)
            or not 0.6 * width < fig.height < 2.7 * width
        ):
            continue
        if any(
            w != fig
            and abs(w.cy - fig.cy) < fig.height * 0.55
            and min(abs(w.right - fig.left), abs(w.left - fig.right)) < fig.height * 1.7
            for w in words
        ):
            continue
        matches.append((kind, label, fig))
    for kind, label, fig in matches:
        if any(
            k != kind
            and abs(f.cy - fig.cy) < fig.height * 0.35
            and abs(h.bottom - label.bottom) < fig.height * 1.7
            and 2 * fig.height < abs(f.cx - fig.cx) < min(84, 12 * fig.height)
            for k, h, f in matches
        ):
            if item := _scheduled(kind, label, fig, kind.capitalize() + " in schedule"):
                yield item


def _mounting_height(words):
    """A Mounting / Height / (mm) column has its own units and scope."""
    for head in [w for w in words if w.token == "MOUNTING"][:10]:
        stack = sorted(
            [
                w
                for w in words
                if abs(w.cx - head.cx) < head.height * 0.7 and 0 < w.cy - head.cy < 11 * head.height
            ],
            key=lambda w: w.cy,
        )
        if len(stack) < 3:
            continue
        label, units, fig = stack[:3]
        if not (
            label.token == "HEIGHT"
            and units.text.lower() == "(mm)"
            and 0.55 * head.height < label.cy - head.cy < 2 * head.height
            and 0.55 * head.height < units.cy - label.cy < 2 * head.height
            and re.fullmatch(r"[1-9]\d{2,4}", fig.text)
            and not any(
                abs(w.cy - fig.cy) < fig.height / 2
                and w != fig
                and min(abs(w.right - fig.left), abs(w.left - fig.right)) < 1.6 * fig.height
                for w in words
            )
        ):
            continue
        if item := _scheduled("height", join([head, label, units]), fig, "Mounting height"):
            yield item


def _drainage_schedules(words):
    """Read the output column of a two-column size table and retain its condition."""
    if not any(v.token in {"EFFECTIVE", "INTERNAL"} for v in words):
        return
    heads = []
    for row in lines(words):
        for a, b in zip(row, row[1:]):
            name = (a.token, b.token)
            if (
                name in (("EFFECTIVE", "LENGTH"), ("INTERNAL", "DIAMETER"))
                and 0 < b.left - a.right < a.height
            ):
                heads.append((name, join([a, b])))
    for name, head in heads[:6]:
        h = head.height
        area = [
            v
            for v in words
            if head.left - 13 * h < v.cx < head.right + h and -6 * h < v.cy - head.cy < 14 * h
        ]
        length = name[0] == "EFFECTIVE"
        own = "ROCKER" if length else "CHAMBER"
        if not any(
            v.token == own and v.cy < head.cy and head.left - 8 * h < v.left < head.right
            for v in area
        ):
            continue
        units = [
            v
            for v in area
            if v.text.casefold() == "(mm)"
            and abs(v.left - head.left) < h
            and 0.6 * h < v.cy - head.cy < 3.6 * h
        ]
        if len(units) != 1:
            continue
        unit = units[0]
        if not length:
            if not any(
                q.token == "MANHOLE" and head.left < q.cx < head.right and head.cy < q.cy < unit.cy
                for q in area
            ):
                continue
        elif not any(
            q.token == "SEWER"
            and 0 < head.left - q.left < 12 * h
            and abs(q.cy - head.cy) < h * 0.35
            for q in area
        ):
            continue
        # The condition column must also state its unit. Never infer a
        # chamber or pipe size from a threshold alone.
        inputs = [
            v
            for v in area
            if v.text.casefold() == "(mm)"
            and 3 * h < head.left - v.left < 13 * h
            and abs(v.cy - unit.cy) < h * 0.6
        ]
        if len(inputs) != 1:
            continue
        data = [
            w
            for w in area
            if 0.7 * h < w.cy - unit.cy < 10 * h
            and inputs[0].left - 1 < w.cx < head.right + h * 0.5
        ]
        results = []
        for row in lines(data):
            if (
                not 3 <= len(row) <= 4
                or not re.fullmatch(r"[1-9]\d{1,4}", row[-1].text)
                or abs(row[-1].cx - head.cx) > 1.2 * h
                or row[-2].right > head.left
                or any(not 0.75 * h < w.height < 1.3 * h for w in row)
            ):
                break
            condition = join(row[:-1]).text
            if not re.fullmatch(r"(?:\d{1,4} to |over |less than |up to )\d{1,4}", condition, re.I):
                break
            kind, label = (
                ("length", "Rocker pipe effective length")
                if length
                else ("diameter", "Internal manhole diameter")
            )
            if item := _scheduled(kind, join([head, unit]), row[-1], label):
                item["context"] = (
                    ("Sewer" if length else "Largest pipe")
                    + " diameter "
                    + condition.lower()
                    + " mm"
                )
                results.append(item)
        if len(results) >= 2:
            yield from results


def _wrapped_drainage(rows):
    """Require both halves of a wrapped road gully instruction."""
    for first in [r for r in rows if any(w.token in {"GULLY", "GULLIES"} for w in r)][:12]:
        words = first[1:] if re.fullmatch(r"\d+\.", first[0].text) else first
        if len(words) < 5:
            continue
        lead = join(words)
        following = [
            r
            for r in rows
            if abs(r[0].left - lead.left) < lead.height
            and 0.7 * lead.height < r[0].cy - lead.cy < 1.95 * lead.height
        ]
        if len(following) != 1:
            continue
        row = following[0]
        subject = " ".join(w.text.lower() for w in words[:5])
        values = []
        if (
            subject == "road gully connections shall be"
            and len(words) == 5
            and len(row) >= 3
            and row[1].token == "DIAMETER"
            and row[2].token in {"AND", "WITH"}
        ):
            values = [("diameter", "Gully connection diameter", row[0], row[1])]
        elif (
            subject == "road gullies shall be trapped"
            and len(words) == 6
            and len(row) >= 5
            and row[0].token == "DIAMETER"
            and row[1].text.lower() in {"x", "×"}
            and row[3].token == "DEEP"
            and row[4].token == "WITH"
        ):
            values = [
                ("diameter", "Gully diameter", words[-1], row[0]),
                ("depth", "Gully depth", row[2], row[3]),
            ]
        if all(re.fullmatch(r"\d{2,4}mm", v.text, re.I) for _, _, v, _ in values):
            for kind, label, fig, ref in values:
                item = _candidate(kind, label, fig, fig.text[:-2], "mm", "value", "layout", ref=ref)
                if item:
                    yield {
                        **item,
                        "context": "Road drainage specification, confirm site conditions",
                    }


def _specifications(rows):
    """Short, anchored notes printed in metric units, with a clear object or schedule."""
    ends = [r[0] for r in rows if r[0].text.lower() == "long."][:48]
    for row in rows:
        if not 2 <= len(row) <= 32:
            continue
        if (size := re.fullmatch(r"\d{2,4}[x×]\d{2,4}[x×](\d{1,3})mm", row[0].text, re.I)) and (
            row[1].token == "THICK" and not any(_unsafe(q) for q in row[2:])
        ):
            item = _candidate(
                "thickness",
                "Third size marked thick",
                row[0],
                size[1],
                "mm",
                "value",
                "layout",
                ref=row[1],
            )
            if item:
                yield {**item, "context": "Thickness only, verify orientation and specification"}
        if (
            len(row) == 8
            and [w.token for w in row[:2]] == ["BEAMS", ""]
            and row[1].text in {"-", "–"}
            and row[3].token == "THICK"
            and row[4].token == "STEEL"
            and row[5].token == "WITH"
            and row[7].token == "LONG"
            and all(re.fullmatch(r"\d+mm", v.text, re.I) for v in row[2:7:4])
        ):
            for kind, label, num, ref in (
                ("thickness", "Beam steel thickness", row[2], join(row[3:5])),
                ("length", "Beam length", row[6], row[7]),
            ):
                item = _candidate(kind, label, num, num.text[:-2], "mm", "value", "layout", ref=ref)
                if item:
                    yield {**item, "context": "Beam specification"}
        for i, fig in enumerate(row):
            m = re.fullmatch(r"([1-9]\d{0,5}(?:\.\d+)?)\s*(mm|m|cm)", fig.text, re.I)
            if not m:
                continue
            left = [w.token for w in row[:i]]
            right = [w.token for w in row[i + 1 :]]
            # Reject numerical qualifications, inequalities and tolerances.
            if any(_unsafe(w) for w in row[max(0, i - 2) : i] if w.token not in {"TO", "BE"}):
                continue
            if any(_unsafe(w) for w in row[i + 1 : i + 4] if w.token not in {"WITH", "AND"}):
                continue
            if (
                any(
                    v.token in {"MINIMUM", "MIN", "MAX", "MAXIMUM", "NOM", "APPROX", "TYP", "NOT"}
                    for v in row[max(0, i - 4) : i + 5]
                )
                or i
                and row[i - 1].token in {"TO", "AT"}
            ):
                continue
            if left[-3:] == ["DEPTH", "TO", "SUMP"] and not right:
                kind, name, ref = "depth", "Depth to sump", row[i - 3 : i]
                if i >= 4 and _unsafe(row[i - 4]):
                    continue
            elif (
                right[:3] in (["THICK", "INSITU", "CONCRETE"], ["THICK", "PRECAST", "CONCRETE"])
                and not left
            ):
                kind, name, ref = "thickness", "Concrete thickness", row[i + 1 : i + 4]
            elif left[-1:] == ["BEAMS"] and right[:2] == ["THICK", "STEEL"]:
                kind, name, ref = "thickness", "Beam steel thickness", row[i + 1 : i + 3]
            elif (
                right[:3] in (["TALL", "DOUBLE", "BEAMS"], ["TALL", "SINGLE", "BEAMS"]) and not left
            ):
                kind, name, ref = "height", "Beam height", row[i + 1 : i + 4]
            elif (
                len(left) >= 3
                and left[-2:] == ["SHALL", "BE"]
                and left[-3] in {"MOTORWAY", "SIGNS", "PIPES", "DUCTS", "POSTS"}
                and right[:1] == ["DIAMETER"]
            ):
                kind, name, ref = "diameter", "Specified diameter", row[i + 1 : i + 2]
            else:
                continue
            item = _candidate(kind, name, fig, m[1], m[2].lower(), "value", "layout", ref=join(ref))
            if item:
                yield {**item, "context": "Drawing note, verify the item and issue"}
        # A single named foundation length can wrap to a second line.
        if len(row) == 4 and [w.token for w in row[:3]] == ["FOUNDATION", "TO", "BE"]:
            fig = row[-1]
            n = VALUE.fullmatch(fig.text)
            if (
                n
                and n[2]
                and any(
                    abs(other.left - row[0].left) < 2
                    and 0.7 * fig.height < other.cy - fig.cy < 1.6 * fig.height
                    for other in ends
                )
            ):
                item = _candidate(
                    "length",
                    "Foundation length",
                    fig,
                    n[1],
                    n[2].lower(),
                    "value",
                    "layout",
                    ref=row[0],
                )
                if item:
                    yield {
                        **item,
                        "context": "Foundation specification, check the installed length",
                    }


def _size_columns(words):
    """Position multiple schedule entries below adjacent Width (mm) and Height (mm) headings."""
    if not any(w.token == "WIDTH" for w in words):
        return
    for row in lines(words):
        for j in range(len(row) - 3):
            a, b, c, d = row[j : j + 4]
            if not (
                a.token == "WIDTH"
                and c.token == "HEIGHT"
                and b.text.lower() == d.text.lower() == "(mm)"
                and 0 < c.left - b.right < a.height * 1.5
                and 0 < b.left - a.right < a.height
                and 0 < d.left - c.right < a.height
                and not (j and _unsafe(row[j - 1]) and a.left - row[j - 1].right < a.height)
            ):
                continue
            x, y = join([a, b]), join([c, d])
            h = max(x.height, y.height)
            if not 1.6 * h < y.cx - x.cx < 9 * h:
                continue
            panels = [
                v
                for v in words
                if a.left - h * 0.15 < v.cx < d.right + h * 0.15 and h * 0.65 < v.cy - x.cy < h * 12
            ]
            pairs = []
            for cells in lines(panels):
                if (
                    len(cells) != 2
                    or any(
                        abs(t.cx - label.cx) > h * 0.65
                        or not re.fullmatch(r"[1-9]\d{1,4}", t.text)
                        or not 0.48 * h < t.height < 1.5 * h
                        for t, label in zip(cells, [x, y])
                    )
                    or pairs
                    and cells[0].cy - pairs[-1][0].cy > h * 2.3
                ):
                    break
                pairs.append(cells)
            if len(pairs) >= 2 and pairs[0][0].cy - x.cy < 3 * h:
                for cells in pairs[:6]:
                    for label, fig, kind in zip([x, y], cells, ["width", "height"]):
                        if result := _scheduled(
                            kind, label, fig, kind.capitalize() + " in schedule"
                        ):
                            yield result
            return


def labelled(words, method, note=None, *, threshold=85):
    """Read labelled measurements without counting the same printed detail twice."""
    rows = list(_segments(words))
    from .bridge_sections import sections
    from .drawing_notes import wrap_constraints
    from .layer_notes import detail_sizes
    from .sections import bridge_notes, inline_sections, road_widths

    # A complete "between parapet rails" note spans two lines. Inspect
    # the whole neighbourhood, including any qualifiers, before filtering.
    bridge = list(bridge_notes(rows, note, _candidate)) if method == "layout" else []
    if method == "layout" and len(words) <= 2600:
        # Axis labels can straddle the unit and qualification. Keep the
        # complete group for this check, including "along centreline".
        from .support_spans import labelled as supports

        bridge.extend(supports(words, {w.token for w in words}, note, _candidate))
    if blocked := wrap_constraints(rows):
        rows = [r for r in rows if r[0] not in blocked]
    if method != "layout":
        yield from _read_rows(words, rows, method, note, threshold)
        return
    primary = []
    seen = set()
    for item in _read_rows(words, rows, method, note, threshold):
        key = (item["kind"], tuple(item["bbox"]), item["value_mm"])
        if key not in seen:
            primary.append(item)
            seen.add(key)
    # Give labelled schedules precedence over an overlapping short note.
    # Separate columns or different printed locations retain their evidence.
    used = {(v["kind"], tuple(v["bbox"])) for v in primary}
    for readings in (
        bridge,
        sections(rows, note, _candidate),
        road_widths(rows, note, _candidate),
        inline_sections(rows, _candidate),
        detail_sizes(rows, _candidate),
    ):
        for item in readings:
            key = (item["kind"], tuple(item["bbox"]))
            if key not in used:
                yield item
                used.add(key)
    yield from primary


def _read_rows(words, rows, method, note, threshold):
    from .drawing_notes import continued_layers, note_readings, section_widths
    from .sections import long_section_pipes

    seen = set()
    yield from _plates(rows, method, threshold)
    yield from _header_pairs(rows, method, threshold)
    yield from _stacked_pairs(rows, method, threshold)
    for pair in _table_pairs(rows, method, threshold):
        if pair.get("context"):
            # Keep the schedule type when a compact cell also parses
            # as a stand-alone label and figure.
            seen.add((pair["kind"], tuple(pair["bbox"])))
        yield pair
    if method == "layout":
        yield from long_section_pipes(words, _candidate)
        yield from continued_layers(rows, _candidate)
        yield from _trench_table(rows)
        yield from section_widths(words, _candidate)
        for detail in note_readings(rows, _candidate):
            seen.add((detail["kind"], tuple(detail["bbox"])))
            yield detail
        yield from _mounting_height(words)
        yield from _manholes(words)
        yield from _wrapped_drainage(rows)
        yield from _specifications(rows)
        yield from _drainage_schedules(words)
        yield from _size_columns(words)
    for row in rows:
        yield from _course(row, method)
        yield from _pipe_detail(row, method)
        yield from _postfix(row, method, threshold)
        if (
            len(row) == 4
            and row[0].token == "WIDTH"
            and row[2].token == "HEIGHT"
            and all((m := VALUE.fullmatch(w.text)) and m[2] for w in row[1::2])
            and row[2].left - row[1].right > row[1].height
        ):
            yield from _label_readings(row[2:], method, note, threshold)
        # Allow unambiguous compact labels such as Width=2.4m.
        seq = []
        for w in row:
            if method == "ocr":
                # A vertical cell boundary can become a standalone divider.
                if w.text == "|" and seq and re.fullmatch(r"\((mm|cm|m|km)\)", seq[-1].text, re.I):
                    continue
                if re.fullmatch(r"[‘|](Width|Height)", w.text, re.I):
                    w = replace(w, text=w.text[1:])
            split = re.fullmatch(r"([a-z]+[:=])([0-9][0-9,.]*(?:mm|m|cm|km)?)", w.text, re.I)
            if (
                split
                and method == "layout"
                and split[1].lower() in {"dia:", "diameter:"}
                and split[2].lower().endswith("mm")
                and seq
                and len(seq[-1].text) == 1
                and seq[-1].token.isalpha()
                and w.left - seq[-1].right >= w.height * 0.4
            ):
                # A lone vertical table border letter may precede a
                # self-contained label, figure and unit on a single glyph run.
                seq = []
            if split and LABEL.fullmatch(split[1]):
                seq.extend((replace(w, text=split[1]), replace(w, text=split[2])))
            else:
                seq.append(w)
        for item in _label_readings(seq, method, note, threshold):
            key = (item["kind"], tuple(item["bbox"]))
            if key not in seen:
                seen.add(key)
                yield item


def _manholes(words):
    """Associate a depth and a chamber size only within a headed manhole table.

    Never derive a depth by subtracting levels. Do not transfer a neighbouring
    cover size, or assume that every chamber is circular.
    """
    if not any(w.token == "MANHOLE" for w in words):
        return
    headers = []
    for group in lines(words):
        for a, b in zip(group, group[1:]):
            if a.token == "MANHOLE" and b.token == "SCHEDULE" and 0 < b.left - a.right < a.height:
                headers.append(join([a, b]))
    for heading in headers[:6]:
        h = heading.height
        if not 2 < h < 24:
            continue
        nearby = [
            w
            for w in words
            if 0.58 * h < w.cy - heading.cy < 2.95 * h and abs(w.cx - heading.cx) < 16 * h
        ]
        # Require unambiguous, stacked headings. Use the two levels only
        # to identify the table structure and the intervening column.
        header = sorted(
            (
                w
                for w in nearby
                if w.token in {"DEPTH", "TO", "COVER", "INVERT", "CHAMBER"}
                and w.cy - heading.cy < 1.66 * h
            ),
            key=lambda w: w.left,
        )
        if [w.token for w in header] != ["DEPTH", "TO", "COVER", "INVERT", "CHAMBER", "COVER"]:
            continue
        first = join(header[:2])
        down = [w for w in nearby if 0.5 * h < w.cy - first.cy < 1.65 * h]
        depth = sorted([w for w in down if abs(w.cx - first.cx) < 1.55 * h], key=lambda w: w.left)
        size = sorted(
            [w for w in down if header[4].cx < w.cx < (header[4].cx + header[5].cx) / 2],
            key=lambda w: w.left,
        )
        if (
            len(depth) != 2
            or depth[0].token != "INVERT"
            or depth[1].text != "(m)"
            or len(size) != 2
            or size[0].token != "SIZE"
            or size[1].text != "(mm)"
        ):
            continue
        ref = join([*header[:2], *depth])
        column = join(size)
        rows = [
            w
            for w in words
            if 0.58 * h < w.cy - column.cy <= 12 * h
            and first.left - 5 * h < w.cx < column.right + h
        ]
        for row in lines(rows):
            # Keep the row identifier in the evidence for similar adjacent chambers.
            values = [w for w in row if abs(w.cx - first.cx) < h]
            if len(values) != 1 or not re.fullmatch(r"\d{1,2}\.\d{1,3}m", values[0].text):
                continue
            fig = values[0]
            ident = [w for w in row if w.right < fig.left]
            if not (
                1 <= len(ident) <= 3 and re.fullmatch(r"[A-Za-z0-9 ./-]{1,22}", join(ident).text)
            ):
                continue
            if (
                len(
                    [
                        w
                        for w in row
                        if fig.right < w.left < header[4].left
                        and re.fullmatch(r"\d+\.\d+m", w.text)
                    ]
                )
                != 2
            ):
                continue
            context = "Manhole schedule row " + join(ident).text
            item = _candidate(
                "depth", "Depth to invert", fig, fig.text[:-1], "m", "value", "layout", ref=ref
            )
            if item:
                yield {**item, "context": context}
            cells = [w for w in row if abs(w.cx - column.cx) < 1.45 * h]
            if (
                len(cells) != 2
                or cells[1].text not in {"Ø", "⌀"}
                or not re.fullmatch(r"\d{2,4}", cells[0].text)
            ):
                continue
            note = {
                "unit": "mm",
                "raw": column.text,
                "method": "layout",
                "bbox": bbox(column),
                "confidence": None,
            }
            item = _candidate(
                "diameter",
                "Chamber diameter",
                join(cells),
                cells[0].text,
                "mm",
                "table_heading",
                "layout",
                ref=join([header[4], *size]),
                note=note,
            )
            if item:
                yield {**item, "context": context}


def _spans(ink, width, y, runs):
    """Split chained dimensions at crossing witnesses. Allow one narrow leader gap."""
    start = y * width
    row = ink[start : start + width]
    for m in runs.finditer(row):
        left, right = m.start(), m.end()
        if right - left < width * 0.042 or left < width * 0.022 or left > width * 0.82:
            continue
        # A witness must continue beyond the rule on BOTH sides. Concentrate
        # on vertical strokes, ignoring text that ends above the rule.
        ticks = []
        for dx in range(left, right):
            i = start + dx
            if not ink[i - 2 * width] or not ink[i + 2 * width]:
                continue
            if (
                sum(ink[i - 6 * width : i : width]) < 4
                or sum(ink[i + width : i + 5 * width : width]) < 2
            ):
                continue
            if ticks and dx - ticks[-1][1] <= 2:
                ticks[-1][1] = dx
            else:
                ticks.append([dx, dx])
        pairs = list(zip(ticks, ticks[1:]))
        if len(ticks) > 2 and ticks[0][0] - left < 3 and right - ticks[-1][1] <= 3:
            # A leader or the face of the object can also cross an overall
            # dimension. Check the complete rule after the shorter spans.
            pairs.append((ticks[0], ticks[-1]))
        for a, b in pairs:
            x, r = a[1], b[0]
            if max(40, width * 0.042) <= r - x <= width * 0.67 and r <= width * 0.85:
                yield x, r


def rules(image):
    """Find likely horizontal dimension lines flanked by witness lines.

    Candidate text must subsequently be centred above the rule. No scale,
    endpoint distance or drawing size enters the reported measurement.
    """
    width, height = image.size
    if min(width, height) < 160:
        return []
    ink = image.point(lambda p: 1 if p < 209 else 0).tobytes()
    gap = str(max(4, int(width * 0.005))).encode()
    runs = re.compile(rb"\x01{22,}(?:[\x00\x01]{1," + gap + rb"}\x01{22,})?")
    found = []
    for y in range(max(8, int(0.032 * height)), int(0.95 * height)):
        for x, r in _spans(ink, width, y, runs):
            if any(abs(x - u) < 5 and abs(r - v) < 5 and y - b <= 3 for u, v, b in found[-5:]):
                continue
            mid = (x + r) // 2
            # A separated island of lettering is expected above the line.
            half = min(40, (r - x) // 3)
            top = max(1, y - int(0.013 * height))
            patch = image.crop((mid - half, top, mid + half, y - 1))
            cols = (
                patch.point(lambda p: 255 if p < 187 else 0)
                .resize((patch.width, 1), resample=Image.Resampling.BOX)
                .tobytes()
            )
            on = [i for i, p in enumerate(cols) if p > 3]
            if (
                len(on) < 4
                or min(on) < 2
                or max(on) >= 2 * half - 2
                or abs(max(on) + min(on) - 2 * half) > max(9, half * 0.4)
            ):
                continue
            found.append((x, r, y))
            if len(found) >= 80:
                break
        if len(found) >= 80:
            break
    # Prefer the shortest enclosing witnesses when two rules share a centre.
    compact = []
    for x, r, y in sorted(found, key=lambda row: row[1] - row[0]):
        if not any(abs(x + r - a - b) < 6 and abs(y - c) <= 3 for a, b, c in compact):
            compact.append((x, r, y))
    # Prefer longer rules. This orders review leads, never assigns them to a field.
    return [
        (
            (x + r) * 500 / width,
            y * 1000 / height,
            [
                round(x * 1000 / width),
                round(y * 1000 / height),
                round(r * 1000 / width),
                round(y * 1000 / height),
            ],
        )
        for x, r, y in sorted(compact, key=lambda a: a[1] - a[0], reverse=True)[:18]
    ]


def callout(fig, note, rule, method):
    if method == "layout" and note["unit"] == "mm":
        diameter = re.fullmatch(r"(?:[Øø⌀∅]([1-9][0-9]{1,4})|([1-9][0-9]{1,4})[Øø⌀∅])", fig.text)
        if diameter:
            item = _candidate(
                "diameter",
                "Diameter symbol on dimension line",
                fig,
                diameter[1] or diameter[2],
                "mm",
                "sheet_note",
                method,
                ref=fig,
                note=note,
            )
            if item:
                item["line_bbox"] = rule
            return item
    if not re.fullmatch(r"[1-9][0-9]{2,5}", fig.text) or not reliable(fig, 87):
        return
    reading = _candidate(
        "unassigned",
        "Horizontal dimension",
        fig,
        fig.text,
        note["unit"],
        "sheet_note",
        method,
        note=note,
    )
    if reading:
        reading["line_bbox"] = rule
        return reading


def inline_figures(words, image):
    """Find explicit metric text interrupting a horizontal rule on both sides."""
    w, h = image.size
    remaining = 64
    for fig in words:
        m = VALUE.fullmatch(fig.text)
        if not m or not m[2] or not 2 < fig.height < 30:
            continue
        remaining -= 1
        if remaining < 0:
            return
        # A note or dimension range on the same line is not isolated.
        # On location plans a spot level can sit on the continuation
        # rule just above the inset caption. It is not a length.
        if any(
            v.token in {"CONTINUED", "CONTINUATION", "INSET", "MATCHLINE"}
            and abs(v.cy - fig.cy) < 2.2 * fig.height
            and abs(v.cx - fig.cx) < 5.5 * fig.height
            for v in words
        ):
            continue
        if any(
            v is not fig
            and abs(v.cy - fig.cy) < 0.75 * fig.height
            and max(fig.left - v.right, v.left - fig.right) < 2.6 * fig.height
            for v in words
        ):
            continue
        margin = max(18, round(1.8 * fig.height * h / 1000))
        left, right = round(fig.left * w / 1000), round(fig.right * w / 1000)
        gap = max(4, round(fig.height * h / 2500))
        if left < margin + gap or right + margin + gap >= w:
            continue
        top = max(0, round((fig.cy - 0.32 * fig.height) * h / 1000))
        bottom = min(h, round((fig.cy + 0.32 * fig.height) * h / 1000))
        if bottom - top < 4:
            continue
        marks = []
        for y in range(top, bottom):
            ink = image.crop((left - margin - gap, y, right + gap + margin, y + 1)).tobytes()
            if max(ink[:margin] + ink[-margin:]) < 122:
                marks.append(y)
        if not marks or marks[-1] - marks[0] > 2:
            continue
        # Verify light paper on either side. Solid fills and hatching can
        # otherwise look like a leader.
        if not all(
            min(image.crop((u, y, v, y + 1)).tobytes()) > 142
            for y in (top, bottom - 1)
            for u, v in ((left - margin - gap, left - gap), (right + gap, right + margin + gap))
        ):
            continue
        item = _candidate(
            "unassigned", "Horizontal dimension", fig, m[1], m[2].lower(), "value", "layout"
        )
        if item:
            y = round(marks[0] * 1000 / h)
            item["line_bbox"] = [
                round((left - margin - gap) * 1000 / w),
                y,
                round((right + margin + gap) * 1000 / w),
                y,
            ]
            yield item


def landing_lengths(words, image):
    """Two horizontal dimensions across a landing, one expressly approximate."""
    if not 6 <= len(words) <= 800 or not any(w.text.startswith("~") for w in words):
        return
    captions = [join(row) for row in _segments(words) if join(row).text.lower() == "top landing"]
    if len(captions) != 1:
        return
    caption = captions[0]
    row = [w for w in words if 2 * caption.height < caption.cy - w.cy < 7 * caption.height]
    if len(row) != 2:
        return
    a, b = sorted(row, key=lambda v: v.cx)
    if not (
        re.fullmatch(r"~[1-9]\d{0,2}(?:\.\d{1,2})?m", a.text)
        and re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{1,2})?m", b.text)
        and abs(a.cy - b.cy) < 0.16 * a.height
        and abs(a.height - b.height) < 0.14 * a.height
        and a.cx < caption.cx < b.cx
        and b.left - a.right > 9 * a.height
    ):
        return
    # Retain the original qualifier in the record. Reuse the isolated
    # text and line checks on the numeric part of the first annotation.
    found = list(inline_figures([replace(a, text=a.text[1:]), b], image))
    if len(found) != 2:
        return
    y = found[0]["line_bbox"][1]
    if found[1]["line_bbox"][1] != y:
        return
    w, h = image.size
    middle = round(y * h / 1000)
    left, right = (
        round(found[0]["line_bbox"][2] * w / 1000),
        round(found[1]["line_bbox"][0] * w / 1000),
    )
    if not 1 < middle < h - 4 or right - left < 24:
        return
    data = image.crop((left, middle - 1, right, middle + 2)).tobytes()
    if not any(max(data[i * (right - left) : (i + 1) * (right - left)]) < 154 for i in range(3)):
        return
    # Confirm the outer limits and the common witness line. The printed
    # lengths, and only those, supply the magnitudes.
    depth = round(1.8 * a.height * h / 1000)
    if depth < 8 or middle + depth >= h:
        return
    strip = image.crop((0, middle + 2, w, middle + depth))
    axes = [
        i
        for i, v in enumerate(
            strip.point(lambda p: 255 if p < 156 else 0)
            .resize((w, 1), Image.Resampling.BOX)
            .tobytes()
        )
        if v > 232
    ]
    for v, original, label in zip(
        found, (a, b), ("Approximate horizontal length", "Horizontal length")
    ):
        x = original.cx * w / 1000
        start = max((i for i in axes if i < x), default=0)
        end = min((i for i in axes if i > x), default=w)
        if not (
            0 < start < x < end < w
            and abs((start + end) / 2 - x) < 0.32 * original.height * w / 1000
        ):
            return
        v.update(
            kind="length",
            label=label,
            raw=original.text,
            label_bbox=bbox(caption),
            line_bbox=[round(start * 1000 / w), y - 1, round(end * 1000 / w), y + 1],
            context="Check the approach on the elevation. The landing level is a separate annotation.",
        )
    if abs(found[0]["line_bbox"][2] - found[1]["line_bbox"][0]) <= 2:
        yield from found


def centre_word(words, x, y):
    matches = [
        w
        for w in words
        if abs(w.cx - x) <= 3.5 and 0.6 < y - w.cy < 13 and w.height > 1.5 and w.token
    ]
    if len(matches) != 1:
        return
    fig = matches[0]
    if not (
        fig.text.isdigit()
        or fig.confidence is None
        and re.fullmatch(r"[Øø⌀∅][1-9][0-9]{1,4}|[1-9][0-9]{1,4}[Øø⌀∅]", fig.text)
    ) or not reliable(fig, 87):
        return
    if any(
        v is not fig
        and v.token
        and abs(v.cy - fig.cy) < 0.6 * fig.height
        and max(v.left - fig.right, fig.left - v.right) < max(6, fig.height * 1.8)
        for v in words
    ):
        return
    return fig
