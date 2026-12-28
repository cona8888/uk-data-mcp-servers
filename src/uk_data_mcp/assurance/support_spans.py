"""Positioned bridge callouts in elevations and sections.

Match a printed value with a pair of explicitly named support axes.
Coordinates tie annotations together. Never obtain a length from scale.
"""

from __future__ import annotations

import re

from .title_block import join

_SUPPORTS = {"ABUTMENT", "PIER", "BANKSEAT", "SUPPORT", "COLUMN"}
_STRUCTURES = {"VIADUCT", "BRIDGE", "FOOTBRIDGE", "OVERBRIDGE", "UNDERBRIDGE"}
_NUMBER = re.compile(r"([1-9]\d{3,5}|[1-9]\d{0,2}(?:\.\d{1,3})?m)(APPROX[.]?)?")
_UNCERTAIN = re.compile(
    r"\b(?:MIN(?:IMUM)?|MAX(?:IMUM)?|NOM(?:INAL)?|TYP(?:ICAL)?|VARIES|SKEW|"
    r"SQUARE|EXCL|TO|SCALE|ONLY|ESTIMATED|TBC|CLEARANCE|OR|NOT|EXCEPT|"
    r"BETWEEN|PLUS|DEDUCT|ALLOW|LESS|MORE|ALTERNATIVE)\b|[≈±≤≥~<>%*]",
    re.I,
)


def _axes(words):
    marks = [v for v in words if v.token in {"CL", "CLWEST", "CLEAST"}]
    ends = [v for v in words if v.token in _SUPPORTS]
    if not 2 <= len(marks) <= 64 or not 2 <= len(ends) <= 120:
        return
    for v in marks:
        x = v.cx if v.token == "CL" else v.left + (v.right - v.left) / 10
        h = v.height
        captions = [
            cap
            for cap in ends
            if -1.8 * h < cap.cx - x < 4.7 * h
            and abs(v.cy - cap.cy) < 1.55 * h
            and 0.56 < cap.height / h < 1.7
        ]
        if len(captions) == 1:
            yield x, v, captions[0]


def _spans(words, note, candidate):
    axes = sorted(_axes(words), key=lambda row: (row[0], row[1].cy))
    if len(axes) < 2:
        return
    for i, (start, a, left) in enumerate(axes[:-1]):
        row = [(x, b, end) for x, b, end in axes[i + 1 :] if abs(b.cy - a.cy) < a.height * 0.48]
        if not row:
            continue
        end, b, right = row[0]
        h = min(a.height, b.height)
        if not 7 < (end - start) / h < 99:
            continue
        if left.token in {"COLUMN", "PIER"} and left.token == right.token and len(axes) < 3:
            continue
        # The text centre can shift when APPROX shares the line. Check
        # the position of the complete group as well as the actual number.
        centre = (start + end) / 2
        matches = []
        for v in words:
            if not (
                abs(v.cx - centre) < 2 * h
                and -0.35 * h < v.cy - a.cy < 4 * h
                and 0.60 < v.height / h < 1.55
            ):
                continue
            m = _NUMBER.fullmatch(v.text)
            if not m:
                continue
            others = [
                w
                for w in words
                if w != v
                and abs(w.cy - v.cy) < 0.45 * h
                and max(v.left - w.right, w.left - v.right) < h
            ]
            if others and not (
                len(others) == 1
                and not m[2]
                and others[0].text in {"APPROX", "APPROX."}
                and v.right <= others[0].left
            ):
                continue
            caption = join([v, *others])
            if abs(centre - caption.cx) > 0.48 * h:
                continue
            if any(
                _UNCERTAIN.search(w.text)
                and abs(w.cy - caption.cy) < 1.7 * h
                and max(w.left - caption.right, caption.left - w.right) < 1.5 * h
                for w in words
            ):
                continue
            matches.append((m, v, caption))
        if len(matches) != 1:
            continue
        match, fig, label = matches[0]
        metres = match[1].endswith("m")
        if not metres and not (note and note["method"] == "layout" and note["unit"] == "mm"):
            continue
        below = sorted(
            (
                w
                for w in words
                if 0.45 * h < w.cy - fig.cy < h * 1.85 and abs(w.cx - centre) < 3.8 * h
            ),
            key=lambda w: w.left,
        )
        along = (
            [w.token for w in below] == ["ALONG", "CENTRELINE"]
            and abs(below[0].cy - below[1].cy) < h * 0.24
            and 0 <= below[1].left - below[0].right < h
            and abs(join(below).cx - centre) < 0.58 * h
        )
        if along and any(
            w not in below
            and abs(w.cy - below[0].cy) < 0.4 * h
            and max(w.left - below[-1].right, below[0].left - w.right) < 1.5 * h
            for w in words
        ):
            continue
        if (metres or below) and not along:
            continue
        approximate = "APPROX" in label.text
        item = candidate(
            "span",
            ("Approximate " if approximate else "") + "span between support axes",
            fig,
            match[1].removesuffix("m"),
            "m" if metres else "mm",
            "value" if metres else "sheet_note",
            "layout",
            note=None if metres else note,
            ref=join([left, a, b, right, label, *below]),
        )
        if item:
            path = " along centreline" if along else ""
            item["context"] = (
                f"{label.text}{path}. {left.text} to {right.text}. "
                "Verify both support axes and issue. Do not use as clear span."
            )
            yield item


