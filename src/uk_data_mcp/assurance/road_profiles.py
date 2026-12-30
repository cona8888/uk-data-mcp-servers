"""Explicit metre callouts on road cross-sections.

Use the positions of captions to disambiguate road components. No size is
derived from spacing, scale, a sum, or a standard road cross-section.
"""

from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal

from . import dimensions as dim
from .title_block import join

_METRIC = re.compile(r"(?:0|[1-9]\d?)(?:\.\d{1,3})?[mM]")
_QUALIFIER = re.compile(
    r"\b(?:MIN\w*|MAX\w*|VAR\w*|ASSUM\w*|ONLY|NOT|APPROX\w*|EST\w*|ALT\w*|NOM\w*|"
    r"TYP\w*|OR|TO|TBC|LEVEL|AOD|DEPTH|HIGH|HEIGHT|FALL|RADIUS|M|MM|FT|CM)\b|"
    r"[+≈±<>≤≥~×=%]|^[-−–—*/]$",
    re.I,
)
_COMPONENT = {
    "CARRIAGEWAY": "Carriageway",
    "LANE": "Lane",
    "VERGE": "Verge",
    "FOOTWAY": "Footway",
    "CYCLEWAY": "Cycleway",
    "FOOTPATH": "Footpath",
    "F/WAY": "F/way",
    "H/S": "H/S",
    "MARGIN": "Margin",
    "HATCHING": "Hatching",
    "HARD STRIP": "Hard strip",
    "CENTRAL RESERVE": "Central reserve",
    "HATCHED CENTRAL RESERVE": "Hatched central reserve",
    "SHARED USE FOOT/CYCLEWAY": "Shared use foot/cycleway",
    "SHARED USE FOOTWAY/CYCLEWAY": "Shared use footway/cycleway",
    "PROPOSED SHARED USED FOOTWAY/CYCLEWAY": "Proposed shared footway/cycleway",
    "PROPOSED SHARED USE FOOTWAY/CYCLEWAY": "Proposed shared footway/cycleway",
}


def _entry(fig, ref, label, *support):
    title = f"{label} width"
    scores = [v.confidence for v in (fig, ref, *support) if v.confidence is not None]
    if scores:
        fig = replace(fig, confidence=min(scores))
    method = "ocr" if scores else "layout"
    item = dim._candidate("width", title, fig, fig.text[:-1], "m", "value", method, ref=ref)
    if item:
        item["context"] = (
            f"{title} on a section. Check the component, limits, qualifiers and drawing issue."
        )
        return item


def _clear(fig, nearby, label=None):
    h = fig.height
    if h <= 0:
        return False
    left = min(fig.left, label.left) if label else fig.left
    right = max(fig.right, label.right) if label else fig.right
    for w in nearby:
        if w == fig or w == label:
            continue
        dy = (w.cy - fig.cy) / h
        if not -1.5 < dy < 1.7 or w.right < left - h or w.left > right + h:
            continue
        if _QUALIFIER.search(w.text):
            return False
        if abs(dy) < 0.64 and re.search(r"[-−–—/]\s*$|^[-−–—/]\s*\d", w.text):
            return False
        if abs(dy) < 0.5 and w.left < fig.right and w.right > fig.left:
            return False
        if abs(dy) < 1.5 and abs(w.cx - fig.cx) < h and re.search(r"\d", w.text):
            return False
    return True


def _compact(fig, nearby):
    """A caption shares a baseline with the number or sits directly underneath."""
    h = fig.height
    for below in (False, True):
        row = sorted(
            (
                v
                for v in nearby
                if 0.77 < v.height / h < 1.3
                and (
                    0.78 < (v.cy - fig.cy) / h < 1.67
                    if below
                    else abs(v.cy - fig.cy) < 0.35 * h and v.left >= fig.right
                )
            ),
            key=lambda v: v.left,
        )
        for i, first in enumerate(row):
            if below:
                if first.left > fig.cx + h or first.left < fig.cx - 8 * h:
                    continue
            elif i or first.left - fig.right > 0.82 * h:
                break
            for j in range(i, min(len(row), i + 5)):
                w = row[j]
                if j > i and not -0.05 * h <= w.left - row[j - 1].right < 0.77 * h:
                    break
                phrase = join(row[i : j + 1])
                label = _COMPONENT.get(phrase.text.upper())
                if not label or (below and abs(phrase.cx - fig.cx) > 0.71 * h):
                    continue
                # A longer description can change what is being measured.
                # A neighbouring callout may start with a new value.
                if any(
                    v not in row[i : j + 1]
                    and abs(v.cy - phrase.cy) < 0.4 * h
                    and (
                        (-0.1 < (v.left - phrase.right) / h < 0.61)
                        or (below and -0.1 < (phrase.left - v.right) / h < 0.5)
                    )
                    and not _METRIC.fullmatch(v.text)
                    for v in nearby
                ):
                    continue
                if _clear(fig, nearby, phrase):
                    yield phrase, label


