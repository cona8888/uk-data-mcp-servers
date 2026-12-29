"""Check plotted title cells and overhead-line profile labels in CAD exports.

An unpainted search object is a hint about where to look. It cannot provide
a reading. Check the complete visible caption and number, and keep the
drawing, revision and pylon evidence independent. Never retain the X/Y data.
"""

from __future__ import annotations

import ctypes as ct
import math
import re
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from itertools import chain

from . import dimensions as dim
from . import outline_evidence as ink
from .title_block import Word, hit, join, revision

_NUMBER = re.compile(r"[A-Z0-9]{3,12}(?:-[A-Z0-9_]{1,17}){2,7}-[0-9]{4,7}")
_HEIGHT = re.compile(r"(?:ht=)?([1-9]\d{1,2}(?:\.\d{1,2})?)m", re.I)
_ISSUE = re.compile(r"[A-Z](?:\d{2})?")
_HEADINGS = {
    "drawing number": "number",
    "drawing no.": "number",
    "revision": "revision",
    "rev": "revision",
    "pylon height": "height",
    "pylon type": "type",
    "pylon position": "position",
}


def _hints(text, raw, locate=None):
    """Classify objects. Discard unprinted text before constructing a crop."""
    by_object = defaultdict(list)
    handles = {}
    for i in range(text.count_chars()):
        obj = raw.FPDFText_GetTextObject(text, i)
        if obj and raw.FPDFTextObj_GetTextRenderMode(obj) == 3:
            key = ct.cast(obj, ct.c_void_p).value
            by_object[key].append(chr(raw.FPDFText_GetUnicode(text, i)))
            if locate:
                handles[key] = obj
    tags = {}
    for key, letters in by_object.items():
        label = " ".join("".join(letters).split())
        if locate:
            locate(label, handles[key])
        if name := _HEADINGS.get(label.lower()):
            tags[key] = name
        elif _NUMBER.fullmatch(label):
            tags[key] = "serial"
        elif _ISSUE.fullmatch(label):
            tags[key] = "issue"
        elif _HEIGHT.fullmatch(label):
            tags[key] = "metres"
        elif re.fullmatch(r"[XY]=\d{4,8}(?:\.\d{1,4})?", label):
            tags[key] = label[0]
    return tags


def _scan(page, raw, tags):
    """Only inspect the start and end of the page for the labelled groups."""
    from .recognition import transform

    bounds = page.get_bbox()
    rotation = page.get_rotation()
    count = raw.FPDFPage_CountObjects(page)
    coords = [ct.c_float() for _ in range(4)]
    pointers = tuple(map(ct.byref, coords))
    first, last = min(512, count), max(512, count - 12000)
    types = defaultdict(list)
    painted = []
    early = []
    for i in chain(range(first), range(last, count)):
        obj = raw.FPDFPage_GetObject(page, i)
        if not obj or not raw.FPDFPageObj_GetBounds(obj, *pointers):
            return
        box = transform(tuple(v.value for v in coords), bounds, rotation)
        if not all(math.isfinite(v) for v in box):
            return
        if raw.FPDFPageObj_GetType(obj) == 1 and raw.FPDFTextObj_GetTextRenderMode(obj) == 3:
            tag = tags.get(ct.cast(obj, ct.c_void_p).value)
            x, t, u, b = box
            if not tag or not (1 < x < u < 999 and 1 < t < b < 999 and 1.5 < b - t < 14):
                continue
            if tag in {"number", "serial", "revision", "issue"} and (x < 725 or t < 820):
                continue
            word = Word(tag, *box)
            types[tag].append(word)
            if i < first:
                early.append(word)
        else:
            painted.append((i, box))
    # When a title heading is on the first plate, an intervening object
    # could cover it. Check intervening bounds before accepting its ink.
    if last > first and early:
        if count > 165000 or len(early) > 4 or types["height"]:
            return
        windows = [_box(w) for w in early]
        for i in range(first, last):
            obj = raw.FPDFPage_GetObject(page, i)
            if not obj or not raw.FPDFPageObj_GetBounds(obj, *pointers):
                return
            x, t, u, b = transform(tuple(v.value for v in coords), bounds, rotation)
            if not all(math.isfinite(v) for v in (x, t, u, b)):
                return
            if any(a < u and c > x and y < b and d > t for a, y, c, d in windows):
                return
    return types, painted


