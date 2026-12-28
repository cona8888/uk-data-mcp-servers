"""Repeated readings on inspection sketches with explicit metric units."""

from __future__ import annotations

import re
from decimal import Decimal

from PIL import Image

from . import ruled_scans
from .title_block import join

_DIAMETER = re.compile(r"(ID|OD)=([1-9]\d{0,3}(?:\.\d{1,2})?)mm")
_SIZE = re.compile(r"([1-9]\d{0,2})mm")


def _pixels(image, box):
    return tuple(round(a * b / 1000) for a, b in zip(box, image.size * 2, strict=True))


def _read(image, api, box, *, factor=1, mode=11):
    from .recognition import tess_words

    if not (0 <= box[0] < box[2] <= 1000 and 0 <= box[1] < box[3] <= 1000):
        return []
    crop = image.crop(_pixels(image, box))
    if factor != 1:
        crop = crop.resize(tuple(round(a * factor) for a in crop.size), Image.Resampling.LANCZOS)
    return tess_words(api, crop, box, mode)


def _verified(image, api, area, pattern):
    """Three complete reads, no missing or additional decimal point."""
    from ..bridge_check.linework import punctuation

    consensus = []
    for factor in (1.0, 1.36, 1.83):
        words = _read(image, api, area, factor=factor, mode=7)
        if not words or len(words) > 3:
            return
        match = pattern.fullmatch(join(words, "").text)
        if not match or min(w.confidence for w in words) < 68:
            return
        if pattern is _DIAMETER and (len(words) < 2 or words[0].text != match[1] + "="):
            return
        fig = join(words[1:] if pattern is _DIAMETER else words, "")
        if not punctuation(
            image, _pixels(image, (fig.left, fig.top, fig.right, fig.bottom)), fig.text
        ):
            return
        consensus.append((fig, words[0]))
    if (
        len({(a.text, b.text if pattern is _DIAMETER else "") for a, b in consensus}) != 1
        or max(f.confidence for f, _ in consensus) < 88
        or any(
            abs(f.cx - consensus[0][0].cx) > 1.5 or abs(f.cy - consensus[0][0].cy) > 1.5
            for f, _ in consensus
        )
    ):
        return
    return max(consensus, key=lambda item: item[0].confidence)


def _adjacent_value(label, words):
    """Locate the full unit-bearing token. Check without rounding or completing it."""
    i = words.index(label) + 1
    if i >= len(words):
        return
    value = words[i]
    if i + 1 < len(words) and words[i + 1].text == "mm":
        after = words[i + 1]
        if not 0 <= after.left - value.right <= 9 or abs(after.cy - value.cy) >= 2:
            return
        value = join([value, after], "")
    if (
        0 <= value.left - label.right <= 10
        and abs(value.cy - label.cy) < 2
        and value.confidence >= 68
        and _DIAMETER.fullmatch(label.text + value.text)
    ):
        return value


def _diameters(image, api, candidate, *, upright=False):
    words = _read(image, api, (100, 237, 885, 500))
    threshold = 68 if upright else 78
    labels = [
        w
        for w in words
        if w.text in ("ID=", "OD=") and w.confidence >= threshold and 3 < w.height < 14
    ]
    if not 2 <= len(labels) <= 12:
        return
    confirmed = []
    for w in labels:
        if upright:
            # A right-hand witness can be only a few pixels from the
            # unit. Demand three complete readings in the smaller box
            # and agreement with the full detail, including any decimal.
            v = _adjacent_value(w, words)
            if v is None:
                continue
            box = (w.left - 2, min(w.top, v.top) - 2, v.right + 2, max(w.bottom, v.bottom) + 2)
            pair = _verified(image, api, box, _DIAMETER)
            if not pair or pair[0].text != v.text or abs(pair[0].cx - v.cx) >= 2:
                continue
        else:
            pair = _verified(
                image, api, (w.left - 8, w.top - 4, w.right + 65, w.bottom + 4), _DIAMETER
            )
        if (
            pair
            and pair[1].text == w.text
            and max(abs(pair[1].cx - w.cx), abs(pair[1].cy - w.cy)) < 2
        ):
            confirmed.append(pair)
    # ID could otherwise mean identifier. Accept only an unambiguous
    # inner/outer pair on one detail, each with its own explicit unit.
    for inner, name in confirmed:
        if name.text != "ID=":
            continue
        outer = [
            (f, w)
            for f, w in confirmed
            if w.text == "OD=" and abs(f.cx - inner.cx) < 24 and 14 < f.cy - inner.cy < 105
        ]
        if len(outer) != 1 or Decimal(outer[0][0].text[:-2]) <= Decimal(inner.text[:-2]):
            continue
        if (
            sum(
                1
                for f, w in confirmed
                if w.text == "ID="
                and abs(f.cx - outer[0][0].cx) < 24
                and 14 < outer[0][0].cy - f.cy < 105
            )
            != 1
        ):
            continue
        for fig, label in [(inner, name), outer[0]]:
            kind = "Inside diameter" if label.text == "ID=" else "Outside diameter"
            item = candidate("diameter", kind, fig, fig.text[:-2], "mm", "value", "ocr", ref=label)
            if item:
                yield {
                    **item,
                    "context": "ID and OD on a spring detail. Confirm which spring and inspection date apply.",
                }


