"""Conservative handling of a typical section plotted twice at identical positions."""

from __future__ import annotations

import ctypes
import math
from collections import defaultdict
from contextlib import closing
from dataclasses import replace

from .assurance.recognition import transform
from .assurance.title_block import Word, join


def _identical_ink(page):
    """Count *objects*, independent of the reading order in the content stream.

    Every paired character must have two physical, upright, opaque text
    objects with the same font, paint, character, angle and both glyph boxes.
    Two different numbers or a shifted copy must remain suspect.
    """
    import pypdfium2 as pdf

    bounds, rotation = page.get_bbox(), page.get_rotation()
    positions = defaultdict(list)
    with closing(page.get_textpage()) as text:
        count = text.count_chars()
        if not 0 < count <= 16000:
            return {}
        rgba = [ctypes.c_uint() for _ in range(4)]
        for i in range(count):
            c = chr(pdf.raw.FPDFText_GetUnicode(text, i))
            if c.isspace():
                continue
            box = text.get_charbox(i, loose=True)
            x, y, r, b = transform(box, bounds, rotation)
            slot = positions[(x, y, r, b)]
            obj = pdf.raw.FPDFText_GetTextObject(text, i)
            angle = math.degrees(pdf.raw.FPDFText_GetCharAngle(text, i)) + rotation
            if (
                not obj
                or not c.isprintable()
                or not math.isfinite(angle)
                or abs(math.remainder(angle, 360)) > 0.05
                or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) != 0
                or not pdf.raw.FPDFText_GetFillColor(text, i, *rgba)
                or rgba[3].value != 255
                or max(v.value for v in rgba[:3]) > 180
                or not (font := pdf.raw.FPDFTextObj_GetFont(obj))
            ):
                slot.append(None)
                continue
            slot.append(
                (
                    ctypes.cast(obj, ctypes.c_void_p).value,
                    c,
                    angle,
                    ctypes.cast(font, ctypes.c_void_p).value,
                    tuple(v.value for v in rgba),
                    box,
                    text.get_charbox(i),
                )
            )
    return {
        Word(pair[0][1] + " " + pair[0][1], *box): Word(pair[0][1], *box)
        for box, pair in positions.items()
        if len(pair) == 2 and all(pair) and pair[0][0] != pair[1][0] and pair[0][1:] == pair[1][1:]
    }


def normalise(layer, pairs):
    """Remove a suspect only if the entire original word has been reproduced."""
    if layer.orientation or layer.hidden or not 80 <= len(pairs) <= 4000:
        return
    words = layer.words[0]
    # The second pass can only explain overlaps actually present in this layer.
    by_line = defaultdict(list)
    for s in layer.suspects:
        if s in pairs:
            by_line[int(s.cy)].append(s)
    clean = []
    seen = set()
    for w in words:
        if w.text[::2] != w.text[1::2]:
            clean.append(w)
            continue
        marks = sorted(
            (
                s
                for key in range(int(w.top), int(w.bottom) + 1)
                for s in by_line.get(key, ())
                if w.left <= s.left < s.right <= w.right and w.top <= s.top < s.bottom <= w.bottom
            ),
            key=lambda s: s.left,
        )
        if len(marks) * 2 != len(w.text) or any(m in seen for m in marks):
            clean.append(w)
            continue
        glyphs = [pairs[s] for s in marks]
        if join(glyphs, "") != replace(w, text=w.text[::2]) or any(
            a.right - b.left > 0.25 * min(a.right - a.left, b.right - b.left)
            for a, b in zip(glyphs, glyphs[1:])
        ):
            clean.append(w)
            continue
        seen.update(marks)
        clean.append(join(glyphs, ""))
    if len(seen) < 80:
        return
    return replace(
        layer,
        words={**layer.words, 0: clean},
        suspects=[w for w in layer.suspects if w not in seen],
    )
