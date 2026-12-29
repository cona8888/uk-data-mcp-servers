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


def _by_number(rows, words, figures, clear):
    """Contiguous, printed 'SPAN n' captions with the value directly above each."""
    labels = []
    for row in rows:
        if len(row) != 2 or row[0].token != "SPAN" or not re.fullmatch(r"[1-9]\d?", row[1].text):
            continue
        caption = join(row)
        options = [
            v
            for v in figures
            if 0.72 < (caption.cy - v.cy) / v.height < 1.95
            and abs(caption.cx - v.cx) < 0.48 * v.height
            and 0.75 < caption.height / v.height < 1.35
        ]
        if len(options) == 1 and clear([options[0], *row], words):
            labels.append((int(row[1].text), options[0], caption))
    if not 2 <= len(labels) <= 24:
        return
    labels.sort(key=lambda entry: entry[1].cx)
    y = labels[0][1].cy
    h = labels[0][1].height
    if (
        [i for i, _, _ in labels] == list(range(1, len(labels) + 1))
        and all(abs(v.cy - y) < h * 0.41 for _, v, _ in labels)
        and all(b.cx - a.cx > h * 5 for (_, a, _), (_, b, _) in zip(labels, labels[1:]))
    ):
        for index, fig, caption in labels:
            yield fig, caption, "span", f"Span {index}"


def _by_count(rows, words, figures, note, clear):
    """Read the individual dimensions only if they add to the printed total."""
    from decimal import Decimal

    if note["unit"] != "mm":
        return
    for row in rows:
        if not 5 <= len(row) <= 16 or row[1].token != "SPAN":
            continue
        match = re.fullmatch(
            r"([2-9]) SPAN (?:CONTINUOUS |SIMPLY SUPPORTED )?(?:STEEL/CONCRETE |CONCRETE |STEEL )?"
            r"(?:COMPOSITE )?(?:DECK )?(?:BRIDGE|SUPERSTRUCTURE) [-–] "
            r"([1-9]\d{0,3}(?:\.\d{1,3})?)M \(BETWEEN (?:BEARING |SUPPORT )?CENTRE[- ]?LINES\)",
            join(row).text.upper(),
        )
        if not match:
            continue
        title = join(row)
        h = title.height
        near = [
            fig
            for fig in figures
            if 0.76 < (fig.cy - title.cy) / h < 2
            and 0.8 < fig.height / h < 1.25
            and abs(fig.cx - title.cx) < 54 * h
        ]
        near.sort(key=lambda fig: fig.cx)
        if (
            len(near) == int(match[1])
            and max(v.cy for v in near) - min(v.cy for v in near) < 0.42 * h
            and abs(near[0].cx + near[-1].cx - 2 * title.cx) < 5.0 * h
            and all(clear([v], words) for v in near)
            and sum(int(v.text) for v in near) == Decimal(match[2]) * 1000
        ):
            for fig in near:
                yield fig, title, "span", "Span within stated distance between centrelines"


def _axes(words):
    markers = [w for w in words if w.text in {"CL", "℄", "C"} and 2 <= w.height <= 18]
    if len(markers) > 80:
        return
    for w in markers:
        if w.text == "C":
            lower = [
                v
                for v in words
                if v.text == "L"
                and abs(w.cx - v.cx) < w.height * 0.45
                and 0.12 < (v.cy - w.cy) / w.height < 0.75
            ]
            if len(lower) != 1:
                continue
            w = join([w, lower[0]], "")
        direct = w.text == "℄"
        labels = [
            v
            for v in words
            if v.token in {"PIER", "ABUTMENT", "BEARINGS", "RETAINING", "BRIDGE"}
            and abs(v.cx - w.cx) < v.height * (1.52 if v.token == "BEARINGS" else 1.28)
            and -1.55 < (v.cy - w.cy) / v.height < 2.85
        ]
        if len(labels) != 1:
            continue
        ref = labels[0]
        if ref.token == "RETAINING" and not any(
            v.token == "WALL"
            and abs(v.cy - ref.cy) < 0.3 * ref.height
            and 0 < v.left - ref.right < ref.height
            for v in words
        ):
            continue
        if ref.token == "BRIDGE" and not direct:
            continue
        x = ref.cx if ref.token == "BEARINGS" else w.cx
        yield x, ref, w


def _by_axis(words, figures, clear):
    """Check alignment against explicitly named supports in each view."""
    axes = sorted(_axes(words), key=lambda a: a[0])
    if not 2 <= len(axes) <= 36:
        return
    supports = {"PIER", "ABUTMENT", "BRIDGE"}
    for fig in figures:
        h = fig.height
        adjacent = [
            (x, ref, w)
            for x, ref, w in axes
            if -0.4 < (fig.cy - ref.cy) / h < 2.6
            and 0.62 < ref.height / h < 1.53
            and 0.3 < (fig.cy - w.cy) / h < 3.25
        ]
        left = [axis for axis in adjacent if axis[0] < fig.cx]
        right = [axis for axis in adjacent if axis[0] > fig.cx]
        if not left or not right:
            continue
        x, a, first = left[-1]
        end, b, last = right[0]
        if (
            end - x < h * 7
            or abs(x + end - 2 * fig.cx) > 1.18 * h
            or abs(first.cy - last.cy) > 1.95 * h
            or not clear([fig], words)
        ):
            continue
        ref = join([first, a, b, last])
        roles = {a.token, b.token}
        if roles == {"RETAINING"}:
            yield fig, ref, "width", "Width between retaining wall centrelines"
        elif roles == {"BEARINGS"}:
            yield fig, ref, "span", "Span between bearing centrelines"
        elif roles <= supports and "BRIDGE" not in roles:
            yield fig, ref, "span", "Span between support centrelines"
        elif roles == {"BRIDGE", "PIER"} and sum(r.token == "PIER" for _, r, _ in adjacent) >= 3:
            yield fig, ref, "span", "Interval between pier and bridge centrelines"


def intervals(rows, words, note, clear):
    """Centrelines locate an annotation. They never supply its value."""
    figures = [
        v
        for v in words
        if 2.0 < v.height < 15
        and re.fullmatch(
            r"[1-9]\d{3,5}" if note["unit"] == "mm" else r"[1-9]\d{0,2}\.\d{3}", v.text
        )
    ]
    if not 1 <= len(figures) <= 300:
        return
    for sequence in (
        _by_number(rows, words, figures, clear),
        _by_count(rows, words, figures, note, clear),
        _by_axis(words, figures, clear),
    ):
        for fig, caption, kind, label in sequence:
            if item := _candidate(
                kind,
                label,
                fig,
                fig.text,
                note["unit"],
                "sheet_note",
                "layout",
                note=note,
                ref=caption,
            ):
                yield {
                    **item,
                    "context": f"{label}. Check the dimension line and the bearing or support being referenced.",
                }
