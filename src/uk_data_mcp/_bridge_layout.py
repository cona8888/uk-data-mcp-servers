"""Read bounded, painted PDF glyphs for a separate check of the source drawing.

The caller supplies one open PDFium page inside the isolated page worker.
Everything is expressed in thousandths of the displayed page. A position
locates evidence. It never supplies a dimension.
"""

from __future__ import annotations

import ctypes
import math
from contextlib import closing
from dataclasses import dataclass, field

from .assurance import title_block as tb
from .assurance.recognition import MAX_GLYPHS, transform


def displayed(word, angle):
    """Return to the displayed page from the label's reading direction."""
    if angle == 270:
        return tb.Word(word.text, word.top, 1000 - word.right, word.bottom, 1000 - word.left)
    if angle == 90:
        return tb.Word(word.text, 1000 - word.bottom, word.left, 1000 - word.top, word.right)
    if angle == 180:
        return tb.Word(
            word.text, 1000 - word.right, 1000 - word.bottom, 1000 - word.left, 1000 - word.top
        )
    if angle:
        raise ValueError("Unsupported text angle")
    return word


def _overlaps(letters):
    """Two different values can sort together into a plausible longer number."""
    for line in tb.lines(letters):
        for a, b in zip(line, line[1:]):
            overlap = min(a.right, b.right) - b.left
            if overlap > 0.55 * min(a.right - a.left, b.right - b.left):
                yield tb.join([a, b])


@dataclass
class Layer:
    words: dict[int, list[tb.Word]]
    suspects: list[tb.Word]
    shaded: list[tb.Word] = field(default_factory=list)
    hidden: list[tb.Word] = field(default_factory=list)
    orientation: int = 0

    def translucent(self, part):
        return any(
            part.left <= w.cx <= part.right and part.top <= w.cy <= part.bottom for w in self.shaded
        )

    def clear(self, *parts):
        """Reject candidate text near lost glyphs, tilted labels and overprints."""
        for part in parts:
            if not (0 <= part.left < part.right <= 1000 and 0 <= part.top < part.bottom <= 1000):
                return False
            margin = min(3, min(part.height, part.right - part.left) * 0.5)
            for w in self.suspects:
                if (
                    w.right >= part.left - margin
                    and w.left <= part.right + margin
                    and w.bottom >= part.top - margin
                    and w.top <= part.bottom + margin
                ):
                    return False
        return True


def read(page, *, status_panel=False, tunnel_section=False):
    """Block hidden glyphs and limit work on maps and dense CAD sheets.

    The optional right-hand strip is for status checks only. Its results
    cannot support any inference about units or quantities elsewhere.
    """
    import pypdfium2 as pdf

    width, height = page.get_size()
    if not 0.3 < width / height < 4:
        return None
    # A separate inset map on a tunnel cross section can have more
    # rotated street labels than there are letters in the section.
    # Retain all those locations. Do not drop the map or its unit notes.
    if status_panel and tunnel_section:
        raise ValueError("A partial page cannot support dimensions")
    max_suspects, max_letters, max_words = (
        (14000, 32000, 5000) if tunnel_section else (5000, 16000, 3000)
    )
    bounds, rotation = page.get_bbox(), page.get_rotation()
    letters = {0: [], 90: [], 180: [], 270: []}
    suspects, shaded, hidden = [], [], []
    with closing(page.get_textpage()) as text:
        count = text.count_chars()
        if not 0 <= count <= (min(42000, MAX_GLYPHS) if tunnel_section else MAX_GLYPHS):
            return None
        colours = [ctypes.c_uint() for _ in range(4)]
        for i in range(count):
            char = chr(pdf.raw.FPDFText_GetUnicode(text, i))
            if char.isspace():
                continue
            obj = pdf.raw.FPDFText_GetTextObject(text, i)
            if not obj or (mode := pdf.raw.FPDFTextObj_GetTextRenderMode(obj)) not in (0, 2, 3):
                return None
            x, y, r, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
            angle = math.degrees(pdf.raw.FPDFText_GetCharAngle(text, i)) + rotation
            if not all(math.isfinite(v) for v in (x, y, r, b, angle)):
                return None
            word = tb.Word(char, x, y, r, b)
            if status_panel and (word.right < 710 or word.bottom < 210):
                continue
            turn = round(angle / 90) * 90 % 360
            if mode == 3:
                if not 0 < r - x < 80 or not 0 < b - y < 80:
                    return None
                # Never recover values from a hidden layer. Keep its
                # coordinates so nearby visible labels can be barred too.
                hidden.append(word)
                suspects.append(word)
            elif (
                abs(math.remainder(angle, 90)) > 2
                or not 0 < r - x < 80
                or not 0 < b - y < 80
                or not char.isprintable()
                or not pdf.raw.FPDFText_GetFillColor(text, i, *colours)
                or colours[3].value < 160
                or max(c.value for c in colours[:3]) > 180
                or (colours[3].value < 255 and max(c.value for c in colours[:3]) > 60)
            ):
                # Dropping a faint digit, a decimal, or a neighbouring sign
                # without recording its position could change the value.
                suspects.append(word)
            else:
                if colours[3].value < 255:
                    shaded.append(word)
                letters[turn].append(displayed(word, (-turn) % 360))
            if len(suspects) > max_suspects or sum(map(len, letters.values())) > max_letters:
                return None
    # A page can be stored or displayed sideways. Use an unambiguous
    # dominant text direction. A few vertical dimensions cannot rotate
    # an otherwise upright sheet.
    orientation = max(letters, key=lambda t: len(letters[t]))
    if len(letters[orientation]) < 0.85 * sum(map(len, letters.values())):
        orientation = 0
    if orientation:
        undo = (-orientation) % 360
        hidden = [displayed(w, undo) for w in hidden]
        shaded = [displayed(w, undo) for w in shaded]
        suspects = [displayed(w, undo) for w in suspects]
    words = {}
    for turn, glyphs in letters.items():
        relative = (turn - orientation) % 360
        if relative == 180:
            suspects.extend(displayed(w, relative) for w in glyphs)
            continue
        suspects.extend(displayed(w, relative) for w in _overlaps(glyphs))
        aspect = width / height if turn in (90, 270) else height / width
        words[relative] = tb.words_from_glyphs(glyphs, aspect)
    if len(suspects) > max_suspects or sum(map(len, words.values())) > max_words:
        return None
    return Layer(words, suspects, shaded, hidden, orientation)
