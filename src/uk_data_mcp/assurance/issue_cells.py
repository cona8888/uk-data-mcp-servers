"""Read complete title cells without treating legends or history as current status."""

from __future__ import annotations

import re

from .title_block import bbox, drawing_number, hit, join, lines, reliable, revision


def _text(row):
    return " ".join(v.text for v in row)


def _near(words, start, left, right, above, below):
    return [
        v
        for v in words
        if left < v.cx < right and -above * start.height < v.cy - start.cy < below * start.height
    ]


def explicit_issue(words, row, i, parts, stamp):
    """Return only visible, bounded headings, after testing for adverse wording."""
    h = stamp.height
    if stamp.left < 560 or stamp.cy < 510 or not 5 <= h < 30:
        return
    before = [v for v in row[:i] if stamp.left - v.right < 9 * h]
    after = [v for v in row[i + len(parts) :] if v.left - stamp.right < 3 * h]
    if any(
        v.token
        in {
            "NOT",
            "NO",
            "VOID",
            "PROPOSED",
            "REQUIRED",
            "DRAFT",
            "CANCELLED",
            "NON",
            "EXCEPT",
            "REVISED",
            "SUPERSEDED",
            "OBSOLETE",
            "WITHDRAWN",
        }
        for v in before + after
    ):
        return
    if stamp.text.startswith("("):
        # An existing-condition title can contain a parenthesised status.
        # Keep the source box on the actual wording, even within a long row.
        titles = [
            word
            for word in words
            if word.token == "TITLE"
            and stamp.left - 14 * h <= word.left < stamp.left
            and 0.5 * h < stamp.cy - word.cy < 2 * h
        ]
        if len(titles) != 1:
            return
        title = titles[0]
        line = [w for w in row if title.left - 2 * h <= w.cx <= stamp.right + 10 * h]
        if (
            3 <= len(line) <= 9
            and line[0].token == "EXISTING"
            and line[-1].token in {"PLANS", "PLAN", "ELEVATIONS", "SECTIONS", "LAYOUT"}
            and not any(
                w.token in {"PROPOSED", "NOT", "DRAFT", "AND", "OR", "REQUIRED"} for w in line
            )
            and all(b.left - a.right < h for a, b in zip(line, line[1:]))
            and all(abs(w.height - h) < 0.3 * h for w in line)
        ):
            return stamp, "As-built drawing title"
        return
    if after:
        if (
            len(after) != 1
            or after[0].token != "ISSUE"
            or h < 7
            or before
            or not 0 <= after[0].left - stamp.right < 0.9 * h
        ):
            return
        # A H&S handover heading has a second, centred line, unlike a
        # dated entry in a history table. Preserve any disclaimer separately.
        head = join([*parts, after[0]])
        below = [
            v
            for v in _near(words, head, head.left - 4 * h, head.right + 4 * h, 0, 1.9)
            if v.cy - head.cy > 0.75 * h and 0.75 * h < v.height < 1.3 * h
        ]
        if len(below) < 4 or len(below) > 7:
            return
        caption = join(sorted(below, key=lambda w: w.cx))
        if (
            caption.height < 1.45 * h
            and abs(caption.cx - head.cx) < h
            and re.fullmatch(
                r"for inclusion in (?:the )?(?:H&S|health and safety) file", caption.text, re.I
            )
        ):
            return head, "As-built handover mark"
        return
    prior = _near(words, stamp, stamp.left - 12 * h, stamp.right + 5 * h, 1.95, 0)
    prior = [v for v in prior if v.cy < stamp.cy - 0.6 * h]
    if (
        len(before) >= 2
        and before[-1].text in {"-", "–", "—"}
        and re.fullmatch(r"[A-Z][0-9]{1,2}", before[-2].text)
    ):
        code = before[-2]
        if stamp.left - code.right > 2 * h or (
            len(before) > 2 and code.left - before[-3].right < 0.85 * h
        ):
            return
        header = sorted(
            [v for v in prior if code.left - 2 * h < v.cx < stamp.right + 3 * h], key=lambda v: v.cx
        )
        if (
            len(header) == 3
            and header[0].token == "SUITABILITY"
            and header[1].text in {"&", "and"}
            and header[2].token == "DESCRIPTION"
            and join(header).height < 1.25 * h
        ):
            return stamp, "As-built suitability description"
        return
    if (
        not before
        or len(before) > 4
        or any(b.left - a.right > 1.15 * h for a, b in zip(before, [*before[1:], parts[0]]))
    ):
        return
    if not re.fullmatch(
        r"(?:elevations?|(?:ground|first|second|lower ground|upper ground) floor(?: plan)?|"
        r"(?:floor|site|roof|location|layout|drainage) plan|sections?)",
        _text(before),
        re.I,
    ):
        return
    if any(
        v.text.casefold() in {"drawing:", "title:"} and abs(before[0].left - v.left) < 0.75 * h
        for v in prior
    ):
        return stamp, "As-built drawing title"


