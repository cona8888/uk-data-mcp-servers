"""Conservative cross-section measurements with a printed general unit note.

The paper positions identify related words. Distances only come from printed
figures. This module has no authority to populate asset measurements.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .title_block import join

_SIZE = re.compile(r"[0-9]{1,2}\.[0-9]{1,3}")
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


def _widths_below(words, labels, note, varying_verge, candidate):
    """Read a series of widths *below* their captions in a road section."""
    values = [
        w
        for w in words
        if 1.5 <= w.height <= 18
        and (re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?m", w.text) or (note and _SIZE.fullmatch(w.text)))
    ]
    if not 2 <= len(values) <= 200:
        return
    pairs = []
    for fig in values:
        h = fig.height
        explicit = fig.text.endswith("m")
        matches = [
            label
            for first, label in labels
            if 0.75 < first.height / h < 1.35
            and abs(label.cx - fig.cx) <= 0.42 * h
            and 0.28 < (fig.cy - label.bottom) / h < (1.8 if explicit else 9)
            and label.token != "CARRIAGEWAY"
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
                    and label.top - h < w.cy < fig.bottom + h
                    and (
                        _BLOCK.search(w.text.strip("()."))
                        or w.token in {"NOTE", "SEE", "TO"}
                        or w.text in {"+", "-", "–", "*"}
                    )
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
    anchors = []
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
        if not any(
            a == fig
            or (
                label.token == "VERGE"
                and abs(a.cx - fig.cx) < 75 * fig.height
                and abs(a.cy - fig.cy) < fig.height * 0.4
                and a.text.endswith("m") == explicit
            )
            for a in paths
        ) and not any(
            a.text.endswith("m") == explicit
            and abs(a.cx - fig.cx) < 16 * fig.height
            and abs(a.cy - fig.cy) < 4 * fig.height
            for a in anchors
        ):
            continue
        item = candidate(
            "width",
            label.text.title() + " width",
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


def road_widths(rows, note, candidate):
    """Read dimension strings over aligned lane captions, excluding qualified sizes."""
    if note and (
        note["unit"] != "m"
        or note["method"] != "layout"
        or not re.fullmatch(
            r"all dimensions (?:are )?(?:shown |given )?in (?:metres|meters|m)[.,]?",
            note["raw"],
            re.I,
        )
    ):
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
    yield from _widths_below(words, labels, note, varying_verge, candidate)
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