def _box(word):
    h = word.height
    return (
        word.left - 0.23 * h,
        word.top - 0.59 * h,
        word.right + 0.23 * h,
        word.bottom + 0.23 * h,
    )


def _agreed(crop, api, pattern, *, minimum=78):
    """Keep only a stable transcription at two scales within the same ink bounds."""
    if not crop:
        return
    values = []
    for words in ink._reads(crop, api):
        if not words:
            continue
        item = join(words, "")
        if item.confidence < minimum or not re.fullmatch(pattern, item.text):
            continue
        if values and item.text != values[0].text:
            return
        values.append(item)
        if len(values) >= 2 and max(w.confidence for w in values) >= 86:
            return min(values, key=lambda w: w.confidence)


def _characters(image):
    """Split only wholly separated ink islands. Touching digits stay unresolved."""
    from PIL import ImageOps

    ink_image = ImageOps.invert(image)
    start = None
    for i, dark in enumerate(ink_image.getprojection()[0] + [0]):
        if dark and start is None:
            start = i
        if not dark and start is not None:
            box = (start, 0, i, image.height)
            yield image.crop(box).crop(ink_image.crop(box).getbbox())
            start = None


def _zero(crop, reference, code, api):
    """Resolve O/0 only with a matching zero in the labelled numeric suffix."""
    from PIL import Image, ImageChops, ImageStat

    if not crop or not reference or code.confidence < 82:
        return
    image, box = crop
    glyphs = list(_characters(image))
    if len(glyphs) != 3 or not all(v.height > 0.8 * image.height >= 30 for v in glyphs):
        return
    first, zero, last = glyphs
    suffix = code.text.rsplit("-", 1)[-1]
    trailing = list(_characters(reference[0]))[-len(suffix) - 1 :]
    if not (
        suffix.isdigit()
        and "0" in suffix
        and len(trailing) == len(suffix) + 1
        and trailing[0].height < 0.25 * trailing[-1].height
        and 0.47 < zero.width / zero.height < 0.73
    ):
        return

    def matches(other):
        if (
            min(other.size) < 12
            or abs(other.width / other.height - zero.width / zero.height) > 0.04
        ):
            return False
        a, b = (v.resize((36, 56), Image.Resampling.LANCZOS) for v in (zero, other))
        return ImageStat.Stat(ImageChops.difference(a, b)).mean[0] < 15

    if any(matches(im) != (num == "0") for num, im in zip(suffix, trailing[1:])):
        return
    prefix = _agreed((first, box), api, r"[A-Z]", minimum=82)
    digit = _agreed((last, box), api, r"\d", minimum=85)
    if not prefix or not digit:
        return
    expected = prefix.text + "0" + digit.text
    whole = []
    for row in ink._reads(crop, api):
        if not row:
            continue
        v = join(row, "")
        if not re.fullmatch(r"[A-Z][0-9O][0-9]", v.text) or v.confidence < 50:
            continue
        if v.text not in (expected, prefix.text + "O" + digit.text):
            return
        whole.append(v)
    if len(whole) >= 2:
        conf = min(prefix.confidence, digit.confidence, code.confidence)
        return replace(whole[0], text=expected, confidence=conf)


