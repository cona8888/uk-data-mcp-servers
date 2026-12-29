"""Check dimension chains against support letters, section headings and qualifiers."""

from __future__ import annotations

import re

from .title_block import bbox, join

_SECTION = re.compile(r"(?:SECTION ([1-9])-\1|(?:NORTH|SOUTH|EAST|WEST) ELEVATION)")
_MINIMUM = re.compile(r"([1-9]\d{1,3}) MIN\.? ((?:R\.?C\.? )?DECK SLAB|SURFACING)")


def _chains(figures, *, tolerance=1):
    horizontal = [
        item
        for item in figures
        if item["kind"] == "unassigned"
        and item.get("line_bbox")
        and re.fullmatch(r"[1-9]\d{3,5}", item["raw"])
        and item["line_bbox"][2] - item["line_bbox"][0] >= 18
        and abs(item["line_bbox"][1] - item["line_bbox"][3]) <= tolerance
    ]
    for first in horizontal:
        x, y, r, _ = first["line_bbox"]
        if any(
            abs(v["line_bbox"][2] - x) < 3 and abs(v["line_bbox"][1] - y) < 2 for v in horizontal
        ):
            continue
        chain = [first]
        while len(chain) < 12:
            next_items = [
                v
                for v in horizontal
                if abs(v["line_bbox"][0] - r) < 3 and abs(v["line_bbox"][1] - y) < 2
            ]
            if not next_items:
                break
            if len(next_items) > 1:
                chain = []
                break
            chain.extend(next_items)
            r = next_items[0]["line_bbox"][2]
        if 2 <= len(chain) <= 10:
            yield chain


def _letters(chain, words):
    start = chain[0]["line_bbox"]
    y = start[1]
    axes = [start[0]] + [v["line_bbox"][2] for v in chain]
    marks = []
    for x in axes:
        near = [
            w
            for w in words
            if re.fullmatch(r"[A-Z]", w.text)
            and abs(w.cx - x) < 2.5
            and 0.6 * w.height < y - w.cy < 1.9 * w.height
        ]
        if len(near) != 1:
            return
        marks.extend(near)
    if all(
        ord(b.text) == ord(a.text) + 1 and abs(a.cy - b.cy) < 3 for a, b in zip(marks, marks[1:])
    ):
        return marks


def _captions(rows):
    for row in rows:
        if len(row) == 2 and _SECTION.fullmatch(join(row).text.upper()):
            yield join(row)


def _assign_axes(chain, axes, caption):
    for item, lft, rgt in zip(chain, axes, axes[1:]):
        item.update(
            kind="span",
            label=f"Support axes {lft.text} to {rgt.text}",
            label_bbox=bbox(join([lft, rgt])),
            context=(
                f"Span on {caption.text.lower()}. Verify both support axes. "
                "Clear opening and effective span are unconfirmed."
            ),
        )


def _supports(words, chain, rows):
    """Require both a marker and its named support for widely spaced axes."""
    x, y, _, _ = chain[0]["line_bbox"]
    marks = []
    for i, edge in enumerate([x] + [v["line_bbox"][2] for v in chain]):
        letters = [
            w
            for w in words
            if re.fullmatch("[A-Z]", w.text)
            and abs(w.cx - edge) < 2.5
            and 2 < w.height < 14
            and 2 < (y - w.cy) / w.height < 7
        ]
        if len(letters) != 1:
            return
        mark = letters[0]
        names = [
            join(row)
            for row in rows
            if len(row) in (1, 2)
            and row[-1].token in {"ABUTMENT", "PYLON", "PIER"}
            and (len(row) == 1 or row[0].token in {"EAST", "WEST", "NORTH", "SOUTH"})
            and abs(join(row).cx - edge) < mark.height
            and 1 < (mark.cy - row[0].cy) / mark.height < 3
        ]
        if len(names) != 1 or (
            names[0].text.upper().endswith("ABUTMENT") != (i in (0, len(chain)))
        ):
            return
        if marks and (ord(mark.text) != ord(marks[-1].text) + 1 or abs(mark.cy - marks[0].cy) > 2):
            return
        marks.append(mark)
    return marks


