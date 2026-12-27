"""Check small repeated arrowheads and figures on high-contrast archive copies."""

from __future__ import annotations

import re

from PIL import Image, ImageFilter, ImageOps

from .scan_chain import _NUM, _centred
from .title_block import Word, join


def _axes(ink):
    """Find witness lines flanked by matching short arrowheads on a shared row."""
    w, h = ink.size
    data = ink.tobytes()
    checked = 0
    previous = 0
    for y in range(44, h - 50):
        row = data[y * w : (y + 1) * w]
        if y - previous < 4 or row.count(255) < 36:
            continue
        short = [m.span() for m in re.finditer(b"\xff+", row) if 4 <= m.end() - m.start() <= 14]
        if not 4 <= len(short) <= 36:
            continue
        centres = []
        for (x, t), (a, b) in zip(short, short[1:]):
            if not 4 <= a - t <= 14 or abs(b - a - (t - x)) > 3:
                continue
            i = (a + t) // 2
            checked += 1
            if checked > 5000:
                return
            if not 40 < i < w - 40:
                continue
            lines = [
                c
                for c in range(i - 2, i + 3)
                if data[(y - 19) * w + c : (y + 4) * w + c : w].count(255) >= 12
            ]
            if lines:
                centres.append(lines[0])
        if len(centres) >= 3 and centres[-1] - centres[0] > 160:
            # Exterior witnesses have one arrow only. Reinstate those
            # tips when they match the shape of the interior pair.
            ends = set(centres)
            for a, b in short:
                if b - a < 6 or a < 64 or b > w - 64:
                    continue
                for lo, hi in ((a - 7, a - 1), (b + 1, b + 8)):
                    v = [
                        c
                        for c in range(lo, hi)
                        if data[(y - 19) * w + c : (y + 4) * w + c : w].count(255) >= 12
                    ]
                    if len(v) == 1 and all(abs(v[0] - old) > 12 for old in ends):
                        ends.add(v[0])
            if len(ends) > 25:
                continue
            previous = y
            yield y, sorted(ends)


def _value(image, api, crop, scale, stretch, radius):
    from .recognition import PAGE, tess_words

    part = image.crop(crop)
    enlarged = part.resize(
        (round(part.width * scale * stretch), round(part.height * scale)), Image.Resampling.BICUBIC
    ).filter(ImageFilter.GaussianBlur(radius))
    ws = tess_words(api, ImageOps.expand(enlarged, 11, 255), PAGE, 7)
    if len(ws) == 1 and _NUM.fullmatch(ws[0].text):
        return ws[0]


def _read(image, api, box, disputes):
    from ..bridge_check.linework import page_box, punctuation

    x, y, r, b = box
    if not 7 <= b - y <= 11 or r - x < 16:
        return
    tight = (x - 4, y - 4, r + 4, b + 4)
    across = (x + r) // 2
    mid = (y + b + 1) // 2
    wide = (across - 31, mid - 8, across + 31, mid + 8)
    if x - 3 < wide[0] or r + 3 > wide[2]:
        return
    reads = [_value(image, api, wide, 2.35, 1, 1.1)]
    reads.extend(
        _value(image, api, tight, *v) for v in ((2.35, 1, 1.1), (3.0, 1.05, 1.23), (3.75, 1.1, 1.5))
    )
    if not all(reads):
        return
    if len({w.text for w in reads}) != 1:
        other = next((w for w in reads[1:] if w.text != reads[0].text and w.confidence >= 80), None)
        if reads[0].confidence >= 80 and other:
            disputes.append(
                dict(
                    method="ocr",
                    bbox=page_box(image.size, box),
                    rotate_ccw=0,
                    wide_read=reads[0].text,
                    isolated_read=other.text,
                    review_required=True,
                )
            )
        return
    if (
        min(w.confidence for w in reads) < 72
        or max(w.confidence for w in reads) < 86
        or not punctuation(image, box, reads[0].text)
    ):
        return
    return Word(reads[0].text, *page_box(image.size, box), min(w.confidence for w in reads))


def _piers(image, api, centres, y):
    from .recognition import tess_words

    if not (
        140 < y
        and 3 <= len(centres) <= 9
        and all(260 < b - a < 1220 for a, b in zip(centres, centres[1:]))
    ):
        return {}
    results = {}
    for x in centres:
        if x < 141 or x > image.width - 70:
            continue
        rect = (x - 140, y - 130, x + 65, y - 60)
        patch = image.crop(rect)
        words = tess_words(api, patch.resize((410, 140)), rect)
        found = [
            (int(b.text), join([a, b]))
            for a, b in zip(words, words[1:])
            if a.text.upper() == "PIER"
            and re.fullmatch(r"[1-9]\d?", b.text)
            and min(a.confidence, b.confidence) >= 87
            and abs(a.bottom - b.bottom) < 3
            and 0 < b.left - a.right < 11
            and abs((a.left + b.right) / 2 - x)
            < min(116, 0.16 * min(j - i for i, j in zip(centres, centres[1:])))
        ]
        if len(found) == 1:
            results[x] = found[0]
    return results


def read(image, api, note, candidate, disputes):
    from ..bridge_check.linework import ink, page_box

    mask = ink(image)
    budget = 22
    for y, centres in _axes(mask):
        candidates = []
        for a, b in zip(centres, centres[1:]):
            if not 100 <= b - a <= 1220:
                continue
            x = (a + b + 1) // 2
            box = _centred(mask, y, x, 41, small=True)
            if box and 7 <= box[3] - box[1] <= 10:
                candidates.append((a, b, box))
        if len(candidates) < 2:
            continue
        group = []
        for a, b, box in candidates:
            budget -= 1
            if budget < 0:
                return
            fig = _read(image, api, box, disputes)
            if fig:
                group.append((a, b, fig))
        if len(group) < 2:
            continue
        anchors = sorted({t for a, b, _ in group if b - a > 460 for t in (a, b)})
        piers = _piers(image, api, anchors, y)
        for a, b, fig in group:
            span = a in piers and b in piers and abs(piers[a][0] - piers[b][0]) == 1
            kind, label = (
                ("span", "Span between pier lines")
                if span
                else ("unassigned", "Printed chain dimension")
            )
            item = candidate(kind, label, fig, fig.text, "mm", "sheet_note", "ocr", note=note)
            if item:
                if span:
                    ref = join([piers[a][1], piers[b][1]])
                    item["label_bbox"] = page_box(
                        image.size, (ref.left, ref.top, ref.right, ref.bottom)
                    )
                item["line_bbox"] = page_box(image.size, (a, y - 3, b, y + 5))
                item["context"] = (
                    "Small scan text. Confirm the support or witness lines, work stage and need for site verification."
                )
                yield item