def _title(spots, get, api, hits):
    """Require a single labelled number, with the current revision in its own cell."""
    if len(spots["number"]) != 1 or len(spots["serial"]) != 1:
        return []
    label, value = spots["number"][0], spots["serial"][0]
    if not (
        value.top > 895
        and 1.08 < value.height / label.height < 2.8
        and 0.55 * label.height < value.top - label.bottom < 4 * label.height
        and -label.height < value.left - label.left < 9 * label.height
        and label.right < value.right
        and 42 < value.right - value.left < 155
    ):
        return []
    if not _agreed(get(label), api, r"Drawing(?:Number|No\.)"):
        return []
    serial = get(value)
    code = _agreed(serial, api, _NUMBER)
    if not code or any(v["key"] == "drawing_id" for v in hits):
        return []
    output = [hit("drawing_id", code, "Drawing number (outlines)", "ocr")]
    if any(v["key"] == "revision" for v in hits) or len(spots["revision"]) != 1:
        return output
    rev = spots["revision"][0]
    aligned = [
        w
        for w in spots["issue"]
        if 0.9 * rev.height < w.height < 2.8 * rev.height
        and 0.5 * rev.height < w.top - rev.bottom < 4 * rev.height
        and abs(w.cx - rev.cx) < 6 * rev.height
        and (
            w.left > value.right
            and abs(w.cy - value.cy) < value.height / 2
            or w.bottom < label.top
            and w.left > value.cx
        )
    ]
    if len(aligned) != 1 or not _agreed(get(rev), api, r"Rev(?:ision)?"):
        return output
    crop = get(aligned[0], single=True)
    token = _agreed(crop, api, _ISSUE)
    if not token:
        token = _zero(crop, serial, code, api)
    if token and revision(token.text):
        output.append(hit("revision", token, "Revision (outlines)", "ocr"))
    return output


def _legend(spots, get, api):
    if not all(len(spots[k]) == 1 for k in ("type", "height", "position")):
        return
    kind, height, position = (spots[k][0] for k in ("type", "height", "position"))
    h = height.height
    if not (
        0.9 * h < height.cy - kind.cy < 2.6 * h
        and 1.25 * h < position.cy - height.cy < 5 * h
        and max(abs(w.left - height.left) for w in (kind, position)) < h
    ):
        return
    if not _agreed(get(kind), api, r"Pylon[Tt]ype") or not _agreed(
        get(position), api, r"Pylon[Pp]osition"
    ):
        return
    return _agreed(get(height), api, r"Pylon[Hh]eight")


def _profiles(spots):
    """The example in the key is excluded. Keep profile labels above the key."""
    if not 2 <= len(spots["metres"]) <= 32 or len(spots["X"]) + len(spots["Y"]) > 120:
        return
    for fig in spots["metres"]:
        h = fig.height
        if not 1.9 < h < 5 or fig.bottom >= spots["type"][0].top - 8 * h:
            continue
        positions = []
        for tag, shift in (("X", 1.75), ("Y", 3.5)):
            near = [
                v
                for v in spots[tag]
                if abs(v.cx - fig.cx) < 0.72 * h
                and abs((v.cy - fig.cy) / h - shift) < 0.36
                and 0.78 < h / v.height < 1.28
            ]
            if len(near) != 1:
                break
            positions.append(near[0])
        if len(positions) == 2:
            yield fig, *positions


def _line(page, objects, budget, fig, api, corroborated=()):
    """Separate isolated descenders on the line above without clipping a digit."""
    h = fig.height
    window = (fig.left - 1.6 * h, fig.top - 0.59 * h, fig.right + 1.6 * h, fig.bottom + 0.19 * h)
    visible = []
    for i, box in objects:
        # A character wholly aligned with the type row can extend slightly
        # below its baseline. A cross-out or a stroke through the digit body
        # is still checked by _trace. Never edit individual strokes.
        if (
            fig.top - 2.6 * h < box[1] < fig.top - 1.38 * h
            and box[3] < fig.top - 0.2 * h
            and box[2] - box[0] < h
        ):
            continue
        visible.append((i, box))
    crop = ink._trace(page, visible, window, budget)
    if not crop:
        return
    value = _agreed(crop, api, _HEIGHT, minimum=83)
    if not value and len(corroborated) >= 2:
        # A close crop can make a decimal less distinct. Require two
        # independent block reads as well as two isolated reads.
        matched = []
        for words in ink._reads(crop, api):
            if not words:
                continue
            item = join(words, "")
            if item.confidence >= 72 and _HEIGHT.fullmatch(item.text):
                matched.append(item)
        readings = [*corroborated, *matched]
        if (
            len(matched) >= 2
            and max(v.confidence for v in matched) >= 80
            and len({v.text for v in readings}) == 1
        ):
            value = min(matched, key=lambda w: w.confidence)
    if value and 0.88 < (value.right - value.left) / (fig.right - fig.left) < 1.14:
        return value