def _above_deck(words, axes, y):
    marks = []
    for x in axes:
        possible = [
            w
            for w in words
            if re.fullmatch("G[1-9]", w.text)
            and abs(w.cx - x) <= 2
            and 3 < w.height < 15
            and 1.5 < (y - w.cy) / w.height < 5
        ]
        if len(possible) != 1:
            return
        marks.extend(possible)
    if all(
        abs(v.cy - marks[0].cy) < 2 and int(v.text[1]) == int(marks[0].text[1]) + i
        for i, v in enumerate(marks)
    ):
        return marks


def elevation(rows, words, figures, tokens, clear):
    """Use the printed axes and dimension endpoints, never the plotted scale."""
    if not ({"BRIDGE", "PLAN", "ELEVATION"} <= tokens and 1 <= len(figures) <= 80):
        return
    captions = [
        join(row)
        for row in rows
        if 1 <= len(row) <= 7
        and any(v.token == "ELEVATION" for v in row)
        and re.fullmatch(
            r"(?:ELEVATION [A-Z]|(?:PROPOSED |EXISTING )?BRIDGE - (?:SOUTHERN|NORTHERN|EASTERN|WESTERN) ELEVATION)",
            join(row).text.upper(),
        )
    ]
    if not captions:
        return
    eligible = []
    for v in figures:
        x, y, r, b = v["line_bbox"]
        if v["kind"] != "unassigned" or r - x < 35 or abs(y - b) > 2:
            continue
        if not re.fullmatch(r"[1-9]\d{3,5}", v["raw"]):
            continue
        values = [w for w in words if w.text == v["raw"] and bbox(w) == v["bbox"]]
        if len(values) != 1:
            continue
        fig = values[0]
        if (
            2 < fig.height < 13
            and abs(2 * fig.cx - x - r) < fig.height
            and 0 < y - fig.cy < fig.height * 1.4
            and clear(fig, words, fig.height)
            and not any(
                w != fig
                and abs(w.cy - fig.cy) < fig.height * 0.75
                and fig.left - 8 < w.cx < fig.right + 8
                for w in words
            )
        ):
            eligible.append(v)
    chains = list(_chains(eligible, tolerance=2))
    singles = [[v] for v in eligible if not any(v in c for c in chains)]
    for chain in chains + singles:
        x, y, _, _ = chain[0]["line_bbox"]
        right = chain[-1]["line_bbox"][2]
        axes = [x] + [v["line_bbox"][2] for v in chain]
        refs = [
            cap
            for cap in captions
            if 6 < cap.height < 23
            and abs(cap.cx - (x + right) / 2) < 3 * cap.height
            and 7 < (cap.cy - y) / cap.height < 32
        ]
        if len(refs) != 1 or any(v["kind"] != "unassigned" for v in chain):
            continue
        cap = refs[0]
        if len(chain) >= 2 and "ABUTMENT" in tokens:
            if marks := _supports(words, chain, rows):
                _assign_axes(chain, marks, cap)
                continue
        if {"SECTION", "PARAPET", "OVERBRIDGE", "CARRIAGEWAY"} <= tokens:
            if marks := _above_deck(words, axes, y):
                _assign_axes(chain, marks, cap)
                continue
        if not (
            len(chain) == 2
            and {
                "OVERBRIDGE",
                "PARAPET",
                "SECTION",
                "DECK",
                "ABUTMENT",
                "SPAN",
            }
            <= tokens
        ):
            continue
        # A two-span elevation may show the deck total directly above
        # the split dimension string. Check it against both printed terms.
        totals = [
            v
            for v in eligible
            if v["kind"] == "unassigned"
            and abs(v["line_bbox"][0] - x) <= 2
            and abs(v["line_bbox"][2] - right) <= 2
            and 6 < y - v["line_bbox"][1] <= 20
        ]
        if len(totals) != 1 or int(totals[0]["raw"]) != sum(int(v["raw"]) for v in chain):
            continue
        if not any(w.token == "PARAPET" and x < w.cx < right and 0 < y - w.cy < 55 for w in words):
            continue
        for i, v in enumerate([totals[0], *chain]):
            v.update(
                kind="span" if i else "length",
                label="Span in two-part elevation" if i else "Overall dimension on elevation",
                label_bbox=bbox(cap),
                context=(
                    "The printed parts add to the printed overall length. "
                    "Confirm the support positions and measurement direction. Clear opening is unconfirmed."
                ),
            )


