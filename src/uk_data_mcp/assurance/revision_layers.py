"""Resolve small, overprinted revision cells without rendering a restricted page.

A positioned text layer can include every prior revision. Accept one digit
only after checking the order and geometry of the masking path and the
replacement text. Any ambiguous overlap leaves the issue for manual review.
"""

from __future__ import annotations

import ctypes as ct
import math
import re

from .title_block import Word, hit


def collision(words, glyphs):
    """A labelled cell with two characters occupying the same horizontal space."""
    heads = [w for w in words if w.token in {"REVISION", "REV"} and w.left > 687 and w.cy > 690]
    if not heads:
        return
    head = max(heads, key=lambda w: w.cy)
    if any(w != head and head.cy - w.cy < 5 * head.height for w in heads):
        return
    h = head.height
    values = [
        w
        for w in words
        if 1.2 * h < w.cy - head.cy < 3.75 * h
        and abs(w.cx - head.cx) < 2.75 * h
        and 0.85 * h < w.height < 2.65 * h
    ]
    if len(values) != 1 or not re.fullmatch(r"[A-Z0-9.]{2,12}", values[0].text):
        return
    value = values[0]
    chars = sorted(
        (
            g
            for g in glyphs
            if value.left <= g.cx <= value.right and value.top <= g.cy <= value.bottom
        ),
        key=lambda g: g.left,
    )
    if len(chars) != len(value.text) or not any(
        min(a.right, b.right) - b.left > 0.4 * min(a.right - a.left, b.right - b.left)
        and abs(a.cy - b.cy) < 0.3 * value.height
        for a, b in zip(chars, chars[1:])
    ):
        return
    return value


def _four(func, obj, typ=ct.c_uint):
    fields = [typ() for _ in range(4)]
    if not func(obj, *map(ct.byref, fields)):
        raise ValueError("Unreadable object")
    return tuple(v.value for v in fields)


def _bounds(raw, obj):
    rect = _four(raw.FPDFPageObj_GetBounds, obj, ct.c_float)
    if not all(map(math.isfinite, rect)):
        raise ValueError("Non-finite object bounds")
    return rect


def _opaque(raw, obj):
    on = ct.c_int()
    return (
        raw.FPDFPageObj_GetIsActive(obj, ct.byref(on))
        and on.value
        and not raw.FPDFPageObj_HasTransparency(obj)
    )


def _contains(outer, inner):
    x, y, r, b = outer
    a, c, d, e = inner
    return x < a < d < r and y < c < e < b


def _points(raw, segments):
    """Require closed straight polygons and verify all corners."""
    pts = []
    for i, seg in enumerate(segments):
        x, y = ct.c_float(), ct.c_float()
        if (
            not seg
            or raw.FPDFPathSegment_GetType(seg) != (2 if i == 0 else 0)
            or not raw.FPDFPathSegment_GetPoint(seg, ct.byref(x), ct.byref(y))
            or not math.isfinite(x.value)
            or not math.isfinite(y.value)
            or bool(raw.FPDFPathSegment_GetClose(seg)) != (i == len(segments) - 1)
        ):
            raise ValueError("Ambiguous polygon")
        pts.append((x.value, y.value))
    if pts[-1] != pts[0] or len(set(pts)) != len(pts) - 1:
        raise ValueError("Broken polygon")
    return pts[:-1]


def _rectangle(pts):
    x, y = zip(*pts, strict=True)
    if len(set(x)) != 2 or len(set(y)) != 2 or len(set(pts)) != 4:
        raise ValueError("Not a rectangle")
    if any(a != u and b != v for (a, b), (u, v) in zip(pts, pts[1:] + pts[:1])):
        raise ValueError("Self-intersecting mask")
    return min(x), min(y), max(x), max(y)


def _unclipped(raw, obj, box):
    clip = raw.FPDFPageObj_GetClipPath(obj)
    if not clip:
        return True
    count = raw.FPDFClipPath_CountPaths(clip)
    if not -1 <= count <= 4:
        return False
    for i in range(count):
        if raw.FPDFClipPath_CountPathSegments(clip, i) != 5:
            return False
        pts = _points(raw, [raw.FPDFClipPath_GetPathSegment(clip, i, j) for j in range(5)])
        if not _contains(_rectangle(pts), box):
            return False
    return True


def _axis(raw, obj):
    m = raw.FS_MATRIX()
    if not raw.FPDFPageObj_GetMatrix(obj, ct.byref(m)) or m.b or m.c or m.a <= 0 or m.d <= 0:
        raise ValueError("Uncertain transform")
    return m


def _mask(raw, obj, previous):
    """Verify actual coverage. A path's bounding box alone could hide a hole."""
    mode, stroke = ct.c_int(), ct.c_int()
    if (
        raw.FPDFPageObj_GetType(obj) != 2
        or not _opaque(raw, obj)
        or _four(raw.FPDFPageObj_GetFillColor, obj) != (255, 255, 255, 255)
        or not raw.FPDFPath_GetDrawMode(obj, ct.byref(mode), ct.byref(stroke))
        or mode.value not in (1, 2)
        or not _unclipped(raw, obj, previous)
    ):
        return False
    m = _axis(raw, obj)
    count = raw.FPDFPath_CountSegments(obj)
    if count not in (5, 8):
        return False
    segs = [raw.FPDFPath_GetPathSegment(obj, i) for i in range(count)]
    if count == 8:
        # CAD fills may use two triangles sharing one diagonal.
        first, second = _points(raw, segs[:4]), _points(raw, segs[4:])
        diagonal = set(first) & set(second)
        if len(diagonal) != 2:
            return False
        (a, b), (c, d) = diagonal
        if a == c or b == d or len(set(first + second)) != 4:
            return False
        pts = sorted(set(first + second))
        (x, y), (r, t) = pts[0], pts[-1]
        if {(x, t), (r, y)} != set(pts[1:3]):
            return False
    else:
        x, y, r, t = _rectangle(_points(raw, segs))
    return _contains((x * m.a + m.e, y * m.d + m.f, r * m.a + m.e, t * m.d + m.f), previous)


