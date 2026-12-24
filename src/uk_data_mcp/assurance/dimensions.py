"""Review-only metric annotations. Pixel positions locate ink, never supply a distance."""

from __future__ import annotations

import re
from collections import defaultdict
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
            if (
                not unit
                or not re.fullmatch(r"[A-Za-z]+[.,:;]?", row[j + 1].text)
                or (
                    start
                    and row[start - 1].token
                    not in {"NOTES", "GENERAL", "OTHERWISE", "STATED", "NOTED"}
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
        key = NAMES[match[1].lower()]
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


def _header_pairs(rows, method, threshold):
    """A Dimensions (mm) heading belongs only to the adjacent Width / Height line."""
    headers = [
        (join(row), m[1].lower())
        for row in rows
        if len(row) == 2
        and row[0].token == "DIMENSIONS"
        and (m := re.fullmatch(r"\((mm|cm|m|km)\):?", row[1].text, re.I))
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


def _postfix(row, method, threshold):
    """Keep units and the named object in callouts such as '130mm diameter bit'."""
    for i, fig in enumerate(row[:-1]):
        number = VALUE.fullmatch(fig.text)
        if not number or not number[2] or not reliable(fig, threshold):
            continue
        word = row[i + 1]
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
        "width": "width",
        "height": "height",
    }
    names = []
    values = []
    for row in rows:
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
        aligned = [
            (fig, value, unit)
            for fig, value, unit in values
            if 0 < fig.left - label.right < min(180, 18 * h)
            and abs(fig.cy - label.cy) <= 0.43 * h
            and 0.5 < fig.height / h < 1.75
        ]
        if len(aligned) != 1:
            continue
        fig, value, unit = aligned[0]
        if any(
            w.text.strip("|")
            and abs(w.cy - label.cy) <= 0.45 * h
            and (
                label.right < w.cx < fig.left
                or (0 <= label.left - w.right < 3 * h and _unsafe(w))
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
        if (
            sum(
                key == neighbours[name]
                and unit == u
                and 0.62 * label.height < abs(word.cy - label.cy) < 2.7 * label.height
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
            yield candidate


def labelled(words, method, note=None, *, threshold=85):
    """Read explicit label-value pairs on one line, including a unit on the label."""
    seen = set()
    rows = list(_segments(words))
    yield from _header_pairs(rows, method, threshold)
    yield from _table_pairs(rows, method, threshold)
    for row in rows:
        yield from _postfix(row, method, threshold)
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