def _plate(image, api, candidate, *, upright=False, rocker=False):
    """Preserve a pair of clear plate callouts. Do not infer an installed gap."""
    words = _read(image, api, (105, 270, 638, 641 if upright else 532))
    name = "ROCKER" if rocker else "SLIDE"
    titles = [
        join([a, b])
        for a, b in zip(words, words[1:])
        if a.token == name
        and b.token == "PLATE"
        and abs(a.cy - b.cy) < 2
        and min(a.confidence, b.confidence) > (79 if upright else 85)
    ]
    if not 1 <= len(titles) <= 5:
        return
    for title in titles:
        near = []
        for i, w in enumerate(words):
            if (
                w.text == "mm"
                and i
                and words[i - 1].text.isdigit()
                and abs(words[i - 1].cy - w.cy) < 1.5
                and (not upright or 0 <= w.left - words[i - 1].right <= 9)
            ):
                w = join([words[i - 1], w], "")
            if (
                abs(w.cx - title.cx) < (90 if rocker else 70)
                and 28 < w.cy - title.cy < (87 if rocker else 75)
                and 3 < w.height < 12
                and _SIZE.fullmatch(w.text)
            ):
                near.append(w)
        if (
            len(near) != 2
            or abs(near[0].cy - near[1].cy) > 2
            or not 35 < abs(near[0].cx - near[1].cx) < (150 if rocker else 105)
        ):
            continue
        result = []
        for w in near:
            box = (w.left - 5, w.top - 5, w.right + 5, w.bottom + 4)
            if upright:
                box = (w.left - 4, w.top - 3, w.right + 4, w.bottom + 3)
            pair = _verified(image, api, box, _SIZE)
            if not pair:
                continue
            fig = pair[0]
            if fig.text != w.text and (upright or w.confidence >= 80):
                continue
            if upright and (w.confidence < 80 or abs(fig.cx - w.cx) > 2):
                continue
            item = candidate(
                "unassigned",
                name.capitalize() + " plate callout",
                fig,
                fig.text[:-2],
                "mm",
                "value",
                "ocr",
                ref=title,
            )
            if item:
                result.append(
                    {
                        **item,
                        "context": "Inspection sketch. Check the arrow position and work stage. No installed clearance inferred.",
                    }
                )
        if len(result) == 2:
            yield from result


def _spring_lines(view, edge):
    """Rotated length callouts require two witness lines and two broad arrowheads."""
    from ..bridge_check.linework import ink
    from .ruled_scans import bands, profile

    w, h = view.size
    left, right = round(w * 0.39), round(w * 0.9)
    start, end = (0.13, 0.25) if edge == "above" else (0.76, 0.89)
    top = round(start * h)
    rows = bands(profile(ink(view.crop((left, top, right, round(end * h))))), 110)
    if len(rows) > 20:
        return
    for a, b in rows:
        if b - a > 6:
            continue
        y = top + (a + b) // 2
        row = ink(view.crop((left, y - 3, right, y + 4)))
        for s, t in bands(profile(row, True), 56, 8):
            if not 0.2 * w < t - s < 0.38 * w:
                continue
            x, r = left + s, left + t
            if any(
                max(profile(ink(view.crop((v - 6, y - 32, v + 6, y + 32))), True)) < 200
                for v in (x, r)
            ):
                continue
            wings = [
                sum(n > 67 for n in profile(ink(view.crop((v + 5, y - 9, v + 28, y + 9))), True))
                for v in (x, r - 33)
            ]
            if min(wings) < 6 or max(wings) > 20 or abs(wings[0] - wings[1]) > 4:
                continue
            yield x, y, r


