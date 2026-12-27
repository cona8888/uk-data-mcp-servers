"""Locate and cross-read a ruled number / issue pair on an upright sheet."""

from __future__ import annotations

import re

from PIL import Image, ImageOps

from ..assurance.drawing import drawing_identifier
from ..assurance.recognition import PAGE, tess_words
from ..assurance.ruled_scans import bands, profile, rules
from .linework import ink, page_box

_HEADING = re.compile(r"(?:DRAWING|DWG)(?:NUMBER|NO[.]?|REF[.]?):?")
_ISSUE = re.compile(r"REV(?:ISION)?[.]?:?")
_NUMBER = re.compile(r"[A-Z0-9]{2,14}(?:-[A-Z0-9_]{1,19}){2,7}")
_ARCHIVE = re.compile(r"(?:[A-Z]{0,3}[0-9]{4,10}[A-Z]?/[0-9]{2,5}(?:/[0-9A-Z]{2,6})?)")
_SHORT = re.compile(r"(?:[A-Z][0-9]{2}|[A-Z][1-9]|[A-Z]|[1-9][0-9]?)")


def frames(image, *, narrow=False):
    """Demand an adjacent short cell with a vertical separator spanning the row."""
    w, h = image.size
    x, y = round(0.81 * w), round(0.808 * h)
    corner = image.crop((x, y, w, h))
    rows = rules(corner, fraction=0.38 if narrow else 0.57)
    for t, z in list(zip(rows, rows[1:]))[:-4:-1]:
        if not max(38, 0.010 * h) <= z - t <= 0.073 * h or z < corner.height * 0.61:
            continue
        cols = rules(corner.crop((0, t + 3, corner.width, z - 3)), True, 0.78)
        if len(cols) > 26:
            continue
        for a, b, c in zip(cols, cols[1:], cols[2:]):
            if (
                b - a > max((0.046 if narrow else 0.074) * w, 2.15 * (z - t), 2.1 * (c - b))
                and 0.35 * (z - t) <= c - b < 2.5 * (z - t)
                and c > 0.63 * corner.width
            ):
                yield (x + a, y + t, x + b, x + c, y + z)


def rows(image, box):
    x, t, r, z = box
    crop = ink(image.crop(box))
    raw = bands(profile(crop), 3, 1)
    return [(x, t + a, r, t + b) for a, b in raw if b - a >= 7]


def passes(image, box, api, *, underline=False):
    x, t, r, b = box
    treatments = ((1.05, 2), (1.45, 3), (1.8, 2))
    if b - t < 10:
        treatments = ((1, 5), (1.25, 6), (1.7, 5), (2, 5), (2.3, 5))
    elif r - x < 0.045 * image.width:
        treatments = ((1, 6), (1.25, 6), (1.05, 2), (1.45, 3))
    for factor, pad in treatments:
        part = image.crop((x, t - pad, r, b + (8 if underline else pad)))
        size = tuple(round(v * factor) for v in part.size)
        if size[0] * size[1] > 800_000:
            return
        expanded = ImageOps.expand(
            part.resize(size, Image.Resampling.LANCZOS), 18 if b - t < 10 else 12, 255
        )
        words = tess_words(api, expanded, PAGE, 7)
        if words:
            token = "".join(w.text for w in words)
            if token.isascii():
                yield token.upper(), min(w.confidence for w in words)


def text(image, box, api, pattern, minimum, *, underline=False):
    valid = [
        (v, q) for v, q in passes(image, box, api, underline=underline) if pattern.fullmatch(v)
    ]
    if len(valid) < 2 or len({v for v, _ in valid}) != 1 or max(q for _, q in valid) < minimum:
        return
    return valid[0][0]


def _separate_cells(image, top, bottom, api):
    # Check the two complete aligned rows. Do not infer a missing letter
    # from a neighbouring page or interpret an offset cell as a suffix.
    parts = []
    anchors = []
    for rect, count in ((top, 3), (bottom, 4)):
        x, y, _, b = rect
        groups = bands(profile(ink(image.crop(rect)), True), 22, round(0.8 * (b - y)))
        if len(groups) != count:
            return
        anchors.append([a for a, _ in groups])
        for a, r in groups:
            if a < 3:
                return
            value = text(
                image, (x + a - 2, y, x + r + 2, b), api, re.compile(r"[A-Z0-9_]{1,16}"), 85
            )
            if not value:
                return
            parts.append(value)
    if not all(
        abs(a - b) <= 0.55 * (top[3] - top[1])
        for a, b in zip(anchors[0], [anchors[1][i] for i in (0, 1, 3)], strict=True)
    ):
        return
    result = "-".join(parts)
    if re.fullmatch(
        r"[A-Z0-9]{4,14}-[A-Z0-9]{2,6}-[A-Z0-9]{1,8}-[A-Z0-9_]{1,16}-[A-Z]{2}-[A-Z]{1,3}-[0-9]{4,7}",
        result,
    ):
        return result, "components"


