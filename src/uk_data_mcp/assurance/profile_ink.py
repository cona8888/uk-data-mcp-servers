"""Read small outlined road-section labels from printed ink at two scales.

Some exports mix outlined text, searchable but invisible annotations and
ordinary text objects in the same view. Only the latter and corroborated
reads of the rendered view may provide text, boxes or units.
"""

from __future__ import annotations

import math
import re
from dataclasses import replace
from statistics import median

from . import road_profiles as profiles

_ROW = re.compile(
    r"\b(?:HS|CR|CARRIAGEWAY|HATCHING|TAPER|(?:0|[1-9]\d?)\.\d{1,3}m)\b",
    re.I,
)


def areas(text, raw, hidden, bounds, rotation, transform):
    """Choose small bands for OCR. Discard all unpainted text and glyph boxes."""
    import pypdfium2 as pdf

    if len(re.findall(r"\bCARRIAGEWAY\b", raw, re.I)) < 2:
        return []
    if len(re.findall(r"\bHS\b", raw, re.I)) < 2:
        return []
    hidden = set(hidden)
    anchors = []
    for i, m in enumerate(_ROW.finditer(raw)):
        if i > 200:
            return []
        # A single painted abbreviation in a mixed line is suppressed
        # by the layout reader too. Recover it only from visible ink.
        if m[0].upper() not in {"HS", "CR", "TAPER"} and any(
            j not in hidden for j in range(*m.span())
        ):
            continue
        angle = pdf.raw.FPDFText_GetCharAngle(text, m.start())
        if not math.isfinite(angle) or abs(math.remainder(math.degrees(angle) + rotation, 360)) > 2:
            continue
        try:
            x, t, _, b = transform(text.get_charbox(m.start()), bounds, rotation)
            _, _, r, _ = transform(text.get_charbox(m.end() - 1), bounds, rotation)
        except pdf.PdfiumError:
            continue
        if 0 < x < r < 1000 and 10 < t < b < 980 and 2 < b - t < 10:
            anchors.append((x, r, (t + b) / 2, b - t, m[0].isalpha()))
    rows = []
    for point in sorted(anchors, key=lambda p: p[2]):
        if not rows or point[2] - rows[-1][0][2] > 0.5 * point[3]:
            rows.append([])
        rows[-1].append(point)
    bands = []
    for row in rows:
        x, r, cy, heights, letters = zip(*row)
        # Include a lone figure in a short local stack, e.g. a hatching
        # caption with the value underneath.
        if (
            len(row) < 2
            and not any(letters)
            and not any(
                other[-1]
                and 0.8 < (cy[0] - other[2]) / heights[0] < 2.4
                and abs(x[0] + r[0] - other[0] - other[1]) < 2 * heights[0]
                for other in anchors
            )
        ):
            continue
        y = round(median(cy))
        pad = min(14, max(7, round(1.65 * median(heights))))
        # The crop extends beyond the matched index entries. Include
        # adjacent units and qualifiers even if missing from the index.
        left = max(0, math.floor((min(x) - 34) / 20) * 20)
        right = min(1000, math.ceil((max(r) + 34) / 20) * 20)
        if 70 < right - left < 830:
            bands.append((left, max(0, y - pad), right, min(1000, y + pad)))
    return list(dict.fromkeys(bands)) if 0 < len(bands) <= 18 else []


