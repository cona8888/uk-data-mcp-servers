"""Conservative cross-section measurements with a printed general unit note.

The paper positions identify related words. Distances only come from printed
figures. This module has no authority to populate asset measurements.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .title_block import join, lines

_SIZE = re.compile(r"[0-9]{1,2}\.[0-9]{1,3}")
_PIPE = re.compile(r"([1-9][0-9]{1,3})mm", re.I)
_BLOCK = re.compile(
    r"(?:[±≈<>≤≥~%]|(?:min(?:imum)?|max(?:imum)?|approx(?:imately)?|var(?:ies|iable)?|"
    r"nom(?:inal)?|typ(?:ical)?|tolerance|scale|level|offset|aod|chainage|fall|gradient)\b)",
    re.I,
)
_CAPTION = re.compile(
    r"(?:lane ?\d{1,2}|hard ?(?:strip|shoulder)|central reserve|footway|cycleway|"
    r"carriageway|verge|maintenance berm|shared use path|access road)",
    re.I,
)


def _captions(rows):
    """Build only short, recognisable phrases, including vertically stacked captions."""
    # The general note must cover all dimensions. Captions can share a line,
    # so splitting a row at every character-sized gap loses valid pairs.
    partial = {
        "LANE": set("123456789"),
        "HARD": {"STRIP", "SHOULDER"},
        "CENTRAL": {"RESERVE"},
        "MAINTENANCE": {"BERM"},
        "ACCESS": {"ROAD"},
    }
    below = defaultdict(list)
    for row in rows:
        if len(row) > 40:
            continue
        for word in row:
            if (
                word.token in {"STRIP", "SHOULDER", "RESERVE", "BERM", "ROAD"}
                or word.token in partial["LANE"]
            ):
                below[word.token].append(word)
    for row in rows:
        if len(row) > 40:
            continue
        # Self-contained captions in access-road sections. Do not use
        # the trailing "footway" alone for a shared facility.
        if re.fullmatch(
            r"private means of access(?: \(PMA\))?|shared use cycle/ ?footway",
            " ".join(w.text for w in row),
            re.I,
        ):
            yield row[0], join(row)
            continue
        for i, first in enumerate(row):
            h = first.height
            if not 1.5 <= h <= 18 or not first.text.isalnum():
                continue
            if first.token in partial:
                for name in partial[first.token]:
                    if len(below[name]) > 64:
                        continue
                    for next_word in below[name]:
                        if (
                            0.8 * h < next_word.cy - first.cy < 1.8 * h
                            and abs(first.cx - next_word.cx) < 0.45 * h
                            and 0.7 * h < next_word.height < 1.4 * h
                        ):
                            yield first, join([first, next_word])
            for count in range(1, min(len(row) - i, 3) + 1):
                phrase = row[i : i + count]
                if any(b.left - a.right > 1.1 * h for a, b in zip(phrase, phrase[1:])):
                    break
                label = join(phrase)
                if _CAPTION.fullmatch(label.text):
                    yield first, label


def _local_columns(words, labels):
    """Retain the full caption when a road component is split across rows."""
    columns = list(labels)
    for word in words:
        if word.text.lower() == "cycle/footpath" and 1.5 <= word.height <= 18:
            columns.append((word, word))
            continue
        if word.token not in {"LANE", "HATCHING", "FOOTWAY"}:
            continue
        if not 1.5 <= word.height <= 18:
            continue
        if word.token == "LANE":
            # Do not drop the number of a numbered lane.
            if not any(first == word for first, _ in columns) and not any(
                other.text.isdigit()
                and -0.2 < (other.left - word.right) / word.height < 1.8
                and abs(other.cy - word.cy) < 0.48 * word.height
                for other in words
            ):
                columns.append((word, word))
            continue
        upper = [
            w
            for w in words
            if abs(w.cx - word.cx) < 0.45 * word.height
            and 0.75 < w.height / word.height < 1.35
            and 0.83 < (word.cy - w.cy) / word.height < 4.32
        ]
        upper.sort(key=lambda w: w.cy)
        if word.token == "HATCHING" and [w.token for w in upper] == ["ROAD"]:
            columns.append((word, join([*upper, word])))
        if word.token == "FOOTWAY" and any(w.token in {"CYCLEWAY", "WAY"} for w in upper):
            columns = [(a, b) for a, b in columns if a != word]
            if [v.text.upper() for v in upper] in (
                ["SHARED", "CYCLEWAY/"],
                ["SHARED", "CYCLE", "WAY/"],
            ):
                columns.append((word, join([*upper, word])))
    return columns


def _side_components(pairs):
    """Identify staggered measurements beside slip roads and shared paths.

    Require the surrounding captioned values. One lane or a pair of verges
    alone could also be an unconnected label on a plan.
    """
    for fig, label in pairs:
        h = fig.height
        nearby = [
            (n, v)
            for n, v in pairs
            if n != fig
            and abs(n.cy - fig.cy) < 5.8 * h
            and 1.3 < abs(n.cx - fig.cx) / h < 16
            and 0.75 < n.height / h < 1.35
            and n.text.endswith("m") == fig.text.endswith("m")
        ]
        peers = {v.token for _, v in nearby}
        if label.token == "LANE" and {"HARDSHOULDER", "HARDSTRIP", "VERGE"} <= peers:
            yield fig
        if re.fullmatch(r"LANE\d+", label.token) and {"HARDSTRIP", "VERGE"} <= peers:
            if any(v.token == label.token and abs(n.cy - fig.cy) < 0.4 * h for n, v in nearby):
                yield fig
        if label.token == "SHAREDCYCLEWAYFOOTWAY":
            verges = [n.cx - fig.cx for n, v in nearby if v.token == "VERGE"]
            if verges and min(verges) < 0 < max(verges):
                yield fig
        if label.token == "CYCLEFOOTPATH" and fig.text.endswith("m"):
            # The path above a verge needs a neighbouring carriageway too.
            if (
                any(
                    v.token == "VERGE" and 0 < n.cy - fig.cy < 3 * h and abs(n.cx - fig.cx) < h
                    for n, v in pairs
                )
                and len({v.token for _, v in nearby if re.fullmatch(r"LANE\d", v.token)}) >= 2
            ):
                yield fig


def excludes_width(word):
    """Return whether a neighbouring token qualifies or breaks a dimension."""
    return (
        _BLOCK.search(word.text.strip("()."))
        or word.token in {"NOTE", "SEE", "TO"}
        or word.text in {"+", "-", "–", "*"}
    )


def _junction_labels(rows, words):
    """Complete junction captions above a metre figure on a cross-section.

    A road name by itself, an orphan 'lane' or an arbitrary work reference
    cannot supply the caption. Stacked words share one vertical axis.
    """
    references = [
        join(row)
        for row in rows
        if len(row) == 3 and re.fullmatch(r"\(Work No\. \d{1,3}[A-Z]?\)", join(row).text, re.I)
    ]
    if (
        len(references) > 64
        or sum(v.token in {"ISLAND", "REGION", "BOUND", "TRANSITION"} for v in words) > 96
    ):
        return
    for row in rows:
        if not 1 <= len(row) <= 16:
            continue
        phrase = join(row)
        if len(row) == 2 and re.fullmatch(
            r"Diverging lane|Existing [AMB]\d{1,4}", phrase.text, re.I
        ):
            if not 0 <= row[1].left - row[0].right < row[0].height * 0.75:
                continue
            # An optional Work No. occupies the next row on some sheets.
            yield row[0], phrase
            if row[0].token == "EXISTING":
                for sub in references:
                    if (
                        abs(sub.cx - phrase.cx) < 0.35 * phrase.height
                        and 0.72 < (sub.cy - phrase.cy) / phrase.height < 1.36
                        and 0.8 < sub.height / phrase.height < 1.24
                    ):
                        yield row[0], join([phrase, sub])
        for word in row:
            if word.token in {"PROW", "SEPARATION"} and word.text.isalpha():
                yield word, word
            if (
                word.token not in {"ISLAND", "REGION", "BOUND", "TRANSITION"}
                or not 1.5 < word.height < 18
            ):
                continue
            above = sorted(
                (
                    w
                    for w in words
                    if abs(w.cx - word.cx) < 0.43 * word.height
                    and 0.72 < (word.cy - w.cy) / word.height < 2.72
                    and 0.8 < w.height / word.height < 1.24
                ),
                key=lambda w: w.cy,
            )
            if len(above) not in (1, 2):
                continue
            group = [*above, word]
            if any(not 0.72 < (b.cy - a.cy) / word.height < 1.36 for a, b in zip(group, group[1:])):
                continue
            caption = join(group)
            if re.fullmatch(
                r"Ghost island|Diverge nose region|(?:East|West|North|South) Bound|"
                r"Hardstrip-Hardshoulder transition",
                caption.text,
                re.I,
            ):
                yield word, caption


def _junction_widths(pairs, junctions):
    """Confirm each extra feature independently against the neighbouring lanes."""
    for fig, label in pairs:
        if label not in junctions or not fig.text.endswith("m"):
            continue
        h = fig.height
        near = [
            (q, v.token)
            for q, v in pairs
            if q != fig
            and q.text.endswith("m")
            and abs(q.cx - fig.cx) < 34 * h
            and 0.78 < q.height / h < 1.28
        ]
        if label.token == "HARDSTRIPHARDSHOULDERTRANSITION":
            row = [
                (q, name)
                for q, name in near
                if 2.5 < (q.cy - fig.cy) / h < 5.5 and abs(q.cx - fig.cx) < 10 * h
            ]
        else:
            row = [(q, name) for q, name in near if abs(q.cy - fig.cy) < 0.42 * h]
        lanes = [(q, name) for q, name in row if re.fullmatch(r"LANE\d?", name)]
        names = {name for _, name in row}
        if label.token in {"GHOSTISLAND", "DIVERGENOSEREGION", "SEPARATION"}:
            # Require a captioned lane immediately to either side.
            left = [q for q, name in lanes if 1.3 < (fig.cx - q.cx) / h < 6]
            right = [q for q, name in lanes if 1.3 < (q.cx - fig.cx) / h < 6]
            if left and right and "VERGE" in names:
                yield fig
                yield max(left, key=lambda w: w.cx)
                yield min(right, key=lambda w: w.cx)
        elif label.token.startswith("EXISTING") or label.token == "DIVERGINGLANE":
            if (
                "VERGE" in names
                and len({name for _, name in lanes if name != "LANE"}) >= 2
                and any(q.cx < fig.cx for q, _ in row)
                and any(q.cx > fig.cx for q, _ in row)
            ):
                yield fig
        else:
            dirs = [
                name for q, name in row if name.endswith("BOUND") and abs(q.cx - fig.cx) < 10 * h
            ]
            if label.token.endswith("BOUND"):
                dirs.append(label.token)
            if (
                len(dirs) == 2
                and set(dirs) in ({"EASTBOUND", "WESTBOUND"}, {"NORTHBOUND", "SOUTHBOUND"})
                and "VERGE" in names
            ):
                yield fig


def _widths_below(rows, words, labels, note, varying_verge, candidate):
    """Read a series of widths *below* their captions in a road section."""
    values = [
        w
        for w in words
        if 1.5 <= w.height <= 18
        and (re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?m", w.text) or (note and _SIZE.fullmatch(w.text)))
    ]
    if not 2 <= len(values) <= 200:
        return
    tokens = {w.token for w in words}
    staggered = (
        note is not None
        and {"LANE", "VERGE", "HARDSTRIP"} <= tokens
        and bool(tokens & {"SECTION", "SECTIONS"})
    )
    if staggered:
        if sum(w.token in {"LANE", "HATCHING", "FOOTWAY"} for w in words) > 180:
            return
        labels = _local_columns(words, labels)
    junctions = set()
    if (
        note
        and {"LANE", "VERGE", "CROSS"} <= tokens
        and tokens & {"SECTION", "SECTIONS"}
        and tokens & {"ISLAND", "REGION", "SEPARATION", "BOUND", "PROW", "DIVERGING", "EXISTING"}
        and len(words) <= 2600
    ):
        extra = list(_junction_labels(rows, words))
        if len(extra) <= 64:
            labels = [*labels, *extra]
            junctions = {v for _, v in extra}
    pairs = []
    for fig in values:
        h = fig.height
        explicit = fig.text.endswith("m")
        matches = [
            label
            for first, label in labels
            if 0.75 < first.height / h < 1.35
            and abs(label.cx - fig.cx) <= 0.42 * h
            and 0.28
            < (fig.cy - label.bottom) / h
            < (0.9 if label in junctions else 1.8 if explicit else 9)
            and label.token != "CARRIAGEWAY"
        ]
        if staggered:
            # A second component can share the same axis. Only keep the
            # immediately preceding caption when an intervening caption
            # physically separates the other component from this value.
            matches = [
                v
                for v in matches
                if not any(
                    v.bottom < w.top < w.bottom < fig.top and abs(w.cx - fig.cx) < 0.45 * h
                    for w in matches
                )
            ]
        if len(matches) != 1:
            continue
        label = matches[0]
        if varying_verge and label.token == "VERGE":
            continue
        # Reject a break in the column or an adjoining qualifier/range.
        if any(
            w != fig
            and (
                (abs(w.cx - fig.cx) < 0.8 * h and label.bottom < w.cy < fig.cy - 0.4 * h)
                or (
                    abs(w.cx - fig.cx) < 2 * h
                    and label.top - h <= w.cy <= fig.bottom + h
                    and excludes_width(w)
                )
                or (
                    abs(w.cy - fig.cy) < 0.55 * h
                    and max(fig.left - w.right, w.left - fig.right) < 0.25 * h
                )
            )
            for w in words
        ):
            continue
        pairs.append((fig, label))
    anchors = list(_side_components(pairs)) if staggered else []
    junction_values = set(_junction_widths(pairs, junctions)) if junctions else set()
    paths = []
    for fig, label in pairs:
        if label.token in {
            "PRIVATEMEANSOFACCESS",
            "PRIVATEMEANSOFACCESSPMA",
            "SHAREDUSECYCLEFOOTWAY",
        }:
            # A lone access label with a value might be a level. Require
            # two aligned, independently captioned verges around it.
            verges = [
                f.cx - fig.cx
                for f, caption in pairs
                if caption.token == "VERGE"
                and abs(f.cy - fig.cy) < fig.height * 0.4
                and 2 < abs(f.cx - fig.cx) / fig.height < 75
                and f.text.endswith("m") == fig.text.endswith("m")
            ]
            if verges and min(verges) < 0 < max(verges):
                paths.append(fig)
            continue
        if not label.token.startswith("LANE"):
            continue
        peers = {
            ref.token
            for other, ref in pairs
            if other != fig
            and other.text.endswith("m") == fig.text.endswith("m")
            and abs(other.cy - fig.cy) < fig.height * 0.45
            and 1.75 * fig.height < abs(other.cx - fig.cx) < 16 * fig.height
        }
        if (
            any(t.startswith("LANE") and t != label.token for t in peers)
            or {"HARDSHOULDER", "VERGE"} <= peers
        ):
            anchors.append(fig)
    for fig, label in sorted(pairs, key=lambda pair: (pair[0].cy // 2, pair[0].cx)):
        explicit = fig.text.endswith("m")
        if label.token == "CYCLEFOOTPATH" and fig not in anchors:
            continue
        if label in junctions and fig not in junction_values:
            continue
        if (
            fig not in junction_values
            and not any(
                a == fig
                or (
                    label.token == "VERGE"
                    and abs(a.cx - fig.cx) < 75 * fig.height
                    and abs(a.cy - fig.cy) < fig.height * 0.4
                    and a.text.endswith("m") == explicit
                )
                for a in paths
            )
            and not any(
                a.text.endswith("m") == explicit
                and abs(a.cx - fig.cx) < 16 * fig.height
                and abs(a.cy - fig.cy)
                < (
                    5.8
                    if staggered and label.token in {"HARDSHOULDER", "ROADHATCHING"}
                    else 4.6
                    if staggered
                    else 4
                )
                * fig.height
                for a in anchors
            )
        ):
            continue
        title = (
            "Shared cycleway/footway"
            if label.token == "SHAREDCYCLEWAYFOOTWAY"
            else "PRoW"
            if label.token == "PROW"
            else label.text
            if label.token.startswith("EXISTING")
            else label.text.title()
        )
        item = candidate(
            "width",
            title + " width",
            fig,
            fig.text.removesuffix("m"),
            "m",
            "value" if explicit else "sheet_note",
            "layout",
            note=None if explicit else note,
            ref=label,
        )
        if item:
            yield {
                **item,
                "context": "Cross-section width, confirm the caption, section and chainage",
            }


def general_metres(note):
    return (
        note["unit"] == "m"
        and note["method"] == "layout"
        and re.fullmatch(
            r"all dimensions (?:are )?(?:shown |given )?in (?:metres|meters|m)[.,]?",
            note["raw"],
            re.I,
        )
    )


def road_widths(rows, note, candidate):
    """Read dimension strings over aligned lane captions, excluding qualified sizes."""
    if note and not general_metres(note):
        note = None
    words = [w for row in rows for w in row]
    if len(words) > 5000:
        return
    labels = list(_captions(rows))
    if not 2 <= len(labels) <= 180:
        return
    # A general note can qualify a whole class of dimensions on this sheet.
    varying_verge = any(
        re.search(r"\bverge widths?.*\bvar(?:y|ies|iable)\b", " ".join(w.text for w in row), re.I)
        for row in rows
    )
    yield from _widths_below(rows, words, labels, note, varying_verge, candidate)
    if not note:
        return
    values = [w for w in words if _SIZE.fullmatch(w.text) and 1.5 <= w.height <= 18]
    if not 2 <= len(values) <= 200:
        return
    pairs = []
    for v in values:
        h = v.height
        matches = [
            label
            for first, label in labels
            if 0.75 < first.height / h < 1.35
            and 0.85 < (first.cy - v.cy) / h < 2.4
            and abs(label.cx - v.cx) <= 0.45 * h
        ]
        if len(matches) != 1:
            continue
        label = matches[0]
        # Keep a neighbouring minimum or variable dimension out of the
        # candidate cell, while allowing another lane on the same line.
        nearby = [
            w for w in words if w != v and abs(w.cx - v.cx) < 4 * h and abs(w.cy - v.cy) < 4 * h
        ]
        if any(
            (abs(w.cy - v.cy) < 0.6 * h and max(v.left - w.right, w.left - v.right) < 0.55 * h)
            or (
                abs(w.cx - v.cx) < 1.55 * h
                and -1.8 * h < w.cy - v.cy < label.bottom - v.cy + 1.4 * h
                and (
                    _BLOCK.search(w.text.strip("()."))
                    or w.text in {"+", "-"}
                    or (abs(w.cy - v.cy) < 0.7 * h and w.token == "TO")
                )
            )
            or (
                abs(w.cx - v.cx) < 1.5 * h
                and -0.75 * h < w.cy - v.cy < label.top - v.cy
                and _SIZE.fullmatch(w.text)
            )
            for w in nearby
        ):
            continue
        pairs.append((v, label))
    # Require an actual series, not merely an isolated decimal above a label.
    anchors = [
        v
        for v, caption in pairs
        if caption.token.startswith("LANE")
        and any(
            v != other
            and label.token.startswith("LANE")
            and label.token != caption.token
            and abs(other.cy - v.cy) < 0.45 * v.height
            and 2.2 * v.height < abs(other.cx - v.cx) < 17 * v.height
            for other, label in pairs
        )
    ]
    for v, label in sorted(pairs, key=lambda pair: (pair[0].cy // 2, pair[0].cx)):
        if not any(
            abs(a.cy - v.cy) < 9 * v.height and abs(a.cx - v.cx) < 16 * v.height for a in anchors
        ):
            continue
        if label.token in {"VERGE", "CENTRALRESERVE"} and any(
            w.token in {"NOTE", "SEE", "VARIES", "MIN", "MAX"}
            and abs(w.cx - label.cx) < 2 * v.height
            and 0 < w.cy - label.cy < 2 * v.height
            for w in words
        ):
            continue
        if label.token == "VERGE" and varying_verge:
            continue
        item = candidate(
            "width",
            label.text.title() + " width",
            v,
            v.text,
            "m",
            "sheet_note",
            "layout",
            note=note,
            ref=label,
        )
        if item:
            yield {
                **item,
                "context": "Cross-section width, check the section, chainage and general note",
            }


def inline_sections(rows, candidate):
    """Require two parallel, fully labelled section widths with individual units."""
    widths = []
    for row in rows:
        if not 2 <= len(row) <= 4:
            continue
        fig = row[0]
        m = re.fullmatch(r"([0-9]{1,2}\.[0-9]{1,3})m", fig.text, re.I)
        if not m or not 1.5 <= fig.height <= 18:
            continue
        label = join(row[1:])
        if not re.fullmatch(
            r"(?:width )?(?:footway|carriageway|cycleway|drive crossing|shared use path)",
            label.text,
            re.I,
        ):
            continue
        if label.left - fig.right < 1.7 * fig.height and label.height < 1.3 * fig.height:
            widths.append((fig, m[1], label))
    if not 2 <= len(widths) <= 40:
        return
    for v, value, label in widths:
        if not any(
            other != v
            and abs(other.cy - v.cy) < v.height * 0.5
            and abs(other.cx - v.cx) > 4 * v.height
            and (label.token.endswith("CARRIAGEWAY") or name.token.endswith("CARRIAGEWAY"))
            for other, _, name in widths
        ):
            continue
        item = candidate("width", label.text.title(), v, value, "m", "value", "layout", ref=label)
        if item:
            yield {**item, "context": "Cross-section label, verify the section and endpoints"}


def long_section_pipes(words, candidate):
    """Pipe diameters across a long section, each with its own printed unit."""
    if not any(w.token == "INVERT" for w in words):
        return
    rows = lines(words)
    # Do not extend a schedule across an adjacent table or any other heading.
    for i, row in enumerate(rows):
        if not 4 <= len(row) <= 32 or [w.token for w in row[:2]] not in (
            ["PIPE", "DIA"],
            ["PIPE", "DIAMETER"],
        ):
            continue
        label = join(row[:2])
        h = label.height
        values = row[2:]
        if (
            not 1.5 <= h <= 20
            or not 0 <= row[1].left - row[0].right < h
            or not all(
                _PIPE.fullmatch(w.text)
                and 0.65 * h < w.height < 1.5 * h
                and abs(w.cy - label.cy) < 0.38 * h
                for w in values
            )
            or any(b.left - a.right < h for a, b in zip(row[1:], values))
        ):
            continue
        # Require the adjacent headings in the same column and vertical order.
        captions = {}
        for other in rows[max(0, i - 15) : i + 28]:
            if abs(other[0].left - label.left) >= h:
                continue
            text = [v.token for v in other[:3]]
            delta = (other[0].cy - label.cy) / h
            if text[0] == "NAME" and -7 < delta < -1:
                captions["name"] = delta
            elif text == ["COVER", "AND", "INVERT"] and 1 < delta < 7:
                captions["cover"] = delta
            elif text[:2] == ["PIPE", "LENGTH"] and 2 < delta < 14:
                captions["length"] = delta
        if len(captions) != 3 or captions["length"] <= captions["cover"]:
            continue
        for fig in values:
            if item := candidate(
                "diameter",
                label.text,
                fig,
                _PIPE.fullmatch(fig.text)[1],
                "mm",
                "value",
                "layout",
                ref=label,
            ):
                yield {
                    **item,
                    "context": "Pipe diameter row in a long section. Check the reach above the value.",
                }


def bridge_notes(rows, note, candidate):
    """Associate a centred clearance or distance between parapet rails with its label."""
    if not note or note["unit"] != "mm" or note["method"] != "layout":
        return
    labels = [
        row for row in rows if [w.token for w in row] in (["CLEARANCE"], ["PARAPET", "RAILS"])
    ]
    for label in labels[:12]:
        description = join(label)
        h = description.height
        if not 1.5 < h <= 20:
            continue
        # Keep unqualified, legible pairs only. A nearby minimum, tolerance,
        # adjacent alternative or other line of text can change the meaning.
        block = [
            r
            for r in rows
            if -3.4 * h < r[0].cy - description.cy < 2.3 * h
            and r[0].left < description.right + 2 * h
            and r[-1].right > description.left - 2 * h
            and r is not label
        ]
        if len(block) != 1:
            continue
        above = block[0]
        top = join(above)
        fig = above[0]
        if (
            not re.fullmatch(r"[1-9]\d{2,4}", fig.text)
            or not 0.7 * h < top.height < 1.4 * h
            or not 0.8 * h < description.cy - top.cy < 1.9 * h
            or abs(top.cx - description.cx) > 0.6 * h
        ):
            continue
        if len(label) == 1 and len(above) == 1:
            kind, caption = "clearance", description
        elif len(label) == 2 and len(above) == 2 and above[1].token == "BETWEEN":
            kind, caption = "width", join(above[1:] + label)
        else:
            continue
        if item := candidate(
            kind, caption.text, fig, fig.text, "mm", "sheet_note", "layout", note=note, ref=caption
        ):
            yield {
                **item,
                "context": "Check the dimension line, adjacent labels and general unit note.",
            }