def current_status(words, stamp):
    """Distinguish a filled Status cell from the same label in a revision-code key.

    Require a single current revision, its dated entry and a separate status
    on another row. A code or dated entry alone never supplies the status.
    """
    if stamp.cy < 740 or stamp.height < 7 or stamp.left < 600:
        return False
    if not any(
        w.text.lower() == "status:"
        and abs(w.cy - stamp.cy) < 0.48 * stamp.height
        and 0 < stamp.left - w.right < 9 * stamp.height
        for w in words
    ):
        return False
    if any(
        w.token
        and w != stamp
        and abs(w.cy - stamp.cy) < 0.55 * stamp.height
        and stamp.left - 2 * stamp.height < w.cx < stamp.right + 2 * stamp.height
        for w in words
    ):
        return False
    revisions = [
        v for v in words if v.token == "REVISION" and 15 < v.cy - stamp.cy < 110 and v.cx > stamp.cx
    ]
    if len(revisions) != 1:
        return False
    head = revisions[0]
    codes = [
        v
        for v in words
        if abs(v.left - head.left) < 8
        and 0 < v.cy - head.cy < 18
        and v.height >= head.height
        and revision(v.text)
    ]
    if len(codes) != 1 or not re.fullmatch(r"[A-Z]{1,3}\d{1,3}", codes[0].text):
        return False
    code = codes[0]
    key = [
        v
        for v in words
        if v.text == re.sub(r"\d+$", "#", code.text)
        and 0 < v.cy - code.cy < 35
        and abs(v.cx - code.cx) < 35
    ]
    if len(key) != 1:
        return False
    legend = sorted(
        [
            v
            for v in words
            if key[0].left <= v.left < key[0].left + 70
            and abs(v.cy - key[0].cy) < 0.55 * key[0].height
        ],
        key=lambda v: v.cx,
    )
    if not re.fullmatch(re.escape(key[0].text) + r" = AS[- ]?BUILT", _text(legend), re.I):
        return False
    # An empty tick box next to a word is not the selected status.
    if any(
        v.text in {"☐", "□", "[", "]", "[]", "○"}
        and abs(v.cy - stamp.cy) < stamp.height
        and stamp.left - 8 * stamp.height < v.cx < stamp.right + 3 * stamp.height
        for v in words
    ):
        return False
    entries = [
        v for v in words if v.text == code.text and v.left > 570 and 30 < stamp.cy - v.cy < 400
    ]
    if len(entries) != 1:
        return False
    start = entries[0]
    entry = sorted(
        [
            v
            for v in words
            if start.left <= v.left < start.left + 185 and abs(v.cy - start.cy) < 0.5 * start.height
        ],
        key=lambda v: v.cx,
    )
    return bool(
        re.fullmatch(
            re.escape(code.text) + r" \d{1,2}[-./]\d{1,2}[-./]\d{2,4} "
            r"AS[- ]?BUILT ISSUE(?: FOR [A-Za-z0-9 .-]+)?",
            _text(entry),
            re.I,
        )
    )


def qualification(words):
    """Return a limiting clause only when the actual wording is present."""
    if not any(
        v.token in {"GUARANTEE", "REPRODUCED", "INSTRUCTION", "CONSTRUCTION"} for v in words
    ):
        return
    fallback = None
    for start in [
        v
        for v in words
        if v.token in {"THIS", "AS", "ASBUILT", "CANNOT"}
        and v.cx > 540
        and v.cy > 365
        and reliable(v, 85)
    ][:50]:
        h = start.height
        nearby = [
            v
            for v in words
            if start.left - h * 18 < v.left < start.left + min(h * 42, 198)
            and -0.4 * h < v.cy - start.cy < 5.5 * h
            and 0.7 * h < v.height < 1.4 * h
            and v.token
        ]
        seq = []
        for n, row in enumerate(lines(nearby)):
            if not n:
                row = [v for v in row if v.left >= start.left]
            elif abs(row[0].left - start.left) > 1.5 * h and start.token != "CANNOT":
                break
            for k, v in enumerate(row):
                if k and v.left - row[k - 1].right > 2.6 * h:
                    break
                seq.append(v)
        tokens = " ".join(v.token for v in seq)
        for pattern, basis in (
            (
                r"CANNOT GUARANTEE THAT THIS DRAWING IS AN EXACT REPRESENTATION OF WHAT HAS BEEN BUILT\b",
                "representation_disclaimer",
            ),
            (
                r"THIS DRAWING IS ISSUED AS A RECORD OF THE LAST CONSTRUCTION ISSUE IT MUST BE READ IN CONJUNCTION WITH THE CONTRACTORS? AS ?BUILT INFORMATION\b",
                "construction_record",
            ),
            (
                r"AS ?BUILT DRAWING (?:HAS BEEN REPRODUCED )?AS PER (?:[A-Z0-9]{1,20} ){1,5}INFORMATION AND INSTRUCTION\b",
                "supplied_information",
            ),
        ):
            if m := re.match(pattern, tokens):
                excerpt = seq[: len(m[0].split())]
                if not all(reliable(v, 75) for v in excerpt):
                    continue
                note = join(excerpt)
                result = {"basis": basis, "bbox": bbox(note), "raw": note.text[:230]}
                if basis != "supplied_information":
                    return result
                fallback = result
    return fallback