def _short_labels(words, sizes):
    pairs = []
    for fig in sizes:
        h = fig.height
        nearby = [v for v in words if abs(v.cy - fig.cy) < 2 * h and abs(v.cx - fig.cx) < 27 * h]
        choices = list(_compact(fig, nearby))
        if len(choices) == 1:
            pairs.append((fig, *choices[0]))
    if len({name for _, _, name in pairs}) < 2:
        return
    for fig, ref, label in pairs:
        if any(
            1.7 < abs(peer.cx - fig.cx) / fig.height < 96
            and abs(peer.cy - fig.cy) < 6 * fig.height
            and 0.77 < peer.height / fig.height < 1.3
            for peer, _, _ in pairs
        ):
            if item := _entry(fig, ref, label):
                yield item


def _strips(words, sizes):
    """Find a labelled carriageway flanked by two separate printed widths."""
    for caption in words:
        if caption.token != "CARRIAGEWAY":
            continue
        h = caption.height
        if h <= 0:
            continue
        aligned = [
            v
            for v in sizes
            if 6 < (caption.cy - v.cy) / h < 21
            and abs(v.cx - caption.cx) < h * 1.18
            and 0.72 < v.height / h < 1.43
        ]
        if len(aligned) != 1:
            continue
        fig = aligned[0]
        row = sorted(
            (
                v
                for v in sizes
                if abs(v.cy - fig.cy) < h * 0.51 and 0.8 < v.height / fig.height < 1.25
            ),
            key=lambda v: v.cx,
        )
        j = row.index(fig)
        if not j or j == len(row) - 1:
            continue
        left, right = row[j - 1], row[j + 1]
        if not (
            3.4 < (fig.cx - left.cx) / h < 19
            and 3.4 < (right.cx - fig.cx) / h < 19
            and abs(fig.cx - (right.cx + left.cx) * 0.5) < 1.17 * h
            and left.text == right.text
            and float(fig.text[:-1]) > float(left.text[:-1]) > 0
            and _clear(fig, words)
        ):
            continue
        yield left, fig, right, caption


def _section_key(words, ref, caption, token, tolerance=1):
    h = caption.height
    labels = [
        v
        for v in words
        if v.text.upper() == token
        and abs(v.cx - ref.cx) < h * tolerance
        and -0.5 < (caption.cy - v.cy) / h < 2.8
    ]
    if len(labels) == 1:
        return labels[0]


