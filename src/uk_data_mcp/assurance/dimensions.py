"""Review-only metric annotations. Pixel positions locate ink, never supply a distance."""

from __future__ import annotations

import re
from dataclasses import replace

from PIL import Image

from .drawing import measurement, mm
from .title_block import bbox, join, reliable

MAX_PER_PAGE = 12
MAX_PER_DOCUMENT = 24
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
    "outside",
    "inside",
}
RESTRICT = re.compile(
    r"(?:min(?:imum)?|max(?:imum)?|nom(?:inal)?|approx(?:imate(?:ly)?)?|typ(?:ical)?|"
    r"var(?:ies|iable)?|not|less|greater|more|over|under|to|tolerance|about|scale|"
    r"up|between|or|from|at|x|fall|pitch|centres|chainage|aod|level|each|c/c|"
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
    runs = []
    for w in sorted(words, key=lambda a: (a.left, a.top)):
        live = []
        best = None
        dist = float("inf")
        for seq in runs:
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
                and max(w.height, tail.height) <= 2.45 * small
                and dy < dist
            ):
                dist = dy
                best = seq
        if best is not None:
            best.append(w)
        else:
            live.append([w])
        if len(live) > 256:
            raise ValueError("Too many overlapping dimension rows")
        runs = live
    yield from runs


def unit_notes(words, method):
    """Only a general dimensions note can supply the unit on a separate figure."""
    notes = []
    for row in _segments(words):
        for i, word in enumerate(row):
            if word.token not in {"DIMENSIONS", "DIMS"}:
                continue
            start = i - 1 if i and row[i - 1].token == "ALL" else i
            j = i + 1
            for option in ({"ARE", "GIVEN", "SHOWN"}, {"GIVEN", "SHOWN"}):
                if j < len(row) and row[j].token in option:
                    j += 1
            if j + 1 >= len(row) or row[j].token != "IN":
                continue
            unit = UNITS.get(row[j + 1].token.lower())
            if not unit or (
                start
                and row[start - 1].token
                not in {"NOTES", "1", "01", "GENERAL", "OTHERWISE", "STATED", "NOTED"}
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
        key = NAMES[match[1].lower()]
        start = i
        while start > 0 and i - start < 2 and row[start - 1].text.lower() in QUALIFIERS:
            start -= 1
        if start and _unsafe(row[start - 1]):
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
        if basis == "sheet_note" and (key in {"span", "bore", "cover"} or len(number[1]) < 2):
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


def labelled(words, method, note=None, *, threshold=85):
    """Read explicit label-value pairs on one line, including a unit on the label."""
    seen = set()
    for row in _segments(words):
        # Allow unambiguous compact labels such as Width=2.4m.
        seq = []
        for w in row:
            split = re.fullmatch(r"([a-z]+[:=])([0-9][0-9,.]*(?:mm|m|cm|km)?)", w.text, re.I)
            if split and LABEL.fullmatch(split[1]):
                seq.extend((replace(w, text=split[1]), replace(w, text=split[2])))
            else:
                seq.append(w)
        for item in _label_readings(seq, method, note, threshold):
            key = (item["kind"], tuple(item["bbox"]))
            if key not in seen:
                seen.add(key)
                yield item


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


def centre_word(words, x, y):
    matches = [
        w
        for w in words
        if abs(w.cx - x) <= 3.5 and 0.6 < y - w.cy < 13 and w.height > 1.5 and w.token
    ]
    if len(matches) != 1:
        return
    fig = matches[0]
    if not fig.text.isdigit() or not reliable(fig, 87):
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
