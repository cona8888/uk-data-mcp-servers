"""Small runs of outlined lettering on sheets too complex to rasterise.

Only look at a bounded tail of direct page objects. Search text supplies
windows, never values. Trace opaque, unclipped filled paths in those windows
without rendering any page, form, image or font. Two OCR scales must agree.
These are partial review leads, including a warning about possible overlays.
"""

from __future__ import annotations

import ctypes as ct
import math
import re
from collections import defaultdict
from contextlib import closing
from ctypes import byref

from . import dimensions as dim
from .title_block import Word, hit, join


def _windows(page, bounds, raw):
    from .recognition import MAX_GLYPHS, transform

    count = raw.FPDFPage_CountObjects(page)
    if not 1000 <= count <= 500000:
        return {}, []
    with closing(page.get_textpage()) as text:
        if not 1 <= text.count_chars() <= MAX_GLYPHS:
            return {}, []
        strings = defaultdict(list)
        for i in range(text.count_chars()):
            obj = raw.FPDFText_GetTextObject(text, i)
            if obj and raw.FPDFTextObj_GetTextRenderMode(obj) == 3:
                code = raw.FPDFText_GetUnicode(text, i)
                strings[ct.cast(obj, ct.c_void_p).value].append(chr(code))
    terms = {}
    for key, chars in strings.items():
        name = " ".join("".join(chars).lower().split())
        if name == "headroom":
            terms[key] = "vertical"
        elif re.fullmatch(r"[\d.,]+m min(?:imum)?\.? (?:proposed )?headroom", name):
            terms[key] = "horizontal"
        elif name == "revision":
            terms[key] = "revision"
        elif name.startswith("project code"):
            terms[key] = "project"
        elif "height of" in name and "structure" in name.replace("stucture", "structure"):
            terms[key] = "height"
    if not terms or len(terms) > 25:
        return {}, []
    spots = defaultdict(list)
    objects = []
    coords = [ct.c_float() for _ in range(4)]
    for i in range(max(0, count - 12000), count):
        obj = raw.FPDFPage_GetObject(page, i)
        if not obj or not raw.FPDFPageObj_GetBounds(obj, *map(byref, coords)):
            return {}, []
        box = transform(tuple(v.value for v in coords), bounds, 0)
        if not all(math.isfinite(v) for v in box):
            return {}, []
        if raw.FPDFPageObj_GetType(obj) == 1 and raw.FPDFTextObj_GetTextRenderMode(obj) == 3:
            if term := terms.get(ct.cast(obj, ct.c_void_p).value):
                spots[term].append(box)
        else:
            objects.append((i, box))
    return spots, objects


def _paths(raw, obj, bounds, remaining, rotation=0):
    from .recognition import transform

    mode, stroke = ct.c_int(), ct.c_int()
    active = ct.c_int()
    matrix = raw.FS_MATRIX()
    colour = [ct.c_uint() for _ in range(4)]
    clip = raw.FPDFPageObj_GetClipPath(obj)
    if (
        raw.FPDFPageObj_GetType(obj) != 2
        or (clip and raw.FPDFClipPath_CountPaths(clip) > 0)
        or raw.FPDFPageObj_HasTransparency(obj)
        or not raw.FPDFPageObj_GetIsActive(obj, byref(active))
        or not active.value
        or not raw.FPDFPageObj_GetFillColor(obj, *map(byref, colour))
        or [v.value for v in colour] != [0, 0, 0, 255]
        or not raw.FPDFPath_GetDrawMode(obj, byref(mode), byref(stroke))
        or not mode.value
        or stroke.value
        or not raw.FPDFPageObj_GetMatrix(obj, byref(matrix))
    ):
        return
    n = raw.FPDFPath_CountSegments(obj)
    if not 3 <= n <= min(480, remaining[0]):
        return
    remaining[0] -= n
    a, b, c, d, e, f = (getattr(matrix, s) for s in "abcdef")
    polys = []
    curve = []
    x, y = ct.c_float(), ct.c_float()
    for i in range(n):
        step = raw.FPDFPath_GetPathSegment(obj, i)
        if not step or not raw.FPDFPathSegment_GetPoint(step, byref(x), byref(y)):
            return
        u = a * x.value + c * y.value + e
        v = b * x.value + d * y.value + f
        point = transform((u, v, u, v), bounds, rotation)[:2]
        kind = raw.FPDFPathSegment_GetType(step)
        if kind == 2 and not curve:
            polys.append([point])
        elif kind == 0 and polys and not curve:
            polys[-1].append(point)
        elif kind == 1 and polys:
            curve.append(point)
            if len(curve) == 3:
                between = list(zip(polys[-1][-1], *curve))
                for t in (0.2, 0.4, 0.6, 0.8, 1.0):
                    s = 1 - t
                    polys[-1].append(
                        tuple(
                            s**3 * j + 3 * s * s * t * k + 3 * s * t * t * third + t**3 * m
                            for j, k, third, m in between
                        )
                    )
                curve = []
        else:
            return
    if not curve and 1 <= len(polys) <= 8:
        # A fill-only subpath with fewer than three points encloses no area.
        # Some fonts put a move and a single line before the loops of an 8.
        return [poly for poly in polys if len(poly) >= 3]