def _long_labels(words, sizes):
    """Widths in a dimension chain above two opposing carriageway captions."""
    sections = list(_strips(words, sizes))
    for left, fig, right, caption in sections:
        h = fig.height
        keys = [_section_key(words, w, caption, "HS") for w in (left, right)]
        adjacent = [
            (a, b, c, label)
            for a, b, c, label in sections
            if abs(b.cy - fig.cy) < 0.5 * h
            and abs(caption.cy - label.cy) < h
            and (1.2 < (a.cx - right.cx) / h < 20 or 1.2 < (left.cx - c.cx) / h < 20)
        ]
        if not all(keys) and len(adjacent) != 1:
            continue
        if item := _entry(fig, caption, "Carriageway", left, right):
            yield item
        for strip, key in zip((left, right), keys):
            if key and _clear(strip, words):
                if item := _entry(strip, key, "HS", fig, caption):
                    yield item
        if len(adjacent) != 1:
            continue
        other_left, other, other_right, opposite = adjacent[0]
        if other_left.cx < right.cx:
            continue
        # A leader or utility symbol sometimes obscures one outer label.
        # Retain the figure's position only when all three counterparts
        # are independently labelled in symmetric dimension chains.
        flanks = [
            (left, caption),
            (right, caption),
            (other_left, opposite),
            (other_right, opposite),
        ]
        labels = [_section_key(words, w, cap, "HS") for w, cap in flanks]
        if (
            sum(bool(v) for v in labels) == 3
            and (not labels[0] or not labels[-1])
            and left.text == other_left.text
            and fig.text == other.text
            and abs((right.cx - left.cx) - (other_right.cx - other_left.cx)) < h
            and all(_clear(w, words) for w, _ in flanks)
        ):
            strip, cap = flanks[0] if not labels[0] else flanks[-1]
            if item := _entry(
                strip,
                cap,
                "Outer section beside carriageway",
                fig,
                other,
                *[v for v in labels if v],
            ):
                yield item
        middle = [
            w for w in sizes if right.cx < w.cx < other_left.cx and abs(w.cy - right.cy) < h * 0.51
        ]
        if len(middle) != 1 or not _clear(middle[0], words):
            continue
        key = _section_key(words, middle[0], caption, "CR", 2.15)
        if not key and (
            all(
                _section_key(words, w, label, "HS")
                for w, label in (
                    (left, caption),
                    (right, caption),
                    (other_left, opposite),
                    (other_right, opposite),
                )
            )
            and abs(middle[0].cx - (right.cx + other_left.cx) / 2) < h
            and (
                item := _entry(
                    middle[0], join([caption, opposite]), "Between carriageways", fig, other
                )
            )
        ):
            yield item
        if key and (item := _entry(middle[0], key, "CR", fig, other)):
            yield item
        # An offset figure can sit outside a narrow interval. If only one
        # of the inner captions is missing, retain the literal dimension
        # without guessing the component abbreviation.
        inner = (right, other_left)
        outer = (left, other_right)
        if (
            key
            and all(
                _section_key(words, w, label, "HS") for w, label in zip(outer, (caption, opposite))
            )
            and sum(
                bool(_section_key(words, w, label, "HS"))
                for w, label in zip(inner, (caption, opposite))
            )
            == 1
        ):
            for w, label in zip(inner, (caption, opposite)):
                if (
                    not _section_key(words, w, label, "HS")
                    and _clear(w, words)
                    and (item := _entry(w, key, "Section beside CR", fig, other, label))
                ):
                    yield item


def _taper_sections(words, sizes):
    """Use the facing hard strips to distinguish two fixed widths from adjacent tapers."""
    labels = [v for v in words if v.token == "CARRIAGEWAY"]
    for a in labels:
        h = a.height
        opposing = [v for v in labels if 18 < (v.cx - a.cx) / h < 40 and abs(v.cy - a.cy) < h]
        if len(opposing) != 1:
            continue
        b = opposing[0]
        keys = sorted(
            (
                w
                for w in words
                if w.text.upper() == "HS"
                and 0.5 < (a.cy - w.cy) / h < 3
                and a.cx - 27 * h < w.cx < b.cx + 27 * h
            ),
            key=lambda v: v.cx,
        )
        if len(keys) != 4 or not keys[0].cx < a.cx < keys[1].cx < keys[2].cx < b.cx < keys[3].cx:
            continue
        if not all(
            any(
                w.token == "TAPER" and low < w.cx < high and abs(w.cy - keys[0].cy) < h
                for w in words
            )
            for low, high in ((keys[0].cx, a.cx), (b.cx, keys[-1].cx))
        ):
            continue
        mains = [
            [
                v
                for v in sizes
                if 7 < (cap.cy - v.cy) / h < 17
                and abs(v.cx - cap.cx) < 1.2 * h
                and _clear(v, words)
            ]
            for cap in (a, b)
        ]
        if any(len(items) != 1 for items in mains):
            continue
        left, right = (items[0] for items in mains)
        if abs(left.cy - right.cy) > h / 2 or left.text != right.text:
            continue
        centre = sorted(
            (v for v in sizes if left.cx < v.cx < right.cx and abs(v.cy - left.cy) < h / 2),
            key=lambda v: v.cx,
        )
        if not (
            len(centre) == 3
            and centre[0].text == centre[2].text
            and abs(centre[0].cx - keys[1].cx) < h
            and abs(centre[-1].cx - keys[-2].cx) < h
            and abs(centre[1].cx - (centre[0].cx + centre[2].cx) / 2) < h
            and all(_clear(w, words) for w in centre)
        ):
            continue
        cr = _section_key(words, centre[1], a, "CR")
        for fig, key, title in (
            (left, a, "Carriageway"),
            (right, b, "Carriageway"),
            (centre[0], keys[1], "HS"),
            (centre[2], keys[2], "HS"),
            (centre[1], cr or join([a, b]), "CR" if cr else "Between carriageways"),
        ):
            if item := _entry(fig, key, title, *keys):
                yield item
        for key in (keys[0], keys[3]):
            strip = [
                v for v in sizes if abs(v.cx - key.cx) < 1.6 * h and abs(v.cy - left.cy) < h / 2
            ]
            if len(strip) == 1 and strip[0].text == centre[0].text and _clear(strip[0], words):
                if item := _entry(strip[0], key, "HS", *keys):
                    yield item


