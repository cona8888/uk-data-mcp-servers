"""Repeated road and bridge sections with a declared common unit.

All arithmetic here checks a *printed* total or spacing. Never return a
calculated width, assume a missing label or measure a line on the page.
"""

from __future__ import annotations

import re
from decimal import Decimal

from . import dimensions as dim
from . import section_callouts as labels
from . import section_widths as widths
from .title_block import join

_NUMBER = re.compile(r"[1-9]\d{2,4}")
_METRIC = re.compile(r"(?:0|[1-9]\d?)(?:\.\d{1,3})?")
_EDGE = re.compile(r"(?:\d{1,2}\.\d{3})")
_ROLE = re.compile(
    r"OFF SLIP|ON SLIP|DIVERGE|HARD STRIP|HARD SHOULDER|STRING COURSE|"
    r"(?:CARRIAGEWAY )?LANE [1-6]|RAISED VERGE|[AM]\d{1,4} "
    r"(?:EAST|WEST|NORTH|SOUTH) ?BOUND(?: CARRIAGEWAY)?"
)
_TITLES = {"VERGE", "CARRIAGEWAY", "PATH", "FOOTPATH", "FOOTBRIDGE", "FOOTWAY", "CYCLEWAY"}


def _figures(words, pattern):
    return [w for w in words if 2 < w.height < 15 and pattern.fullmatch(w.text)]


def _close(fig, other, height=0.42):
    return abs(fig.cy - other.cy) < height * fig.height and 0.78 < other.height / fig.height < 1.27


def _peers(pairs, fig, gap):
    return sorted(
        (
            (v, ref)
            for v, ref in pairs
            if _close(fig, v, gap) and abs(v.cx - fig.cx) < 120 * fig.height
        ),
        key=lambda p: p[0].cx,
    )


def _blocked(fig, words):
    h = fig.height
    return any(
        v != fig
        and abs(v.cy - fig.cy) < 0.65 * h
        and max(fig.left - v.right, v.left - fig.right) < 0.8 * h
        and (_number_or_unit(v) or widths._RISK.search(v.text))
        for v in words
    )


def _number_or_unit(v):
    return v.token in {"MM", "M", "FT", "CM"} or bool(re.search(r"\d|[/:-]", v.text))


def _displays(rows):
    for row in rows:
        for i, start in enumerate(row):
            for n in (4, 3, 2, 1):
                group = row[i : i + n]
                if len(group) != n:
                    continue
                caption = join(group)
                if _ROLE.fullmatch(caption.text.upper()) and all(
                    abs(a.cy - b.cy) < 0.38 * start.height
                    and b.left - a.right < 0.71 * start.height
                    for a, b in zip(group, group[1:])
                ):
                    if i and row[i - 1].token == "CARRIAGEWAY" and start.token == "LANE":
                        continue
                    yield caption
                    break


def _below(captions, numbers, words):
    for title in captions:
        h = title.height
        above = [
            v
            for v in numbers
            if 0.75 < (title.cy - v.cy) / h < 2.07
            and abs(v.cx - title.cx) < 0.58 * h
            and 0.73 < v.height / h < 1.3
        ]
        if len(above) != 1:
            continue
        fig = above[0]
        if not _blocked(fig, words) and not any(
            v != fig
            and abs(v.cx - fig.cx) < 1.35 * h
            and fig.cy - h < v.cy < title.cy + 0.78 * h
            and widths._RISK.search(v.text)
            for v in words
        ):
            yield fig, title


def _direction(label):
    return re.search(r"(EAST|WEST|NORTH|SOUTH) ?BOUND", label.text.upper())


def _total(numbers, first, last, words, note):
    """Paired carriageway totals and the centre value beneath a printed sum."""
    h = first.height
    if last.cx - first.cx < h * 8 or not _close(first, last):
        return
    mids = [
        w
        for w in numbers
        if first.cx + 2 * h < w.cx < last.cx - 2 * h and abs(w.cy - first.cy) < 1.6 * h
    ]
    # Exclude the overall number one row above. An offset label in a
    # narrow central bay must still share the component baseline.
    if len(mids) > 1:
        mids = [w for w in mids if _close(w, first)]
    if len(mids) != 1 or _blocked(mids[0], words):
        return
    group = [first, mids[0], last]
    sums = [
        v
        for v in numbers
        if 0.8 < (first.cy - v.cy) / h < 2.5
        and abs(2 * v.cx - first.cx - last.cx) < 3.3 * h
        and int(v.text) == sum(int(w.text) for w in group)
    ]
    if len(sums) == 1 and labels._clear(sums, words):
        yield from widths._value(
            sums[0], join(group), note, "Printed width across both carriageways"
        )
        if (
            _close(mids[0], first)
            and abs(mids[0].cx - (first.cx + last.cx) / 2) < 0.55 * h
            and labels._clear([mids[0]], words)
        ):
            yield from widths._value(
                mids[0], join([*group, *sums]), note, "Gap between carriageway widths"
            )


