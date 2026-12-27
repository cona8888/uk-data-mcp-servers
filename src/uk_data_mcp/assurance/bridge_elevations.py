"""Printed distances on bridge elevations. Geometry supplies no numerical value."""

from __future__ import annotations

import re

from .bridge_sections import _clear
from .title_block import join

_METRES = re.compile(r"([1-9][0-9]{0,2}(?:\.[0-9]{1,3})?)m")
_SUPPORT = re.compile(r"PIER|ABUTMENT")
_END = {"NORTH", "SOUTH", "EAST", "WEST", "LEFT", "RIGHT", "START", "END"}


def _supports(words):
    for w in words:
        if w.height <= 0 or not _SUPPORT.fullmatch(w.text.upper()):
            continue
        h = w.height
        row = [
            v
            for v in words
            if v is not w and abs(w.cy - v.cy) < 0.18 * h and 0.75 < v.height / h < 1.3
        ]
        ids = [
            v for v in row if 0 <= v.left - w.right < 0.72 * h and re.fullmatch(r"[1-9]\d?", v.text)
        ]
        if len(ids) == 1:
            yield join([w, ids[0]]), int(ids[0].text) if w.token == "PIER" else None
        elif w.token == "ABUTMENT" and not ids:
            prefix = [v for v in row if 0 <= w.left - v.right < 0.72 * h and v.text.upper() in _END]
            if len(prefix) <= 1:
                yield join(prefix + [w]), None


def _span(supports, lo, hi, axis, h):
    """Require two adjacent labelled supports on the same elevation."""
    eligible = [
        (w, i)
        for w, i in supports
        if 2.5 * h < axis - w.cy < 29 * h and 0.60 < w.height / h < 1.8 and lo - h < w.cx < hi + h
    ]
    hits = []
    for left, i in eligible:
        if abs(left.cx - lo) > 0.48 * h:
            continue
        row = [(w, j) for w, j in eligible if abs(w.cy - left.cy) < 0.36 * h]
        if len(row) != 2:
            continue
        for right, j in row:
            if (
                right.cx <= left.cx
                or abs(right.cx - hi) > 0.48 * h
                or i is None
                and j is None
                or i is not None
                and j is not None
                and abs(i - j) != 1
            ):
                continue
            hits.append(join([left, right]))
    return hits[0] if len(hits) == 1 else None


def _navigation(words, fig):
    """The clearance caption can be split across two rows in a river span."""
    h = fig.height
    nearby = [
        v
        for v in words
        if v is not fig
        and 0 < v.left - fig.right < 6 * h
        and abs(v.cy - fig.cy) < 1.4 * h
        and 0.68 < v.height / h < 1.35
    ]
    if not 2 <= len(nearby) <= 4:
        return
    top = [w for w in nearby if w.text.upper() == "NAVIGATION"]
    if len(top) != 1:
        return
    rest = sorted([w for w in nearby if w is not top[0]], key=lambda w: w.left)
    if any(
        abs(a.cy - b.cy) > 0.1 * h or not -0.1 * h < b.left - a.right < 0.3 * h
        for a, b in zip(rest, rest[1:])
    ):
        return
    lower = join(rest, "")
    if (
        lower.text.upper() == "CLEARANCE"
        and abs(top[0].cx - lower.cx) < 0.65 * h
        and 0.77 * h < lower.cy - top[0].cy < 1.7 * h
        and top[0].cy < fig.cy < lower.cy
        and _clear(top[0], words)
        and _clear(lower, words)
    ):
        return join([top[0], lower])


def metric(words, arrows, candidate):
    """Follow a metric figure only where it belongs to one dimension line."""
    tokens = {w.token for w in words}
    if (
        not (
            tokens & {"BRIDGE", "VIADUCT", "FOOTBRIDGE", "OVERBRIDGE", "UNDERBRIDGE"}
            and "ELEVATION" in tokens
            and "PIER" in tokens
        )
        or len(arrows) > 300
    ):
        return
    figures = [w for w in words if _METRES.fullmatch(w.text) and 2 < w.height < 24]
    if not 1 <= len(figures) <= 150 or sum(w.token in {"PIER", "ABUTMENT"} for w in words) > 80:
        return
    supports = list(_supports(words))
    for fig in figures:
        h = fig.height
        if not _clear(fig, words):
            continue
        matches = []
        for vertical, (lo, hi, axis, gaps) in arrows:
            if vertical:
                if (
                    len(gaps) == 1
                    and abs(fig.cx - axis) < 0.11 * h
                    and abs(fig.cy - sum(gaps[0]) / 2) < 0.22 * h
                    and 0.75 * h < gaps[0][1] - gaps[0][0] < 1.8 * h
                ):
                    matches.append((True, lo, hi, axis))
            elif (
                not gaps
                and lo < fig.left < fig.right < hi
                and 0.32 * h < axis - fig.cy < 1.15 * h
                and abs(fig.cx - (lo + hi) / 2) < 0.36 * h
            ):
                matches.append((False, lo, hi, axis))
        if len(matches) != 1:
            continue
        vertical, lo, hi, axis = matches[0]
        ref = None
        if vertical:
            ref = _navigation(words, fig)
            if not ref:
                continue
            kind, label = "clearance", "Navigation clearance"
            context = "Vertical figure next to the navigation clearance label. Confirm the reference level and date."
        else:
            if any(
                v is not fig and abs(v.cy - fig.cy) < 0.65 * h and lo < v.cx < hi for v in words
            ):
                continue
            ref = _span(supports, lo, hi, axis, h)
            if ref:
                kind, label = "span", "Span between labelled supports"
                context = "Dimension endpoints align with the printed support names. Check the bearing lines and span basis."
            else:
                kind, label = "unassigned", "Horizontal dimension"
                context = "Printed above paired arrows. No span or clear width inferred."
        item = candidate(kind, label, fig, fig.text[:-1], "m", "value", "layout", ref=ref)
        if item:
            a, b = max(0, axis - 0.6), min(1000, axis + 0.6)
            item["line_bbox"] = [round(x) for x in ((a, lo, b, hi) if vertical else (lo, a, hi, b))]
            yield {**item, "context": context}