def _overall(words, candidate, note):
    for v in words:
        if v.token not in {"OVERALL", "CLEAR"}:
            continue
        h = v.height
        names = [
            n
            for n in words
            if n.token in {"WIDTH", "LENGTH"}
            and abs(n.cy - v.cy) < 0.26 * h
            and 0 <= n.left - v.right < 0.8 * h
        ]
        if len(names) != 1 or (v.token == "CLEAR" and names[0].token != "WIDTH"):
            continue
        caption = join([v, names[0]])
        close = [
            w
            for w in words
            if 0.69 * h < v.cy - w.cy < 1.95 * h
            and abs(w.cx - caption.cx) < 0.52 * h
            and 0.7 < w.height / h < 1.4
            and re.fullmatch(r"[1-9]\d{3,5}", w.text)
        ]
        if len(close) != 1:
            continue
        fig = close[0]
        if any(
            w not in (v, names[0], fig)
            and -1.65 * h < w.cy - fig.cy < v.cy - fig.cy + 1.65 * h
            and max(caption.left - w.right, w.left - caption.right) < 1.5 * h
            for w in words
        ):
            continue
        item = candidate(
            names[0].token.lower(),
            caption.text.capitalize(),
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            ref=caption,
            note=note,
        )
        if item:
            yield item


def _square_widths(words, candidate, note):
    """Keep the asterisk and basis for cross-road offsets on skew bridges.

    An asterisk alone can refer to an exception or a provisional value.
    Accept the printed widths only with a unique, complete footnote.
    """
    stars = [w for w in words if w.text == "*"]
    figures = [w for w in words if re.fullmatch(r"[1-9]\d{3,4}\*", w.text)]
    if len(stars) != 1 or not 3 <= len(figures) <= 18:
        return
    anchor = stars[0]
    h = anchor.height
    body = [
        w
        for w in words
        if -0.3 * h <= w.cy - anchor.cy < 3.4 * h and -0.5 * h <= w.left - anchor.left < 24 * h
    ]
    body.sort(key=lambda w: (round((w.cy - anchor.cy) / h), w.left))
    mark = re.fullmatch(
        r"\* DIMENSIONS SHOWN ARE MEASURED SQUARE TO THE "
        r"([AMB]\d{1,4}) MAINLINE AND NOT SKEWED WITH THE STRUCTURE BELOW[.]?",
        " ".join(w.text for w in body),
    )
    if not mark or max(v.right for v in body) > anchor.left + 24 * h:
        return
    if max(v.cy for v in figures) - min(v.cy for v in figures) > 0.3 * h:
        return
    for fig in figures:
        if not 0.8 * h < fig.height < 1.2 * h or fig.cy > anchor.cy:
            continue
        terms = sorted(
            (
                n
                for n in words
                if abs(n.cx - fig.cx) < 4.4 * h and 0.7 * h < n.cy - fig.cy < 1.8 * h
            ),
            key=lambda n: n.left,
        )
        if not terms or len(terms) > 2:
            continue
        cap = join(terms)
        if (
            not re.fullmatch(
                r"(?:(?:(?:EAST|WEST|NORTH|SOUTH)BOUND )?CARRIAGEWAY|VERGE|CENTRAL RESERVE|FOOTWAY)",
                cap.text,
            )
            or abs(cap.cx - fig.cx) > 0.4 * h
        ):
            continue
        if any(
            n not in [fig, *terms]
            and -1.2 * h < n.cy - fig.cy < 2.6 * h
            and max(n.left - cap.right, cap.left - n.right) < h
            for n in words
        ):
            continue
        item = candidate(
            "width",
            cap.text.capitalize() + " (square to mainline)",
            fig,
            fig.text[:-1],
            "mm",
            "sheet_note",
            "layout",
            ref=cap,
            note=note,
        )
        if item:
            item["context"] = (
                f"{fig.text} measured square to the {mark[1]} mainline. "
                "Check the starred note before comparing with a skew dimension."
            )
            yield item


def labelled(words, tokens, note, candidate):
    if not tokens & (_STRUCTURES | {"CULVERT", "UNDERPASS"}):
        return
    if "ELEVATION" in tokens and tokens & _STRUCTURES:
        yield from _spans(words, note, candidate)
    if note and note["unit"] == "mm" and note["method"] == "layout" and "SECTION" in tokens:
        if sum(w.token in {"OVERALL", "CLEAR"} for w in words) <= 24:
            yield from _overall(words, candidate, note)
        yield from _square_widths(words, candidate, note)