def _connector(words, sizes):
    """A printed total above two sub-widths. The sum only checks the match."""
    for caption in words:
        if caption.token != "CARRIAGEWAY":
            continue
        h = caption.height
        centre = [
            v
            for v in sizes
            if 8 < (caption.cy - v.cy) / h < 23
            and abs(v.cx - caption.cx) < h
            and 0.75 < v.height / h < 1.32
        ]
        for fig in centre:
            if not _clear(fig, words):
                continue
            pair = [
                v
                for v in sizes
                if 1.5 < (v.cy - fig.cy) / h < 5
                and 1.5 < abs(v.cx - fig.cx) / h < 7
                and _clear(v, words)
            ]
            if len(pair) != 2:
                continue
            a, b = sorted(pair, key=lambda v: v.cx)
            if not (
                a.cx < fig.cx < b.cx
                and abs(a.cy - b.cy) < h * 0.45
                and abs((a.cx + b.cx) / 2 - fig.cx) < h
                and a.text == b.text
            ):
                continue
            hatch = [
                v
                for v in words
                if v.token == "HATCHING"
                and a.cy + 2 * h < v.cy < caption.cy
                and abs(v.cx - fig.cx) < h
            ]
            components = list(pair)
            if len(hatch) > 1:
                continue
            if hatch:
                additional = [
                    v
                    for v in sizes
                    if 0.7 < (v.cy - hatch[0].cy) / h < 2.1
                    and abs(v.cx - hatch[0].cx) < h
                    and _clear(v, words)
                ]
                if len(additional) != 1:
                    continue
                components.extend(additional)
            if sum(Decimal(v.text[:-1]) for v in components) != Decimal(fig.text[:-1]):
                continue
            if item := _entry(fig, caption, "Carriageway", *components):
                yield item
            if hatch and (item := _entry(components[-1], hatch[0], "Hatching", fig, caption)):
                yield item


def _reserve(words, sizes):
    """Two named carriageways and their reserve on a common dimension line."""
    lanes = [v for v in words if v.text.upper() == "CARRIAGEWAY"]
    for cr in words:
        if cr.text.upper() != "CR":
            continue
        h = cr.height
        pair = [
            v for v in lanes if -0.5 < (v.cy - cr.cy) / h < 2.7 and 6 < abs(v.cx - cr.cx) / h < 22
        ]
        if len(pair) != 2:
            continue
        left, right = sorted(pair, key=lambda w: w.cx)
        if not left.cx < cr.cx < right.cx or abs(left.cy - right.cy) > h:
            continue
        for mid in sizes:
            if not (7 < (cr.cy - mid.cy) / h < 15 and abs(mid.cx - cr.cx) < h):
                continue
            local = sorted(
                (
                    w
                    for w in sizes
                    if abs(w.cy - mid.cy) < 0.44 * h and left.cx - 3 * h < w.cx < right.cx + 3 * h
                ),
                key=lambda v: v.cx,
            )
            if not (
                len(local) == 3
                and local[1] == mid
                and local[0].text == local[2].text
                and abs(local[0].cx - left.cx) < 2.5 * h
                and abs(local[2].cx - right.cx) < 2.5 * h
                and all(_clear(w, words) for w in local)
            ):
                continue
            for v, label, name in zip(
                local, (left, cr, right), ("Carriageway", "CR", "Carriageway")
            ):
                if item := _entry(v, label, name, *local):
                    yield item


def read(words):
    if any(w.height <= 0 for w in words):
        return
    tokens = {v.token for v in words}
    if not tokens & {"SECTION", "SECTIONS"} or not tokens & {"CARRIAGEWAY", "LANE"}:
        return
    sizes = [w for w in words if 2 < w.height < 14 and _METRIC.fullmatch(w.text)]
    if not 2 <= len(sizes) <= 160:
        return
    yield from _short_labels(words, sizes)
    yield from _long_labels(words, sizes)
    if "TAPER" in tokens:
        yield from _taper_sections(words, sizes)
    yield from _connector(words, sizes)
    if "CR" in tokens:
        yield from _reserve(words, sizes)