def _overall(rows, words, numbers, note):
    for row in rows:
        if [v.token for v in row] != ["OVERALL", "DECK", "WIDTH"]:
            continue
        label = join(row)
        fits = [
            v
            for v in numbers
            if abs(v.cx - label.cx) < 0.45 * label.height
            and 0.8 < (label.cy - v.cy) / label.height < 2.05
            and 0.72 < v.height / label.height < 1.25
        ]
        if len(fits) == 1 and labels._clear(row, words) and labels._clear(fits, words):
            yield from widths._value(fits[0], label, note, "Overall deck width")


def _symmetric_strips(words, numbers, note):
    for centre in words:
        if centre.token != "CARRIAGEWAY":
            continue
        h = centre.height
        hard = sorted(
            (
                v
                for v in words
                if v.token == "HARD"
                and abs(v.cx - centre.cx) < 4 * h
                and 1.4 * h < v.cy - centre.cy < 4.1 * h
            ),
            key=lambda v: v.cx,
        )
        if len(hard) != 2 or not (
            hard[0].cx < centre.cx < hard[1].cx
            and abs(hard[0].cx + hard[1].cx - 2 * centre.cx) < 0.5 * h
            and _close(*hard)
        ):
            continue
        readings = []
        for word in hard:
            strips = [
                v
                for v in words
                if v.token == "STRIP"
                and abs(v.cx - word.cx) < 0.38 * h
                and 0.75 * h < v.cy - word.cy < 1.65 * h
            ]
            figs = [
                v
                for v in numbers
                if abs(v.cx - word.cx) < 0.4 * h and 0.85 * h < word.cy - v.cy < 1.8 * h
            ]
            if len(strips) == len(figs) == 1 and labels._clear([*figs, word, *strips], words):
                readings.append((figs[0], join([word, *strips])))
        if len(readings) == 2:
            for value, label in readings:
                yield from widths._value(value, label, note, "Hard strip width")