def _deck_chains(chains, figures, captions, words):
    """Require two matching cross sections. Don't infer the function of any strip."""
    sections = []
    for chain in chains:
        x, y, _, _ = chain[0]["line_bbox"]
        right = chain[-1]["line_bbox"][2]
        if len(chain) < 3 or not all(item["kind"] == "unassigned" for item in chain):
            continue
        outer = [
            item
            for item in figures
            if item["kind"] == "unassigned"
            and item["line_bbox"][0] < x - 10
            and item["line_bbox"][2] > right + 10
            and 12 < y - item["line_bbox"][1] < 50
            and abs(item["line_bbox"][1] - item["line_bbox"][3]) < 2
        ]
        if len(outer) != 1:
            continue
        total = outer[0]
        a, t, b, _ = total["line_bbox"]
        aligned = [
            cap
            for cap in captions
            if cap.text.upper().startswith("SECTION ")
            and abs(cap.cx - (a + b) / 2) < cap.height
            and 4 * cap.height < cap.cy - y < 15 * cap.height
        ]
        if len(aligned) != 1:
            continue
        # A varying strip on either side of the dimension chain must never be
        # read as a fixed value. Retain only the individually printed widths.
        variable = [v for v in words if v.token == "VARIES" and abs(v.cy - y + 3) < 4]
        if not (any(a < q.cx < x for q in variable) and any(right < q.cx < b for q in variable)):
            continue
        sections.append(([total, *chain], aligned[0], t))
    for series, cap, t in sections:
        if not any(
            abs(other_y - t) > 60
            and other_cap.text != cap.text
            and len(series) == len(other)
            and all(
                m["value_mm"] == n["value_mm"]
                and max(abs(i - j) for i, j in zip(m["line_bbox"][::2], n["line_bbox"][::2])) < 3
                for m, n in zip(series, other)
            )
            for other, other_cap, other_y in sections
        ):
            continue
        for i, item in enumerate(series):
            item.update(
                kind="width",
                label="Overall section width" if i == 0 else "Section strip width",
                label_bbox=bbox(cap),
                context=(
                    f"{cap.text.capitalize()}. Check the limits of this individual width. "
                    "Adjacent strips vary. No traffic lane or clear width inferred."
                ),
            )


def qualify(rows, words, figures, clear):
    if not 2 <= len(figures) <= 96:
        return
    captions = list(_captions(rows))
    if not captions:
        return
    eligible = []
    for v in figures:
        match = [w for w in words if w.text == v["raw"] and bbox(w) == v["bbox"]]
        if len(match) == 1 and clear(match[0], words, match[0].height):
            eligible.append(v)
    chains = list(_chains(eligible))
    if not chains:
        return
    bridge = False
    for chain in chains:
        axes = _letters(chain, words)
        if not axes:
            continue
        mid = (axes[0].cx + axes[-1].cx) / 2
        adjacent = [
            cap
            for cap in captions
            if abs(cap.cx - mid) < 3 * cap.height
            and 7 * cap.height < cap.cy - axes[0].cy < 23 * cap.height
        ]
        if len(adjacent) == 1 and (
            adjacent[0].text.upper().endswith(" ELEVATION")
            or {"BEARINGS", "COLUMNS", "ABUTMENT", "ABUTMENTS", "SUPPORT", "PIER"}
            & {v.token for v in words}
        ):
            _assign_axes(chain, axes, adjacent[0])
            bridge = True
    if bridge:
        _deck_chains(chains, eligible, captions, words)


def minima(rows, words, candidate, note):
    """Keep MIN in both the label and the local evidence for the layer."""
    for row in rows:
        if not 3 <= len(row) <= 5 or not (matched := _MINIMUM.fullmatch(join(row).text.upper())):
            continue
        if any(abs(w.cy - row[0].cy) > 0.2 * row[0].height for w in row):
            continue
        label = join(row)
        if any(
            max(label.left - w.right, w.left - label.right) < row[0].height * 1.6
            and max(label.top - w.bottom, w.top - label.bottom) < row[0].height * 0.5
            and w not in row
            for w in words
        ):
            continue
        title = (
            "Minimum surfacing thickness"
            if matched[2] == "SURFACING"
            else "Minimum deck slab thickness"
        )
        item = candidate(
            "thickness",
            title,
            row[0],
            matched[1],
            "mm",
            "sheet_note",
            "layout",
            ref=join(row[1:]),
            note=note,
        )
        if item:
            item["context"] = (
                "Minimum shown on the drawing. Confirm layer, location and actual thickness."
            )
            yield item