def _clear_frame(raw, obj, window, bounds, budget, rotation=0):
    """An outer frame can surround a field without crossing or filling it."""
    from .recognition import transform

    if raw.FPDFPageObj_GetType(obj) != 2:
        return False
    n = raw.FPDFPath_CountSegments(obj)
    mode, stroke = ct.c_int(), ct.c_int()
    matrix = raw.FS_MATRIX()
    if (
        not 2 <= n <= min(100, budget[0])
        or not raw.FPDFPath_GetDrawMode(obj, byref(mode), byref(stroke))
        or not raw.FPDFPageObj_GetMatrix(obj, byref(matrix))
    ):
        return False
    budget[0] -= n
    a, b, c, d, e, f = (getattr(matrix, s) for s in "abcdef")
    pad = 0
    if stroke.value:
        width = ct.c_float()
        if not raw.FPDFPageObj_GetStrokeWidth(obj, byref(width)):
            return False
        pad = max(
            0.1,
            width.value
            * max(abs(a) + abs(c), abs(b) + abs(d))
            * 1000
            / min(bounds[2] - bounds[0], bounds[3] - bounds[1]),
        )
        if not pad < 2:
            return False
    polys = []
    x, y = ct.c_float(), ct.c_float()
    for i in range(n):
        step = raw.FPDFPath_GetPathSegment(obj, i)
        if not step or not raw.FPDFPathSegment_GetPoint(step, byref(x), byref(y)):
            return False
        u = a * x.value + c * y.value + e
        v = b * x.value + d * y.value + f
        kind = raw.FPDFPathSegment_GetType(step)
        if kind == 2:
            polys.append([])
        elif kind != 0 or not polys:
            return False
        polys[-1].append(transform((u, v, u, v), bounds, rotation)[:2])
    left_edge, t, r, z = window
    for poly in polys:
        inside = False
        for (x, y), (u, v) in zip(poly, poly[1:] + poly[:1]):
            if not (
                max(x, u) < left_edge - pad
                or min(x, u) > r + pad
                or max(y, v) < t - pad
                or min(y, v) > z + pad
            ):
                return False
            if (y > t) != (v > t) and left_edge < x + (u - x) * (t - y) / (v - y):
                inside = not inside
        if mode.value and inside:
            return False
    return True


def _trace(page, objects, window, budget, *, single=False):
    import pypdfium2.raw as raw
    from PIL import Image, ImageChops, ImageDraw, ImageOps

    bounds = page.get_bbox()
    rotation = page.get_rotation()
    left_edge, t, r, b = window
    if not (
        0 <= left_edge < r <= 1000
        and 0 <= t < b <= 1000
        and 2 < r - left_edge <= 162
        and 2 < b - t <= 72
    ):
        return
    letters = []
    for i, (x, y, u, v) in objects:
        if left_edge >= u or r <= x or t >= v or b <= y:
            continue
        if not (left_edge < x < u < r and t < y < v < b):
            if letters and not _clear_frame(
                raw, raw.FPDFPage_GetObject(page, i), window, bounds, budget, rotation
            ):
                return
            continue
        if not (0.03 < u - x <= 10 and 0.03 < v - y <= 13) or len(letters) >= 96:
            return
        paths = _paths(raw, raw.FPDFPage_GetObject(page, i), bounds, budget, rotation)
        if not paths:
            return
        letters.append(paths)
    if not (1 if single else 2) <= len(letters) <= 96:
        return
    sx = min(24, 2100 / (r - left_edge))
    sy = sx * page.get_height() / page.get_width()
    size = round((r - left_edge) * sx), round((b - t) * sy)
    if not 30 <= min(size) or max(size) > 2100 or math.prod(size) > 440000:
        return
    mask = Image.new("1", size)
    for letter in letters:
        ink = Image.new("1", size)
        for poly in letter:
            points = [((x - left_edge) * sx, (y - t) * sy) for x, y in poly]
            if not all(-1 <= x <= size[0] + 1 and -1 <= y <= size[1] + 1 for x, y in points):
                return
            hole = Image.new("1", size)
            ImageDraw.Draw(hole).polygon(points, fill=1)
            ink = ImageChops.logical_xor(ink, hole)
        mask = ImageChops.logical_or(mask, ink)
    if box := mask.getbbox():
        x, y, u, v = box
        return ImageOps.invert(mask.crop(box).convert("L")), (
            left_edge + x / sx,
            t + y / sy,
            left_edge + u / sx,
            t + v / sy,
        )