def _section_chain(pairs, numbers, words, note):
    """Check both directions, central reserve, verges and narrow staggered strips."""
    directions = [(v, z) for v, z in pairs if _direction(z)]
    reserve_labels = [v for v in words if v.token == "RESERVE"]
    if len(directions) > 32 or not 1 <= len(reserve_labels) <= 24:
        return
    for first, title in directions:
        other = [(v, z) for v, z in directions if v.cx > first.cx and _close(first, v)]
        if len(other) != 1:
            continue
        last, name = other[0]
        if title.text.split()[0] != name.text.split()[0] or {
            _direction(title)[1],
            _direction(name)[1],
        } not in ({"NORTH", "SOUTH"}, {"EAST", "WEST"}):
            continue
        h = first.height
        low, high = first.cx - 34 * h, last.cx + 34 * h
        chain = [v for v in numbers if low < v.cx < high and _close(first, v, 0.35)]
        if not 6 <= len(chain) <= 9:
            continue
        verges = sorted(
            (
                w
                for w in words
                if w.token == "VERGE" and low < w.cx < high and 0.8 * h < w.cy - first.cy < 2 * h
            ),
            key=lambda v: v.cx,
        )
        if len(verges) != 2 or not verges[0].cx < first.cx < last.cx < verges[1].cx:
            continue
        reserve = [
            w
            for w in words
            if w.token == "CENTRAL"
            and first.cx < w.cx < last.cx
            and 0.8 * h < w.cy - first.cy < 2 * h
            and any(
                z.token == "RESERVE" and _close(z, w) and 0 < z.left - w.right < 0.7 * h
                for z in reserve_labels
            )
        ]
        if len(reserve) != 1:
            continue
        additions = []
        for label in verges:
            matches = [v for v in chain if abs(v.cx - label.cx) < 0.4 * h]
            if len(matches) == 1 and not _blocked(matches[0], words):
                additions.append((matches[0], label, "Verge width"))
        if len(additions) != 2:
            continue
        strips = [
            (v, z)
            for v, z in pairs
            if z.token == "HARDSTRIP"
            and verges[0].cx < v.cx < verges[1].cx
            and -0.98 * h < v.cy - first.cy < 3.6 * h
        ]
        if len(strips) != 2:
            continue
        additions.extend((v, z, "Hard strip width") for v, z in strips)
        for value, label, caption in additions:
            if labels._clear([value], words):
                yield from widths._value(value, label, note, caption)
        for v, _ in strips:
            if v not in chain:
                chain.append(v)
        # One pair of edge dimensions can lie just above the component row.
        edges = [
            v
            for v in numbers
            if low < v.cx < high
            and not verges[0].cx <= v.cx <= verges[1].cx
            and -1.45 * h < v.cy - first.cy < 0.45 * h
            and len(v.text) == 3
        ]
        if len(edges) != 2 or edges[0].text != edges[1].text:
            continue
        chain.extend(v for v in edges if v not in chain)
        if len(chain) != 9:
            continue
        totals = [
            v
            for v in numbers
            if abs(v.cx - join(verges).cx) < 4 * h
            and 1.85 * h < first.cy - v.cy < 3.6 * h
            and len(v.text) == 5
        ]
        if len(totals) != 1:
            continue
        total = totals[0]
        proposed = [
            v
            for v in words
            if v.token == "PROPOSED" and _close(v, total) and 0 < total.left - v.right < 0.6 * h
        ]
        if len(proposed) > 1 or not labels._clear([*proposed, total], words):
            continue
        diff = abs(int(total.text) - sum(int(v.text) for v in chain))
        if diff > int(total.text) * 0.01:
            continue
        label = "Proposed section width" if proposed else "Printed section width"
        if diff:
            label = "Printed deck width (sum differs)"
        yield from widths._value(total, join([*proposed, *verges, *chain]), note, label)


def _dual(numbers, pairs, words, note):
    dirs = [(v, z) for v, z in pairs if _direction(z)]
    for left, heading in dirs:
        right = [(v, z) for v, z in dirs if v.cx > left.cx and _close(v, left)]
        if len(right) != 1:
            continue
        last, title = right[0]
        if (
            title.token.split("BOUND")[-1] != heading.token.split("BOUND")[-1]
            or heading.text.split()[0].upper() != title.text.split()[0].upper()
            or {_direction(heading)[1], _direction(title)[1]}
            not in ({"NORTH", "SOUTH"}, {"EAST", "WEST"})
        ):
            continue
        if not any(
            w.token in {"VERGE", "LANE", "STRIP", "CENTRAL"}
            and 0.3 < (w.cy - left.cy) / left.height < 6.5
            and left.cx - left.height * 36 < w.cx < last.cx + left.height * 36
            for w in words
        ):
            continue
        for fig, caption in [(left, heading), (last, title)]:
            yield from widths._value(fig, caption, note, caption.text + " width")
        yield from _total(numbers, left, last, words, note)


def _lanes(pairs, words, note):
    """A run of numbered lane labels under a direction caption."""
    lanes = [(v, z) for v, z in pairs if z.token.startswith("LANE")]
    for v, z in pairs:
        if not z.token.startswith("LANE") and z.token not in {"OFFSLIP", "ONSLIP", "DIVERGE"}:
            continue
        h = v.height
        peers = _peers(lanes, v, 0.47)
        names = {w.token for _, w in peers}
        if not {"LANE1", "LANE2", "LANE3"} <= names:
            continue
        if not any(
            w.token in {"EASTBOUND", "WESTBOUND", "NORTHBOUND", "SOUTHBOUND", "CARRIAGEWAY"}
            and 0.7 < (v.cy - w.cy) / h < 4.6
            and abs(w.cx - v.cx) < 23 * h
            for w in words
        ):
            continue
        yield from widths._value(v, z, note, widths._title(z))


