"""Repeated readings on sideways inspection sketches with explicit metric units."""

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


def _diameters(image, api, candidate):
    words = _read(image, api, (100, 237, 885, 500))
    labels = [
        w for w in words if w.text in ("ID=", "OD=") and w.confidence >= 78 and 3 < w.height < 14
    ]
    if not 2 <= len(labels) <= 12:
        return
    confirmed = []
    for w in labels:
        pair = _verified(image, api, (w.left - 8, w.top - 4, w.right + 65, w.bottom + 4), _DIAMETER)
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


def _plate(image, api, candidate):
    """Preserve a pair of clear callouts below a slide plate. Do not infer a gap."""
    words = _read(image, api, (105, 270, 638, 532))
    titles = [
        join([a, b])
        for a, b in zip(words, words[1:])
        if a.token == "SLIDE"
        and b.token == "PLATE"
        and abs(a.cy - b.cy) < 2
        and min(a.confidence, b.confidence) > 85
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
            ):
                w = join([words[i - 1], w], "")
            if (
                abs(w.cx - title.cx) < 70
                and 28 < w.cy - title.cy < 75
                and 3 < w.height < 12
                and _SIZE.fullmatch(w.text)
            ):
                near.append(w)
        if (
            len(near) != 2
            or abs(near[0].cy - near[1].cy) > 2
            or not 35 < abs(near[0].cx - near[1].cx) < 105
        ):
            continue
        result = []
        for w in near:
            pair = _verified(image, api, (w.left - 5, w.top - 5, w.right + 5, w.bottom + 4), _SIZE)
            if not pair:
                continue
            fig = pair[0]
            if fig.text != w.text and w.confidence >= 80:
                continue
            item = candidate(
                "unassigned",
                "Slide plate callout",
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


def sketch(image, api, candidate):
    # The display rotation in some inspection archives is a quarter
    # turn past upright. Do not rotate by aspect ratio alone.
    from .recognition import _turned_box

    area = (550, 25, 967, 215)
    corner = image.crop(_pixels(image, area))
    if len(ruled_scans.rules(corner, False, 0.41)) < 3:
        return
    header = _read(image, api, area)
    tokens = {w.token for w in header if w.confidence >= 80}
    if not {"INSPECTION", "DEPARTMENT"} <= tokens:
        return
    if {"SPRING", "DIMENSIONS"} <= tokens:
        readings = _diameters(image, api, candidate)
    elif {"EXPANSION", "JOINT"} <= tokens:
        record = _read(image, api, (65, 604, 827, 792))
        if not {"INSPECTION", "RECORD", "DIMENSIONAL", "CHECKS"} <= {
            w.token for w in record if w.confidence >= 85
        }:
            return
        readings = _plate(image, api, candidate)
    else:
        return
    for item in readings:
        for key in ("bbox", "label_bbox"):
            item[key] = _turned_box(item[key], 90)
        yield {**item, "rotate_ccw": 90}


def read(source, api, candidate):
    """Bounded single-image PDFs only. No extra rendering on dense sheets."""
    import pypdfium2 as pdf

    if source.get_rotation() != 90 or pdf.raw.FPDFPage_CountObjects(source) != 1:
        return
    obj = next(source.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE], max_depth=1), None)
    if obj is None:
        return
    w, h = obj.get_px_size()
    wide, high = source.get_size()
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
        image = bitmap.to_pil().transpose(Image.Transpose.ROTATE_90)
    yield from sketch(image, api, candidate)