def _reads(crop, api, *, height=0, turn=False, block=False):
    from PIL import Image, ImageOps

    from .recognition import _turned_box, tess_words

    im, (x, t, r, b) = crop
    if turn:
        im = im.transpose(Image.Transpose.ROTATE_270)
        x, t, r, b = _turned_box((x, t, r, b), 90)
    for h, stretch in (
        (30, 1.16),
        (42, 1.06),
        (52, 1.24),
        (38, 1.38),
        (45, 1.0),
        (36, 1.05),
        (48, 1.1),
    ):
        if getattr(api, "stopped", False):
            break
        if height:
            h *= height
        w = round(im.width * h * stretch / im.height)
        if not 12 <= w <= 2400:
            continue
        dx, dy = (r - x) * 16 / w, (b - t) * 16 / h
        patch = ImageOps.expand(im.resize((w, h), Image.Resampling.LANCZOS), 16, 255)
        yield tess_words(api, patch, (x - dx, t - dy, r + dx, b + dy), 6 if turn or block else 7)


def _text(crop, api, pattern, minimum=70):
    agreed = []
    if crop:
        for words in _reads(crop, api):
            if not words:
                continue
            reading = join(words, "")
            if not re.fullmatch(pattern, reading.text) or reading.confidence < minimum:
                continue
            if agreed and agreed[0].text != reading.text:
                return
            agreed.append(reading)
            if len(agreed) >= 2 and max(v.confidence for v in agreed) >= 82:
                return min(agreed, key=lambda q: q.confidence)


def _title(spots, get, api):
    if len(spots["project"]) != 1 or len(spots["revision"]) != 1:
        return []
    x, t, r, b = spots["project"][0]
    left_edge, y, u, v = spots["revision"][0]
    h = v - y
    if not (
        720 < x < r < left_edge < u < 1000
        and 810 < t < y + h
        and abs(t - y) < 0.35 * h
        and 1.6 < h < 4
        and 29 * h < r - x < 52 * h
        and 3 * h < u - left_edge < 10 * h
        and 1.5 * h < left_edge - r < 12 * h
    ):
        return []
    label = _text(
        get((x - 0.5 * h, t - 0.68 * h, r + 2 * h, b + 0.22 * h)),
        api,
        r"ProjectCode-Location-Discipline-Volume-Type-UniqueNumber",
    )
    rev = _text(get((left_edge - 0.7 * h, y - 0.7 * h, u + 0.8 * h, v + 0.5 * h)), api, r"Revision")
    if not (label and rev):
        return []
    drawing = _text(
        get((x + 0.13 * h, v + 1.32 * h, left_edge - 2 * h, v + 5.2 * h)),
        api,
        r"\d{4,7}-[A-Z0-9]{2,4}-[A-Z]{1,3}-[A-Z0-9]{2,5}-[A-Z]{2}-[0-9]{5,7}",
    )
    if not drawing:
        return []
    answer = [hit("drawing_id", drawing, "Project code and drawing number (outlines)", "ocr")]
    if issue := _text(
        get((left_edge - 0.72 * h, v + 1.32 * h, u + 0.38 * h, v + 5.2 * h)), api, r"[A-Z][0-9]{2}"
    ):
        answer.append(hit("revision", issue, "Revision (outlines)", "ocr"))
    return answer


def _height(words):
    full = join(words) if words else None
    if not full or full.confidence < 65:
        return
    phrase = re.fullmatch(
        r"(?:approx(?:imate)?\.?|appoximate) height of (?:structure|stucture) "
        r"\(deck surface level\)( at midpoint)? above existing (road|ground)( level)?"
        r"\s*=\s*([1-9]\d?\.\d{1,2})m(?:, similar to existing)?",
        full.text,
        re.I,
    )
    if not phrase:
        return
    number = phrase[4]
    matches = [v for v in words if v.text.rstrip(",") == number + "m"]
    if len(matches) != 1 or matches[0].confidence < 83:
        return
    v = matches[0]
    fig = Word(number + "m", v.left, v.top, v.right, v.bottom, v.confidence)
    return dim._candidate(
        "height",
        "Approximate deck surface height"
        + (phrase[1] or "")
        + " above existing "
        + phrase[2]
        + (phrase[3] or ""),
        fig,
        number,
        "m",
        "value",
        "ocr",
        ref=full,
    )


def _agreed(items):
    seen = []
    for item in items:
        if not item:
            continue
        if seen:
            previous = seen[0]
            if (
                item["raw"] != previous["raw"]
                or item["label"] != previous["label"]
                or any(abs(x - y) > 2 for x, y in zip(item["bbox"], previous["bbox"]))
            ):
                return
            return min([previous, item], key=lambda q: q["confidence"])
        seen.append(item)