def code(image, values, api):
    if len(values) == 1:
        result = text(image, values[0], api, _NUMBER, 70)
        if result and any(c.isdigit() for c in result):
            return result, "one_row"
    elif len(values) == 4:
        # Two numbered rows separated from the two bands of component labels.
        # A space between printed components is normalised only after reading
        # BOTH sets of column names. Keep the fact of the join with the result.
        header, top, bottom, footer = values
        # The lower headings can touch a bottom ruling on the scan.
        if min(row[3] - row[1] for row in (top, bottom)) < 1.26 * (header[3] - header[1]):
            return
        heading = text(
            image, header, api, re.compile(r"(?:[A-Z0-9]{2,8}PIN|PROJECT)\|ORIGINATOR\|VOLUME"), 75
        )
        if not heading:
            return
        if not text(image, footer, api, re.compile(r"LOCATION\|TYPE\|ROLE\|NUMBER"), 70):
            return
        if heading.startswith("PROJECT|"):
            return _separate_cells(image, top, bottom, api)
        prefix = text(
            image, top, api, re.compile(r"[A-Z]{1,4}[0-9]{4,8}-[A-Z0-9]{2,6}-[A-Z0-9]{2,6}"), 75
        )
        suffix = text(
            image,
            bottom,
            api,
            re.compile(r"[A-Z0-9]+(?:_[A-Z0-9]+){1,5}-[A-Z]{2}-[A-Z]{1,3}-[0-9]{4,7}"),
            35,
            underline=True,
        )
        if prefix and suffix:
            return prefix + "-" + suffix, "components"


def _archive_number(image, box, engine):
    """Slash-delimited references are easy to mistake for dates or scale ratios.

    Require agreement on the whole reference including every separator.
    The caller checks the headings in both cells before using this result.
    """
    reads = list(passes(image, box, engine))
    if (
        len(reads) >= 3
        and len({v for v, _ in reads}) == 1
        and max(q for _, q in reads) >= 77
        and min(q for _, q in reads) >= 55
        and _ARCHIVE.fullmatch(reads[0][0])
    ):
        return reads[0][0], "archive"


def _frames(image):
    seen = set()
    for narrow in (False, True):
        for box in frames(image, narrow=narrow):
            if box not in seen:
                seen.add(box)
                yield box


def inspect(image, engine, turn=0, *, allow_missing_issue=False):
    for n, (a, t, b, c, z) in enumerate(_frames(image)):
        if n >= 4:
            return
        number = rows(image, (a + 4, t + 4, b - 4, z - 4))
        rev = rows(image, (b + 4, t + 4, c - 4, z - 4))
        if (
            len(number) == 5
            and len(rev) == 3
            and text(image, rev[0], engine, re.compile(r"PROJECTREF[.]?NO[.]?"), 80)
        ):
            rev = rev[1:]
        if len(number) not in (2, 5) or len(rev) not in (1, 2):
            continue
        if not text(image, number[0], engine, _HEADING, 68) or not text(
            image, rev[0], engine, _ISSUE, 67
        ):
            continue
        reference = (
            code(image, number[1:], engine) if len(rev) == 2 or allow_missing_issue else None
        )
        if not reference and len(number) == 2:
            reference = _archive_number(image, number[1], engine)
        if not reference or not drawing_identifier(reference[0]):
            continue
        issue = text(image, rev[1], engine, _SHORT, 65) if len(rev) == 2 else None
        if issue or reference[1] == "archive" or allow_missing_issue:
            return {
                "drawing_id": reference[0],
                "revision": issue,
                "method": "ocr",
                "format": reference[1],
                "bbox": page_box(image.size, (a, t, b, z), turn),
                "revision_bbox": page_box(image.size, (b, rev[0][1], c, z), turn),
                "rotate_ccw": turn,
            }