def _heights(spots, trace, line, api, legend):
    for fig, x, y in _profiles(spots):
        h = fig.height
        box = (
            min(x.left, y.left, fig.left) - 2.8 * h,
            fig.top - 2.3 * h,
            max(x.right, y.right, fig.right) + 2.8 * h,
            y.bottom + 0.16 * h,
        )
        crop = trace(box)
        if not crop:
            # A neighbouring type label can intersect the top of the
            # window. Keep both coordinate lines complete on the retry.
            crop = trace((box[0], fig.top + 1.1 * h, *box[2:]))
            if not crop:
                continue
        # A metre annotation alone could be sag, section length or a level.
        # Verify both coordinate prefixes in visible ink on the next two lines.
        agreed = False
        support = []
        for seq, rows in enumerate(ink._reads(crop, api, height=5, block=True)):
            if all(
                any(
                    re.fullmatch(tag + r"=\d{4,8}(?:\.\d{1,4})?", w.text)
                    and w.confidence >= 75
                    and abs(w.cy - pos.cy) < 0.55 * h
                    and abs(w.cx - pos.cx) < 0.9 * h
                    for w in rows
                )
                for tag, pos in (("X", x), ("Y", y))
            ):
                agreed = True
                support.extend(
                    v
                    for v in rows
                    if _HEIGHT.fullmatch(v.text)
                    and v.confidence >= 80
                    and abs(v.cx - fig.cx) < 0.7 * h
                    and abs(v.cy - fig.cy) < 0.55 * h
                )
            if (agreed and (not support or len(support) >= 2)) or seq == 3:
                break
        if not agreed:
            continue
        value = line(fig, support)
        if value and any(v.text != value.text for v in support):
            continue
        if not value or abs(value.cx - fig.cx) > 0.7 * h or abs(value.cy - fig.cy) > 0.55 * h:
            continue
        if item := dim._candidate(
            "height",
            "Pylon height in profile",
            value,
            _HEIGHT.fullmatch(value.text)[1],
            "m",
            "value",
            "ocr",
            ref=legend,
        ):
            item["context"] = (
                "Pylon height from the profile key. Check the support and drawing revision."
            )
            yield item


def inspect(page, hits, engine, *, render=False, issues=None):
    import pypdfium2.raw as raw

    from .recognition import MAX_GLYPHS, _TimeLimit

    if not 1500 <= raw.FPDFPage_CountObjects(page) <= 400000:
        return [], []
    locate = None
    if render:
        from . import plotted_sections

        locate = plotted_sections.Locations(page, raw)
    with closing(page.get_textpage()) as text:
        if not 1 <= text.count_chars() <= MAX_GLYPHS:
            return [], []
        tags = _hints(text, raw, locate)
        if locate and locate.enabled():
            locate.vertical(text)
    kinds = set(tags.values())
    titles = {"number", "serial"} <= kinds and not any(h["key"] == "drawing_id" for h in hits)
    pylons = {"type", "height", "position", "metres", "X", "Y"} <= kinds
    sections = locate and locate.enabled()
    found = _scan(page, raw, tags) if titles or pylons else None
    if not (found or sections):
        return [], []
    spots, objects = found or ({}, [])
    budget = [39000]

    def trace(box, *, single=False):
        return ink._trace(page, objects, box, budget, single=single)

    def get(word, *, single=False):
        return trace(_box(word), single=single)

    api = engine()
    title = []
    sizes = []
    try:
        if found and titles:
            title = _title(spots, get, api, hits)
        if found and pylons and (legend := _legend(spots, get, api)):

            def read_line(fig, support):
                return _line(page, objects, budget, fig, api, support)

            sizes.extend(_heights(spots, trace, read_line, api, legend))
        elif sections:
            sizes.extend(plotted_sections.read(page, api, locate, issues))
    except _TimeLimit:
        # The caller reports the exhausted session. Preserve completed values only.
        pass
    return title, sizes