def _spring_sizes(image, api, candidate):
    """Check a printed end-to-end size separately. A bare 'mm' is not a value."""
    from ..bridge_check.linework import page_box
    from .recognition import _turned_box

    view = image.transpose(Image.Transpose.ROTATE_90)
    for edge, area in (("above", (506, 94, 803, 185)), ("below", (506, 800, 803, 940))):
        lines = list(_spring_lines(view, edge))
        if len(lines) != 1:
            continue
        x, y, r = lines[0]
        words = _read(view, api, area)
        values = [
            w
            for w in words
            if w.confidence >= 85
            and _SIZE.fullmatch(w.text)
            and abs(w.cx - 500 * (r + x) / view.width) < 16
            and 19 < abs(w.cy - 1000 * y / view.height) < 74
        ]
        if len(values) != 1:
            continue
        v = values[0]
        found = _verified(view, api, (v.left - 6, v.top - 5, v.right + 7, v.bottom + 5), _SIZE)
        if not found or found[0].text != v.text:
            continue
        fig = found[0]
        item = candidate(
            "unassigned", "Spring detail callout", fig, fig.text[:-2], "mm", "value", "ocr"
        )
        if item:
            item.update(
                bbox=_turned_box(item["bbox"], 90),
                line_bbox=page_box(view.size, (x, y - 3, r, y + 4), 90),
                rotate_ccw=90,
                context="Spring sketch. Check which spring, work stage and endpoints apply.",
            )
            yield item


def sketch(image, api, candidate, *, upright=False):
    # The display rotation in some inspection archives is a quarter
    # turn past upright. Do not rotate by aspect ratio alone.
    from .recognition import _turned_box

    area = (550, 25, 967, 215)
    corner = image.crop(_pixels(image, area))
    if len(ruled_scans.rules(corner, False, 0.32 if upright else 0.41)) < 3:
        return
    header = _read(image, api, area)
    tokens = {w.token for w in header if w.confidence >= 80}
    if not {"INSPECTION", "DEPARTMENT"} <= tokens:
        return
    if upright:
        second = _read(image, api, area, factor=1.6)
        again = {w.token for w in second if w.confidence >= 80}
        if not {"INSPECTION", "DEPARTMENT"} <= {w.token for w in second if w.confidence >= 75}:
            return
        if {"EXPANSION", "JOINT"} <= again and any(
            w.token == "JOINT" and w.confidence >= 70 for w in header
        ):
            tokens.add("JOINT")
        tokens.intersection_update(again)
    if {"SPRING", "DIMENSIONS"} <= tokens:
        readings = _diameters(image, api, candidate, upright=upright)
        if upright:
            pair = list(readings)
            if pair:
                yield from pair
                yield from _spring_sizes(image, api, candidate)
            return
    elif {"EXPANSION", "JOINT"} <= tokens:
        record = _read(image, api, (65, 604, 827, 792))
        if not {"INSPECTION", "RECORD", "DIMENSIONAL", "CHECKS"} <= {
            w.token for w in record if w.confidence >= 85
        }:
            return
        readings = _plate(image, api, candidate, upright=upright)
        if upright:
            # Two headings close to one another can claim the same
            # measurements. Withhold ambiguous pairs in their entirety.
            pairs = [*readings, *_plate(image, api, candidate, upright=True, rocker=True)]
            seen = set()
            for item in pairs:
                box = tuple(item["bbox"])
                if box in seen:
                    return
                seen.add(box)
            yield from pairs
            return
    else:
        return
    for item in readings:
        for key in ("bbox", "label_bbox"):
            item[key] = _turned_box(item[key], 90)
        yield {**item, "rotate_ccw": 90}


def read(source, api, candidate):
    """Bounded single-image PDFs only. No extra rendering on dense sheets."""
    import pypdfium2 as pdf

    if pdf.raw.FPDFPage_CountObjects(source) != 1:
        return
    obj = next(source.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE], max_depth=1), None)
    if obj is None:
        return
    w, h = obj.get_px_size()
    wide, high = source.get_size()
    if source.get_rotation() == 0 and wide > high:
        from . import pale_plan

        yield from pale_plan.read(source, w, h, api, candidate)
        return
    upright = wide < high
    if not upright and source.get_rotation() != 90:
        return
    if upright:
        wide, high = high, wide
        if h > w:
            w, h = h, w
    if not (
        1450 < h < w <= 3500
        and 1 < high < wide < 100000
        and 1.25 < w / h < 1.63
        and abs(wide / high - w / h) < 0.03
    ):
        return
    from contextlib import closing

    with closing(
        source.render(scale=w / wide, grayscale=True, may_draw_forms=False, draw_annots=True)
    ) as bitmap:
        image = bitmap.to_pil()
        if upright:
            image = image.copy()
        else:
            image = image.transpose(Image.Transpose.ROTATE_90)
    yield from sketch(image, api, candidate, upright=upright)