def _strips(group, words, note):
    for v, phrase, _, _, suffix in group:
        if phrase.token not in {"HARDSTRIP", "HARDSHOULDER"} or suffix:
            continue
        adjacent = [
            (n, z)
            for n, z, *_ in group
            if z.token == "CARRIAGEWAY"
            or z.token.endswith("BOUND")
            or z.token.endswith("BOUNDCARRIAGEWAY")
        ]
        if any(
            2.5 < abs(n.cx - v.cx) / v.height < 32
            and abs(n.cy - v.cy) < v.height * 5.5
            and 0.8 < n.height / v.height < 1.25
            for n, _ in adjacent
        ):
            yield from widths._value(v, phrase, note, widths._title(phrase))


def _above(captions, numbers, words, note):
    """Cross section with carriageway labels above a row of lane widths."""
    matches = []
    for z in captions:
        if not (
            z.token.startswith(("LANE", "CARRIAGEWAYLANE"))
            or z.token
            in {
                "HARDSTRIP",
                "HARDSHOULDER",
                "STRINGCOURSE",
                "RAISEDVERGE",
            }
        ):
            continue
        choices = []
        for v in numbers:
            h = v.height
            if not 0.72 < (v.cy - z.cy) / h < 1.84 or not 0.74 < z.height / h < 1.37:
                continue
            if abs(v.cx - z.cx) > 2.6 * h:
                continue
            prefix = [
                w
                for w in words
                if _close(v, w) and w.token == "MIN" and 0 < v.left - w.right < h * 0.63
            ]
            if len(prefix) > 1:
                continue
            full = join([*prefix, v])
            if abs(full.cx - z.cx) < 0.53 * h and not any(
                w not in [v, *prefix]
                and abs(w.cy - v.cy) < h * 0.55
                and max(full.left - w.right, w.left - full.right) < 0.46 * h
                and (_number_or_unit(w) or widths._RISK.search(w.text))
                for w in words
            ):
                choices.append((v, z, full))
        if len(choices) == 1:
            matches.append(choices[0])
    lanes = [(v, z) for v, z, _ in matches if "LANE" in z.token]
    for fig, phrase, full in matches:
        if sum(1 for v, _, _ in matches if v == fig) != 1:
            continue
        related = _peers(lanes, fig, 3.1)
        if not any(label.token.endswith("LANE1") for _, label in related) or not any(
            label.token.endswith("LANE2") for _, label in related
        ):
            continue
        if not any(
            w.token == "CARRIAGEWAY"
            and abs(fig.cx - w.cx) < 25 * fig.height
            and -3.5 < (w.cy - fig.cy) / fig.height < 2.4
            for w in words
        ):
            continue
        name = widths._title(phrase)
        if full.text != fig.text:
            name += " (minimum)"
        yield from widths._value(fig, phrase, note, name, full=full)


def _specified(rows, words, note):
    for row in rows:
        if len(row) != 8:
            continue
        match = re.fullmatch(
            r"([2-9]|[1-9]\d) NO\.? (BEAMS|GIRDERS|PILES) AT ([1-9]\d{2,4}) CENTRES = ([1-9]\d{3,5})(?:MM)?",
            join(row).text.upper(),
        )
        if not match or int(match[4]) != (int(match[1]) - 1) * int(match[3]):
            continue
        if labels._clear(row, words) and (
            item := dim._candidate(
                "spacing",
                match[2][:-1].capitalize() + " centre spacing",
                row[4],
                match[3],
                "mm",
                "sheet_note",
                "layout",
                ref=join(row),
                note=note,
            )
        ):
            item["context"] = (
                "Printed centre spacing. The count and overall dimension agree. Check the end offsets."
            )
            yield item