def _headroom(words, note):
    """Read the whole two-line caption. Reject unrelated or cropped terms."""
    words = sorted(words, key=lambda v: (v.cy, v.cx))
    if len(words) != 3 or any(v.confidence < 85 for v in words):
        return
    a, n = sorted(words[:2], key=lambda v: v.cx)
    last = words[2]
    h = n.height
    if not (
        a.text.upper() in {"MIN", "MIN.", "MINIMUM"}
        and last.text.upper() == "HEADROOM"
        and re.fullmatch(r"[1-9]\d{3,4}", n.text)
        and 0 < n.left - a.right < h
        and abs(a.cy - n.cy) < 0.28 * h
        and 0.77 * h < last.cy - n.cy < 2 * h
        and abs(join((a, n)).cx - last.cx) < h
    ):
        return
    return dim._candidate(
        "clearance",
        "Minimum headroom",
        n,
        n.text,
        "mm",
        "sheet_note",
        "ocr",
        note=note,
        ref=join(words),
    )


def _minimum(words):
    """The complete visible phrase must confirm the role, restriction and unit."""
    if len(words) not in {3, 4} or any(v.confidence is None or v.confidence < 80 for v in words):
        return
    words = sorted(words, key=lambda v: v.left)
    figure = words[0]
    h = figure.height
    if (
        not 1.8 < h < 7
        or any(abs(v.cy - figure.cy) > 0.3 * h or not 0.64 * h < v.height < 1.32 * h for v in words)
        or any(not 0 < b.left - a.right < h for a, b in zip(words, words[1:]))
    ):
        return
    phrase = join(words)
    match = re.fullmatch(
        r"([1-9]\d?\.\d{1,3})m MIN(?:IMUM)?\.? (PROPOSED )?HEADROOM", phrase.text, re.I
    )
    if not match:
        return
    return dim._candidate(
        "clearance",
        "Minimum proposed headroom" if match[2] else "Minimum headroom",
        figure,
        match[1],
        "m",
        "value",
        "ocr",
        ref=phrase,
    )


def _profile(spots, get, api):
    """Search runs on CAD profiles may extend well past the final outlined letter."""
    for x, t, r, b in spots.get("horizontal", ())[:6]:
        h = b - t
        if not (2.5 < h < 6 and 6 * h < r - x < 18 * h):
            continue
        # Retain padding on the numeric side. A nearby box border on the
        # right can prevent tracing. Never accept a clipped final word.
        for left, right in ((0.45, 0.48), (0.45, -0.4), (0.48, -0.88), (0.65, -0.97)):
            crop = get((x - left * h, t - 0.21 * h, r + right * h, b + 0.12 * h))
            if not crop:
                continue
            ink = crop[1]
            if ink[0] < x - 0.32 * h or ink[0] > x + 0.38 * h or ink[2] - ink[0] < 0.79 * (r - x):
                break
            item = _agreed(_minimum(words) for words in _reads(crop, api))
            if item:
                item["context"] = (
                    "Printed minimum in the profile. Check the proposed or existing condition, "
                    "road level and governing point on the original."
                )
                yield item
            break


def _read(spots, get, api, note):
    from .recognition import _turned_box

    yield from _profile(spots, get, api)

    if note and note["unit"] == "mm" and note["method"] == "layout":
        for x, t, r, b in spots["vertical"][:4]:
            h = r - x
            if 1.6 < h < 6 and 7 * h < b - t < 15 * h:
                if crop := get((x - 2 * h, t - h, r + 0.4 * h, b + h)):
                    value = _agreed(
                        _headroom(words, note) for words in _reads(crop, api, height=3, turn=True)
                    )
                    if value:
                        for key in ("bbox", "label_bbox"):
                            value[key] = _turned_box(value[key], 270)
                        yield value
    for x, t, r, b in spots["height"][:6]:
        h = b - t
        if not (2.5 < h < 6 and 12 * h < r - x < 34 * h):
            continue
        first = get((x - 0.42 * h, t - 0.51 * h, r + 0.7 * h, b + 0.28 * h))
        second = get((x - 0.42 * h, t + 1.36 * h, x + 32 * h, b + 2.2 * h))
        if first and second:
            if item := _agreed(
                _height(a + b) for a, b in zip(_reads(first, api), _reads(second, api))
            ):
                yield item


def inspect(page, title, note, engine):
    import pypdfium2.raw as raw

    if page.get_rotation() != 0 or not 0.52 < page.get_height() / page.get_width() < 1.3:
        return [], []
    spots, objects = _windows(page, page.get_bbox(), raw)
    if not spots or not objects:
        return [], []
    budget = [39000]

    def get(box):
        return _trace(page, objects, box, budget)

    api = engine()
    return (_title(spots, get, api) if title else []), list(_read(spots, get, api, note))