def _isolate(img):
    """Remove arrowheads and adjacent lines outside two clear horizontal gaps."""
    import numpy as np
    from PIL import Image

    grey = np.array(img)
    dark = grey < 150
    counts = dark.sum(axis=1)
    h, w = grey.shape
    if h < 18 or w < 18:
        return
    mid = h // 2
    top = counts[h // 5 : mid - h // 14]
    bottom = counts[mid + h // 14 : -h // 5]
    a = int(top.argmin()) + h // 5
    b = int(bottom.argmin()) + mid + h // 14
    if max(counts[a], counts[b]) > w * 0.065:
        return
    if not 0.14 < (b - a) / h < 0.63 or max(counts[a:b]) > 0.54 * w:
        return
    # Remove only leaders which cross the entire band. An upright
    # stroke inside the text might be a digit or a unit.
    grey[:, dark.all(axis=0)] = 255
    grey[:a] = 255
    grey[b:] = 255
    return Image.fromarray(grey)


def _near(a, b):
    h = min(a.height, b.height)
    return abs(a.cx - b.cx) < h * 0.65 and abs(a.cy - b.cy) < h * 0.58


def _single(img, rect, w):
    """A clean gap on each side prevents cutting a number or a suffix."""
    import numpy as np
    from PIL import Image

    x, _, r, _ = rect
    scale = img.width / (r - x)
    lo, hi = int((w.left - x) * scale), math.ceil((w.right - x) * scale)
    if not 2 <= lo < hi < img.width - 2:
        return
    start = max(0, lo - 18)
    grey = np.array(img.crop((start, 0, min(hi + 18, img.width), img.height)))
    ink = (grey < 140).any(axis=0)
    a = np.flatnonzero(~ink[: lo - start + 1])
    b = np.flatnonzero(~ink[hi - start :]) + hi - start
    if not len(a) or not len(b):
        return
    if lo - start - a[-1] > 12 or b[0] + start - hi > 12:
        return
    patch = grey[:, a[-1] : b[0]]
    ys = np.flatnonzero((patch < 140).any(axis=1))
    if len(ys) < 8:
        return
    symbol = Image.fromarray(patch[ys[0] : ys[-1] + 1])
    result = Image.new("L", (symbol.width + 38, symbol.height + 28), 255)
    result.paste(symbol, (19, 14))
    return result


def _isolated(api, img, rect, word):
    from .recognition import tess_words

    chip = _single(img, rect, word)
    if chip is None:
        return
    found = tess_words(api, chip, (0, 0, 1000, 1000), mode=7)
    if len(found) == 1 and found[0].text == word.text:
        return found[0].confidence


def _agree(first, second, confirm=None):
    """Require both reads to report the full token and the same position."""
    for w in first:
        if w.confidence is None or not _ROW.fullmatch(w.text):
            continue
        matches = [v for v in second if _near(v, w)]
        if (
            len(matches) != 1
            or matches[0].text != w.text
            or matches[0].confidence is None
            or sum(_near(v, w) for v in first) != 1
        ):
            continue
        other = matches[0]
        low, high = sorted((w.confidence, other.confidence))
        if profiles._METRIC.fullmatch(w.text) and confirm:
            if low < 45:
                continue
            third = confirm(w)
            if third is None or third < 62:
                continue
            low, high = sorted((low, high, third))[-2:]
        if low >= 62 and high >= 80 and low + high >= 151:
            yield replace(min((w, other), key=lambda v: v.height), confidence=low)


def _merge(words, readings):
    extra = []
    veto = []
    for first, second, confirmed in readings:
        for v in confirmed:
            if any(_near(w, v) for w in [*words, *extra]):
                continue
            if profiles._METRIC.fullmatch(v.text) and any(
                not profiles._clear(v, [w for w in row if not _near(w, v)])
                for row in (first, second)
            ):
                continue
            extra.append(v)
        for w in [*first, *second]:
            if profiles._QUALIFIER.search(w.text) and not any(_near(w, v) for v in words):
                veto.append(w)
    return [*words, *extra, *veto]


def read(source, api, words, bands):
    from .recognition import region, tess_words

    readings = []
    for rect in bands:
        pair = []
        for edge in (7450, 8850):
            img = _isolate(region(source, rect, edge))
            if img is None:
                break
            row = tess_words(api, img, rect, mode=11)
            if not 1 <= len(row) <= 64:
                break
            pair.append((img, row))
        if len(pair) == 2:
            (one, first), (_, second) = pair
            confirmed = list(
                _agree(first, second, lambda w, img=one, box=rect: _isolated(api, img, box, w))
            )
            # Weak segmentations merit a fresh pair at different resolutions
            # only if the initial two reads already agree on the full token.
            # Never use a majority to erase a competing digit or a qualifier.
            weak = [
                w
                for w in first
                if profiles._METRIC.fullmatch(w.text)
                and not any(_near(v, w) for v in confirmed)
                and sum(_near(w, v) for v in first) == 1
                and [v.text for v in second if _near(w, v)] == [w.text]
            ]
            if 1 <= len(weak) <= 4:
                retry = []
                for edge in (8100, 7100):
                    img = _isolate(region(source, rect, edge))
                    if img is None:
                        break
                    row = tess_words(api, img, rect, mode=11)
                    if not 1 <= len(row) <= 64:
                        break
                    retry.append((img, row))
                if len(retry) == 2:
                    (image, a), (_, b) = retry
                    for w in _agree(a, b, lambda v, im=image, box=rect: _isolated(api, im, box, v)):
                        if any(w.text == v.text and _near(w, v) for v in weak) and all(
                            profiles._clear(w, [v for v in row if not _near(v, w)])
                            for row in (a, b)
                        ):
                            confirmed.append(w)
            readings.append((first, second, confirmed))
    for item in profiles.read(_merge(words, readings)):
        if item["method"] == "ocr":
            yield item