def _landscape(words, vertical, note, restore):
    """Cross section with paths, adjacent land use and vertical verge labels."""
    captions = [w for w in words if w.text.upper() in _TITLES]
    if len(captions) < 2:
        return
    from .title_block import Word

    for v in words:
        if v.token != "LANDING":
            continue
        left = [
            w
            for w in words
            if w.token == "FOOTBRIDGE" and _close(v, w) and 0 < v.left - w.right < 0.7 * v.height
        ]
        if len(left) == 1:
            title = join([*left, v])
            area = [
                w
                for w in words
                if w.token == "AREA"
                and abs(w.cx - title.cx) < 0.48 * v.height
                and 0.75 < (w.cy - v.cy) / v.height < 1.6
            ]
            if len(area) == 1 and labels._clear(area, words):
                captions.append(join([*left, v, *area]))

    short = [
        Word(v.text, *restore([v.left, v.top, v.right, v.bottom], turn))
        for turn, group in (vertical or {}).items()
        for v in group
        if v.text.upper() == "VERGE"
    ]
    choices = []
    for fig in _figures(words, _METRIC):
        h = fig.height
        if _blocked(fig, words):
            continue
        matches = [
            z
            for z in captions
            if 1.5 < (z.cy - fig.cy) / h < (3.35 if z.token == "FOOTBRIDGELANDINGAREA" else 2.8)
            and abs(z.cx - fig.cx) < 0.43 * h
            and (0.82 < z.height / h < 1.25 or z.token == "FOOTBRIDGELANDINGAREA")
        ] + [z for z in short if 1.8 < (z.cy - fig.cy) / h < 4.9 and abs(z.cx - fig.cx) < 0.36 * h]
        if len(matches) != 1:
            continue
        phrase = matches[0]
        if any(
            fig.cy - 0.9 * h < w.cy < phrase.bottom
            and abs(w.cx - fig.cx) < 1.3 * h
            and (
                widths._RISK.search(w.text)
                or w.token in {"M", "FT", "MM", "KM", "CM", "OD", "LEVEL", "AOD"}
            )
            for w in words
        ):
            continue
        choices.append((fig, phrase))
    for fig, phrase in choices:
        peers = _peers(choices, fig, 0.68)
        if len(peers) < 2 or len({z.token for _, z in peers}) < 2:
            continue
        if not any(z.token in {"FOOTBRIDGE", "CARRIAGEWAY"} for _, z in peers):
            continue
        if phrase.token == "FOOTBRIDGE":
            landing = [
                w
                for w in words
                if w.token == "LANDING"
                and _close(phrase, w)
                and 0 < w.left - phrase.right < phrase.height
            ]
            if landing:
                continue
        yield from widths._value(fig, phrase, note, widths._title(phrase))


def _metric_bridges(words, note):
    values = _figures(words, _EDGE)
    parapets = [v for v in words if v.token == "PARAPET"]
    if len(values) > 180 or len(parapets) > 36:
        return
    for fig in values:
        h = fig.height
        if not 2.1 < h < 13 or _blocked(fig, words):
            continue
        flank = [
            v
            for v in words
            if 3.4 < abs(v.cx - fig.cx) / h < 15
            and _close(fig, v)
            and re.fullmatch(r"0\.\d{3}", v.text)
        ]
        if len(flank) == 2 and flank[0].text != flank[1].text:
            # The row may continue beyond a variable bay on one side.
            flank = [
                v
                for v in flank
                if not any(
                    w.token == "VARIES"
                    and _close(w, v)
                    and min(v.cx, fig.cx) < w.cx < max(v.cx, fig.cx)
                    for w in words
                )
            ]
        if len(flank) == 1:
            # A narrow margin can be called out on an offset line. Do not
            # resolve VARIES or assume symmetry without a repeated number.
            other = [
                w
                for w in words
                if w.text == flank[0].text
                and h < fig.cy - w.cy < 1.76 * h
                and (w.cx - fig.cx) * (flank[0].cx - fig.cx) < 0
                and abs(w.cx - fig.cx) < 10 * h
            ]
            if len(other) == 1 and labels._clear([other[0]], words):
                if abs(other[0].cx - fig.cx) > 5 * h:
                    opposite = [
                        w
                        for w in values
                        if w != fig
                        and w.text == fig.text
                        and abs(w.cx - fig.cx) < 3 * h
                        and abs(w.cy - fig.cy) > 7 * h
                        and any(
                            abs(v.cx - w.cx) < 31 * h and 0.6 * h < v.cy - w.cy < 5.5 * h
                            for v in parapets
                        )
                    ]
                    if (
                        len(opposite) == 1
                        and abs(flank[0].cx + other[0].cx - 2 * fig.cx) < h
                        and labels._clear([fig], words)
                    ):
                        yield from widths._value(
                            fig,
                            join([*flank, *other, fig]),
                            note,
                            "Section width between labelled margins",
                        )
                elif abs(flank[0].cx - fig.cx) < 6 * h and any(
                    w.token == "RAMP" and 0 < w.cy - fig.cy < 5 * h and abs(w.cx - fig.cx) < 14 * h
                    for w in words
                ):
                    total = [
                        w
                        for w in words
                        if abs(w.cx - fig.cx) < 0.32 * h
                        and 2 * h < fig.cy - w.cy < 2.5 * h
                        and _EDGE.fullmatch(w.text)
                        and Decimal(w.text) == Decimal(fig.text) + 2 * Decimal(other[0].text)
                    ]
                    if (
                        len(total) == 1
                        and labels._clear(total, words)
                        and labels._clear([fig], words)
                    ):
                        yield from widths._value(
                            total[0],
                            join([*flank, *other, fig]),
                            note,
                            "Printed outer section width",
                        )
                        yield from widths._value(
                            fig, join([*flank, *other, *total]), note, "Inner section width"
                        )
        if (
            len(flank) != 2
            or flank[0].text != flank[1].text
            or abs(sum(v.cx - fig.cx for v in flank)) > 0.85 * h
        ):
            continue
        if not 0 < Decimal(flank[0].text) * 4 < Decimal(fig.text) or not labels._clear(
            [fig], words
        ):
            continue
        total = [
            w
            for w in words
            if abs(fig.cx - w.cx) < 0.52 * h
            and 1.08 < (fig.cy - w.cy) / h < 2.6
            and re.fullmatch(r"\d{1,2}\.\d{3}", w.text)
        ]
        if (
            len(total) == 1
            and Decimal(total[0].text) == Decimal(fig.text) + 2 * Decimal(flank[0].text)
            and labels._clear(total, words)
        ):
            yield from widths._value(
                total[0], join([*flank, fig]), note, "Printed outer section width"
            )
            yield from widths._value(fig, join([*flank, *total]), note, "Inner section width")
        elif not total and any(
            v.token == "PARAPET" and abs(v.cx - fig.cx) < 31 * h and 0.6 < (v.cy - fig.cy) / h < 5.5
            for v in words
        ):
            yield from widths._value(
                fig, join([*flank, fig]), note, "Section width between equal margins"
            )


