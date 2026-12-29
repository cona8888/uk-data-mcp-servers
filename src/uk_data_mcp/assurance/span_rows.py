"""Check elevation dimensions against labelled supports or the span count."""

from __future__ import annotations

import re

from .dimensions import _candidate
from .title_block import join


def _aligned(rows, words, clear):
    """Read the interval *between* named centrelines, excluding end overhangs."""
    axes = []
    for row in rows:
        if len(row) > 4:
            continue
        m = re.fullmatch(
            r"CL(?:NORTH|SOUTH|EAST|WEST)?(ABUTMENT|PIER|BANKSEAT)", join(row, "").token
        )
        if not m:
            continue
        # Some fonts join the centreline symbol to the next word.
        a = row[0]
        axes.append((a.cx if a.token == "CL" else a.left + 0.2 * a.height, join(row), m[1]))
    if not 3 <= len(axes) <= 10:
        return
    axes.sort(key=lambda a: a[0])
    if axes[0][2] == "PIER" or axes[0][2] != axes[-1][2] or any(z[2] != "PIER" for z in axes[1:-1]):
        return
    x, title, _ = axes[0]
    h = title.height
    if max(z.cy for _, z, _ in axes) - min(z.cy for _, z, _ in axes) > h:
        return
    end = axes[-1][0]
    if (
        sum(
            w.token == "ELEVATION" and (x < w.cx < end) and 5 * h < w.cy - title.cy < 35 * h
            for w in words
        )
        != 1
    ):
        return
    spans = []
    for (x, first, _), (r, last, _) in zip(axes, axes[1:]):
        if r - x < 8 * h:
            return
        figures = [
            w
            for w in words
            if abs(2 * w.cx - x - r) < h
            and 0 < w.cy - min(first.cy, last.cy) < 2 * h
            and re.fullmatch(r"[1-9][0-9]{3,5}", w.text)
            and 0.6 * h < w.height < 1.4 * h
        ]
        if len(figures) != 1 or not clear(figures, words):
            return
        spans.append((figures[0], join([first, last])))
    if max(v.cy for v, _ in spans) - min(v.cy for v, _ in spans) < 0.33 * h:
        yield from spans


def _approximate(rows, words, clear):
    """Keep plan duplicates out. Do not force a span count from a conflicting title."""
    counts = {"SINGLE": 1, "ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4}
    titles = []
    captions = []
    for row in rows:
        if not 1 <= len(row) <= 11:
            continue
        text = join(row).text.upper()
        m = re.fullmatch(
            r"([1-4]|SINGLE|ONE|TWO|THREE|FOUR) SPAN (?:BRIDGE |COMPOSITE )?ON (?:HALF HEIGHT|BANK ?SEAT) ABUTMENTS?",
            text,
        )
        if m:
            titles.append((counts[m[1]] if m[1] in counts else int(m[1]), join(row)))
        if re.fullmatch(r"(?:[A-Z] )?ELEVATION", text):
            captions.append(join(row))
    if len(titles) != 1 or len(captions) != 1:
        return
    count, _ = titles[0]
    elevation = captions[0]
    options = []
    for w in words:
        h = w.height
        if not (
            2.5 < h < 12
            and re.fullmatch(r"[1-9]\d{3,5}", w.text)
            and 8 * h < elevation.cy - w.cy < 35 * h
        ):
            continue
        labels = [
            v
            for v in words
            if re.fullmatch(r"\(APPROX\.?\)", v.text, re.I)
            and abs(v.cx - w.cx) < 0.4 * h
            and 0.8 * h < v.cy - w.cy < 1.7 * h
        ]
        if len(labels) == 1 and clear([w, *labels], words):
            options.append((w, labels[0]))
    options.sort(key=lambda v: v[0].cx)
    if len(options) != count:
        return
    h = options[0][0].height
    if (
        max(w.cy for w, _ in options) - min(w.cy for w, _ in options) > 0.4 * h
        or abs(options[0][0].cx + options[-1][0].cx - 2 * elevation.cx) > 5 * h
        or any(b.cx - a.cx < 6 * h for (a, _), (b, _) in zip(options, options[1:]))
    ):
        return
    yield from options


def read(rows, words, note, clear):
    for finder, name in (
        (_aligned, "Span between support centrelines"),
        (_approximate, "Approximate span on elevation"),
    ):
        for fig, caption in finder(rows, words, clear):
            item = _candidate(
                "span", name, fig, fig.text, "mm", "sheet_note", "layout", note=note, ref=caption
            )
            if item:
                if finder is _approximate:
                    item["raw"] = join([fig, caption]).text
                yield {
                    **item,
                    "context": f"{name}. Verify the supports and the measurement direction on the original.",
                }