def _digit(raw, obj, text, previous):
    if not _opaque(raw, obj):
        return
    dx = dy = 0
    if raw.FPDFPageObj_GetType(obj) == 5:
        m = _axis(raw, obj)
        if (
            m.a != 1
            or m.d != 1
            or raw.FPDFFormObj_CountObjects(obj) != 2
            or not _unclipped(raw, obj, previous)
        ):
            return
        dx, dy = m.e, m.f
        target = tuple(n - v for n, v in zip(previous, (dx, dy, dx, dy), strict=True))
        if not _mask(raw, raw.FPDFFormObj_GetObject(obj, 0), target):
            return
        obj = raw.FPDFFormObj_GetObject(obj, 1)
    if (
        raw.FPDFPageObj_GetType(obj) != 1
        or raw.FPDFTextObj_GetTextRenderMode(obj) != 0
        or not _opaque(raw, obj)
        or _four(raw.FPDFPageObj_GetFillColor, obj) != (0, 0, 0, 255)
        or not _unclipped(raw, obj, _bounds(raw, obj))
    ):
        return
    _axis(raw, obj)
    buf = (ct.c_ushort * 2)()
    if raw.FPDFTextObj_GetText(obj, text, buf, 4) != 4 or buf[1] or not 48 <= buf[0] <= 57:
        return
    return chr(buf[0]), tuple(
        v + t for v, t in zip(_bounds(raw, obj), (dx, dy, dx, dy), strict=True)
    )


def _clear_of_annotations(page, value, bounds, raw):
    """Reject any annotation whose rectangle touches or approaches the issue."""
    from .recognition import transform

    count = raw.FPDFPage_GetAnnotCount(page)
    if not 0 <= count <= 100:
        return False
    for i in range(count):
        annot = raw.FPDFPage_GetAnnot(page, i)
        if not annot:
            return False
        try:
            rect = raw.FS_RECTF()
            if not raw.FPDFAnnot_GetRect(annot, ct.byref(rect)):
                return False
            box = (rect.left, rect.bottom, rect.right, rect.top)
            if not all(map(math.isfinite, box)):
                return False
            a, b, c, d = transform(box, bounds, 0)
            if not (
                max(a, c) < value.left - 5
                or min(a, c) > value.right + 5
                or max(b, d) < value.top - 5
                or min(b, d) > value.bottom + 5
            ):
                return False
        finally:
            raw.FPDFPage_CloseAnnot(annot)
    return True


def replacement(page, value):
    from contextlib import closing

    import pypdfium2.raw as raw

    from .recognition import transform

    n = raw.FPDFPage_CountObjects(page)
    if not 2 <= n <= 50000 or page.get_rotation():
        return
    bounds = page.get_bbox()
    if not _clear_of_annotations(page, value, bounds, raw):
        return
    # Work backwards only through a short correction overlay, stopping
    # at the first verified opaque mask hiding the interleaved run.
    objects = []
    with closing(page.get_textpage()) as text:
        for index in range(n - 1, max(-1, n - 257), -1):
            obj = raw.FPDFPage_GetObject(page, index)
            if not obj:
                return
            rect = _bounds(raw, obj)
            x, y, r, b = transform(rect, bounds, 0)
            if (
                x >= value.right + 1
                or r <= value.left - 1
                or y >= value.bottom + 1
                or b <= value.top - 1
            ):
                continue
            objects.append(obj)
            if len(objects) > 3:
                return
            if raw.FPDFPageObj_GetType(obj) != 2:
                continue
            if len(objects) not in (2, 3) or r - x > 42 or b - y > 30:
                return
            u, v, a, c = bounds
            original = (
                u + value.left * (a - u) / 1000,
                c - value.bottom * (c - v) / 1000,
                u + value.right * (a - u) / 1000,
                c - value.top * (c - v) / 1000,
            )
            if not _mask(raw, obj, original):
                return
            prev = original
            for change in reversed(objects[:-1]):
                if prev != original and raw.FPDFPageObj_GetType(change) != 5:
                    return
                result = _digit(raw, change, text, prev)
                if not result:
                    return
                digit, prev = result
                word = Word(digit, *transform(prev, bounds, 0))
                if (
                    not _contains(rect, prev)
                    or abs(word.cx - value.cx) > value.height * 0.55
                    or abs(word.cy - value.cy) > value.height * 0.45
                    or not 0.44 < word.height / value.height < 1.25
                ):
                    return
            return hit("revision", word, "Revision (overlaid title cell)", "layout")


def check(page, words, glyphs, hits, issues):
    if not any(h["key"] == "drawing_id" and h["method"] == "layout" for h in hits):
        return
    value = collision(words, glyphs)
    if not value:
        return
    issues.append("check_revision_layers")
    revisions = [h for h in hits if h["key"] == "revision"]
    hits[:] = [h for h in hits if h["key"] != "revision"]
    if any(
        not value.left - 1 <= (h["bbox"][0] + h["bbox"][2]) / 2 <= value.right + 1
        or not value.top - 1 <= (h["bbox"][1] + h["bbox"][3]) / 2 <= value.bottom + 1
        for h in revisions
    ):
        return
    try:
        if found := replacement(page, value):
            hits.append(found)
    except (AttributeError, ValueError, RuntimeError, OSError, TypeError, ArithmeticError):
        return