def _turned_components(rows, words, note):
    pairs = list(widths._pairs(rows, words, widths._METRES))
    for fig, phrase, full, number, suffix in pairs:
        if suffix or not (
            phrase.token.startswith("CYCLE")
            or phrase.token in {"CARRIAGEWAY", "CENTRALRESERVE", "FOOTPATH"}
        ):
            continue
        group = [
            (v, z)
            for v, z, _, _, s in pairs
            if not s
            and abs(z.bottom - phrase.bottom) < 1.02 * fig.height
            and 0 < z.cy - v.cy < 2.65 * v.height
        ]
        if sum(z.token == "CARRIAGEWAY" for v, z in group) != 2 or not any(
            z.token == "CENTRALRESERVE" for v, z in group
        ):
            continue
        if len(group) in (3, 5) and (fig, phrase) in group:
            yield from widths._value(
                fig, phrase, note, widths._title(phrase), number=number, full=full
            )


def read(rows, words, tokens, note, vertical, restore):
    if note["unit"] == "m":
        if tokens & {"CARRIAGEWAY", "FOOTBRIDGE"} and tokens & {"GARDEN", "VEGETATION", "LANDING"}:
            yield from _landscape(words, vertical, note, restore)
        if {"SECTION", "BRIDGE"} <= tokens and tokens & {"STAIRS", "RAMP"}:
            yield from _metric_bridges(words, note)
        return
    if note["unit"] != "mm":
        return
    yield from _specified(rows, words, note)
    if not tokens & {"STRIP", "CARRIAGEWAY", "LANE", "SHOULDER", "VERGE"}:
        return
    numbers = _figures(words, _NUMBER)
    if not 2 <= len(numbers) <= 325:
        return
    captions = list(_displays(rows))
    if not len(captions) <= 144:
        return
    pairs = list(_below(captions, numbers, words))
    yield from _overall(rows, words, numbers, note)
    if "STRIP" in tokens:
        yield from _symmetric_strips(words, numbers, note)
        if {"CENTRAL", "RESERVE", "VERGE"} <= tokens:
            yield from _section_chain(pairs, numbers, words, note)
    yield from _dual(numbers, pairs, words, note)
    yield from _lanes(pairs, words, note)
    yield from _above(captions, numbers, words, note)
    known = list(widths._pairs(rows, words, widths._NUMBER))
    yield from _strips(known, words, note)