def history_hint(words):
    """Locate a dated history entry without making it an issue or stamp finding."""
    if not any(w.token in {"ASBUILT", "BUILT"} and w.left > 535 for w in words):
        return
    for row in lines([v for v in words if v.left > 525 and v.cy > 425]):
        for i, date in enumerate(row[1:], 1):
            if not re.fullmatch(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", date.text):
                continue
            code = row[i - 1]
            if not revision(code.text) or date.left - code.right > 8 * date.height:
                continue
            nearby = [w for w in row[i + 1 : i + 12] if w.left - date.right < 125]
            if not nearby or not any(w.token in {"BUILT", "ASBUILT"} for w in nearby):
                continue
            # A standalone revision suffix is not enough. Retain the date
            # and entry as evidence, never as the title block's issue.
            for j, v in enumerate(nearby):
                if v.token == "ASBUILT" or (
                    j and v.token == "BUILT" and nearby[j - 1].token == "AS"
                ):
                    zone = join([code, date, *nearby[: j + 1]])
                    if (
                        zone.height < date.height * 1.7
                        and zone.right - zone.left < 160
                        and any(
                            w.token in {"REV", "REVISION"}
                            and abs(w.cx - code.cx) < 14
                            and 0 < abs(w.cy - code.cy) < 90
                            for w in words
                        )
                    ):
                        return {
                            "method": "layout",
                            "bbox": bbox(zone),
                            "confidence": None,
                            "review_required": True,
                            "label": "As-built wording in issue history only. Check the current status.",
                        }


def wrapped_reference(words):
    """Resolve a line-broken Full Document Reference against its component table."""
    headers = [v for v in words if v.token == "FULL" and v.top > 700 and v.left > 490]
    for start in headers[:8]:
        h = start.height
        panel = _near(words, start, start.left - 4, start.left + 235, 0.55, 12)
        if not 12 <= len(panel) <= 120:
            continue
        rows = lines(panel, tolerance=0.38)
        if not 5 <= len(rows) <= 10 or not _text(rows[0]).upper().startswith(
            "FULL DOCUMENT REFERENCE "
        ):
            continue
        if (
            abs(rows[1][0].left - start.left) > h
            or abs(rows[2][0].left - start.left) > h
            or not rows[2][0].text.startswith("-")
            or not 0.6 * h < rows[2][0].cy - rows[1][0].cy < 3 * h
        ):
            continue
        first = rows[1][0]
        cont = rows[2]
        if not 1 <= len(cont) <= 3 or not re.fullmatch(
            r"[A-Z0-9]+(?:-[A-Z0-9_]+){2,12}", first.text
        ):
            continue
        full = first.text + _text(cont)
        if (
            not re.fullmatch(r"[A-Z0-9_-]+(?: [A-Z0-9_-]+)?", full)
            or not drawing_number(full.replace(" ", "_"))
            or "-DR-" not in full
        ):
            continue
        # The second representation must agree character-for-character,
        # ignoring spaces used to lay out columns. Keep the printed spaces
        # in the full reference and never append an inferred revision.
        cols = " ".join(_text(row) for row in rows[3:]).upper().split()
        if not {"ORIGINATOR", "LEVEL", "TYPE", "ROLE", "NUMBER", "REVISION"} <= set(cols):
            continue
        revs = [v for v in panel if v.token == "REVISION"]
        if len(revs) != 1:
            continue
        label = revs[0]
        choices = [
            v
            for v in panel
            if 0.6 * h < v.cy - label.cy < 2.6 * h
            and v.left >= label.left - 2
            and v.left < label.right + 8
            and re.fullmatch(r"[A-Z]{1,3}\d{1,3}", v.text)
            and revision(v.text)
        ]
        if len(choices) != 1:
            continue
        code = choices[0]
        cells = [v for row in rows[3:] for v in row if v.height > 1.18 * h and v != code]
        if "".join(w.text for w in cells) != full.replace(" ", ""):
            continue
        yield hit(
            "drawing_id",
            join([first, *cont]),
            "Full document reference (two lines)",
            "layout",
            value=full,
        )
        yield hit("revision", code, "Revision", "layout")
