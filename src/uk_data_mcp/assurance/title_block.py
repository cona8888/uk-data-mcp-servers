"""Find the relationship between title-block labels and values on a rendered sheet.

Boxes are fractions of the displayed page in thousandths, with origin at top left.
No drawing identifiers, client templates or file names are used for matching.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import cached_property
from statistics import median


@dataclass(frozen=True)
class Word:
    text: str
    left: float
    top: float
    right: float
    bottom: float
    confidence: int | None = None

    @property
    def height(self):
        return self.bottom - self.top

    @property
    def cy(self):
        return (self.bottom + self.top) / 2

    @property
    def cx(self):
        return (self.left + self.right) / 2

    @cached_property
    def token(self):
        return re.sub("[^A-Z0-9]", "", self.text.upper())


def join(words, sep=" "):
    conf = [w.confidence for w in words if w.confidence is not None]
    return Word(
        sep.join(w.text for w in words),
        min(w.left for w in words),
        min(w.top for w in words),
        max(w.right for w in words),
        max(w.bottom for w in words),
        min(conf) if conf else None,
    )


def lines(words, *, tolerance=0.61):
    """Group by vertical centre. Ignore isolated specks when estimating the baseline."""
    rows = []
    # Match compatible baselines, not just the preceding item in the PDF.
    # Tall symbols on the plan must not fuse two lines of smaller lettering.
    for w in sorted(words, key=lambda t: (t.cy, t.left)):
        for row in reversed(rows[-8:]):
            anchor = row[0]
            if w.cy - anchor.cy <= max(0.65, tolerance * min(anchor.height, w.height)) and max(
                anchor.height, w.height
            ) <= 2.6 * min(anchor.height, w.height):
                row.append(w)
                break
        else:
            rows.append([w])
    return [sorted(row, key=lambda w: w.left) for row in rows]


def words_from_glyphs(chars, aspect, *, spacing=0.16, tolerance=0.61):
    """Reconstruct runs without trusting the PDF content stream's reading order."""
    out = []
    for row in lines(chars, tolerance=tolerance):
        run = []
        gap = max(0.15, median(w.height for w in row) * aspect * spacing)
        for w in row:
            if run and w.left - run[-1].right > gap:
                out.append(join(run, ""))
                run = []
            run.append(w)
        if run:
            out.append(join(run, ""))
    return out


HEADINGS = frozenset(
    """
    scale status title sheet sheets size original copyright notes client contract
    name originator location number drawing drawings drawingno drawingnumber drawingid
    revision rev revno revisions issue purpose suitability stage project code reference
    ref no id nr drg dwg date drawn checked designed approved authorised description
    plan details amendments amendment by chk check app appd drn chkd type role volume
    zone level file cad for pin north england revisionno suit purposeofissue
    history schedule log table changes change
    """.split()
)


def heading(value):
    token = re.sub(r"[^a-z0-9]", "", value.casefold())
    if token in HEADINGS:
        return True
    if not token.isalpha() or len(token) > 80:
        return False
    # Extraction may remove whitespace between two or more table headings.
    # Dynamic programming bounds the work even for a long row of short labels.
    ends = {0}
    for i in range(len(token)):
        if i in ends:
            ends.update(i + len(part) for part in HEADINGS if token.startswith(part, i))
    return len(token) in ends


def revision(value):
    return bool(
        not heading(value)
        and re.fullmatch(
            r"(?:[A-Z]{1,2}|[A-Z]{0,3}\d{1,3}(?:\.\d{1,2})?[A-Z]?|\d{1,2}[A-Z])", value, re.ASCII
        )
        and value
        not in {
            "NA",
            "BY",
            "OF",
            "TO",
            "AS",
            "AT",
            "ON",
            "OR",
            "IN",
            "DO",
            "IS",
            "NO",
            "UK",
            "UP",
            "MM",
        }
    )


def drawing_number(value):
    if (
        not 3 <= len(value) <= 80
        or heading(value)
        or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_./-]*[A-Za-z0-9](?:\([A-Z0-9]{1,3}\))?", value, re.ASCII
        )
    ):
        return False
    if re.fullmatch(
        r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}|\d+\.\d+|\d+(?:mm|cm|km|m)|[Aa]\d", value, re.I
    ):
        return False
    return bool(re.search(r"\d", value) and (len(value) >= 5 or re.search("[A-Za-z]", value)))


def bbox(w):
    return [max(0, min(1000, round(v))) for v in (w.left, w.top, w.right, w.bottom)]


def hit(name, word, label, method, *, value=None):
    return {
        "key": name,
        "value": value or word.text,
        "label": label,
        "method": method,
        "bbox": bbox(word),
        "confidence": word.confidence,
    }


def anchors(words):
    """Find the headings in this page's own coordinate system."""
    ids, revs, status = [], [], []
    for row in lines(words):
        for i, w in enumerate(row):
            norm = w.token
            if norm.startswith(("DRAWING", "DWG", "DRG")) and i:
                # A note saying "refer to drawing no." can be in the same
                # corner as the title. It identifies another document.
                prior = row[i - 1]
                if w.left - prior.right <= max(6, w.height * 1.6) and (
                    prior.token in {"SEE", "REFER", "PER", "TO", "WITH", "FROM", "RELATED"}
                    or prior.token == "ON"
                    and i > 1
                    and row[i - 2].token in {"SHOWN", "SEE"}
                ):
                    continue
            following = (
                row[i + 1]
                if i + 1 < len(row) and row[i + 1].left - w.right <= max(7, w.height * 1.6)
                else None
            )
            if norm in {"REV", "REVISION", "REVNO", "REVISIONNO", "REVISIONNUMBER"}:
                revs.append(w)
            if norm in {"STATUS", "SUITABILITY", "STAGE", "PURPOSE", "DESIGNSTAGE"}:
                status.append(w)
            if norm in {
                "DRAWINGNO",
                "DRAWINGNUMBER",
                "DRAWINGID",
                "DWGNO",
                "DRGNO",
                "DWGNUMBER",
                "DRGNUMBER",
                "DRAWINGREF",
                "DWGID",
            }:
                ids.append(w)
            elif norm in {
                "DRAWING",
                "DRAWINGFIGURE",
                "DWG",
                "DRG",
                "DRWG",
                "DRAWINGN",
                "DRAWI",
                "ORG",
            }:
                if following and following.token in {"NO", "N0", "ID", "NUMBER", "REF", "NR"}:
                    if norm == "ORG" and (w.confidence is None or not i):
                        continue
                    if (
                        norm == "DRAWINGFIGURE"
                        and i
                        and row[i - 1].text.isupper()
                        and w.left - row[i - 1].right < w.height
                    ):
                        ids.append(join([row[i - 1], w, following]))
                        continue
                    ids.append(
                        join([row[i - 1], w, following] if norm == "ORG" else [w, following])
                    )
                elif norm in {"DRAWING", "DRAWI"} and w.confidence is not None and w.top > 800:
                    # A clipped scan label must be corroborated by a revision column below.
                    ids.append(w)
    return ids, revs, status


def _one_row(words, headers):
    """Some footers put all seven codes across a single row, separated by rules."""
    if sorted(headers, key=lambda w: w.left) != headers:
        return
    top = min(x.cy for x in headers)
    bottom = max(x.cy for x in headers)
    height = median(x.height for x in headers)
    if bottom - top >= height:
        return
    candidates = [
        x
        for x in words
        if bottom + height * 0.45 < x.cy < bottom + height * 2.8
        and x.height >= 0.7 * height
        and re.fullmatch("[A-Z0-9_-]{1,32}", x.text)
        and not heading(x.text)
        and reliable(x, 65)
    ]
    if not 3 <= len(candidates) <= 8:
        return
    if max(x.cy for x in candidates) - min(x.cy for x in candidates) > height * 0.6:
        return
    cells = [[] for _ in headers]
    for word in sorted(candidates, key=lambda w: w.left):
        bits = word.text.split("-")
        if any(not bit for bit in bits):
            return
        # Dividers sometimes touch the text in the OCR stream. Only split at a
        # visible separator, with one resulting value per labelled column.
        matching = [i for i, v in enumerate(headers) if word.left - 3 <= v.cx <= word.right + 3]
        if len(bits) > 1:
            if len(bits) != len(matching):
                return
            for i, bit in zip(matching, bits, strict=True):
                cells[i].append(replace(word, text=bit))
        else:
            ix = min(range(7), key=lambda i: abs(headers[i].cx - word.cx))
            if abs(headers[ix].cx - word.cx) > max(30 if ix == 3 else 18, word.right - word.left):
                return
            cells[ix].append(word)
    if len(cells[3]) == 2:
        left, right = cells[3]
        if 0 < right.left - left.right < height:
            cells[3] = [join(cells[3])]
    if any(len(cell) != 1 for cell in cells):
        return
    return [cell[0] for cell in cells]


def _component_code(parts):
    if not parts or not re.search(r"\d", parts[0].text) or not parts[-1].text.isdigit():
        return
    composed = join(parts, "-")
    if drawing_number(composed.text.replace(" ", "_")):
        return composed


def segmented(words):
    """Read a divided number only when all seven component headers and codes exist."""
    words = [
        replace(w, text=w.text.strip("-")) for w in words if w.text.strip("-") and reliable(w, 45)
    ]
    labels = [
        {"PIN", "PROJECT", "PROJECTID", "SCHEME"},
        {"ORIGINATOR"},
        {"VOLUME", "VOLUMESYSTEM", "ZONE"},
        {"LOCATION", "LEVEL"},
        {"TYPE"},
        {"ROLE"},
        {"NUMBER"},
    ]
    headers = []
    for alternatives in labels:
        match = [
            w
            for w in words
            if w.token in alternatives
            or (w.confidence is not None and "LOCATION" in alternatives and w.token == "OCATION")
        ]
        if len(match) != 1:
            return
        headers.append(match[0])
    if max(w.cy for w in headers) - min(w.cy for w in headers) < median(w.height for w in headers):
        return _component_code(_one_row(words, headers))
    if max(w.cy for w in headers[:3]) >= min(w.cy for w in headers[3:]):
        return
    parts = []
    for group in (headers[:3], headers[3:]):
        if group != sorted(group, key=lambda w: w.left):
            return
        # On some sheets the lower four labels are printed below the codes.
        # Require all four to agree on direction and never recycle the first row.
        options = []
        for direction in (1,) if len(group) == 3 else (1, -1):
            row = []
            for i, w in enumerate(group):
                limit = group[i + 1].left if i + 1 < len(group) else 1000
                candidates = [
                    x
                    for x in words
                    if (w.left - 3 if i else min(w.left - 3, headers[0].left - 30)) <= x.cx < limit
                    and 0.45 * w.height
                    < (x.cy - w.cy) * direction
                    < max(
                        2.7 * w.height,
                        2.2 * min(x.height, 1.6 * w.height) if w.confidence is not None else 0,
                        7,
                    )
                    and (len(group) != 3 or x.cy < min(v.cy for v in headers[3:]))
                    and (not parts or x.cy > max(v.cy for v in parts) + w.height * 0.5)
                    and re.fullmatch("[A-Z0-9][A-Z0-9_]{0,21}", x.text)
                    and not heading(x.text)
                ]
                if len(candidates) == 2 and i == 0 and len(group) == 4:
                    # A tiny plan annotation can overlap the left edge of the title block.
                    # Exclude it only when the larger text agrees with the other code cells.
                    a, b = sorted(candidates, key=lambda q: q.left)
                    if a.left < w.left and a.height < 0.6 * b.height and b.left >= w.left:
                        peers = [
                            v
                            for v in words
                            if group[1].left <= v.cx < 1000
                            and abs(v.cy - b.cy) < b.height * 0.35
                            and abs(v.height - b.height) < b.height * 0.25
                        ]
                        if len(peers) >= 3:
                            candidates = [b]
                if len(candidates) == 2 and i == 0 and len(group) == 4:
                    # A location may include a space. It still has to be a single cell.
                    a, b = sorted(candidates, key=lambda q: q.left)
                    if (
                        0 < b.left - a.right < max(a.height, b.height)
                        and abs(a.cy - b.cy) < min(a.height, b.height) * 0.4
                        and min(a.height, b.height) >= 0.7 * max(a.height, b.height)
                        and a.left >= w.left - 20
                        and b.right < limit
                    ):
                        candidates = [join([a, b])]
                if len(candidates) != 1:
                    break
                row.append(candidates[0])
            if len(row) == len(group) and max(x.cy for x in row) - min(x.cy for x in row) < max(
                w.height for w in group
            ):
                options.append(row)
        if len(options) != 1:
            return
        parts.extend(options[0])
    return _component_code(parts)


def near_words(anchor, words, limit):
    """Values normally sit below the label or to its right in the same cell."""
    x, y = anchor.left, anchor.cy
    for w in words:
        if w is anchor or w.cx >= limit or w.right <= x - 4:
            continue
        distance = w.cy - y
        if (
            w.left >= x - 6
            and 0.45 * anchor.height < distance <= max(21, anchor.height * 4.8)
            and w.left - x <= max(50, anchor.height * 6)
        ):
            yield w
        elif (
            abs(distance) < max(anchor.height, w.height) * 0.56
            and -1.5 <= w.left - anchor.right <= 38
        ):
            yield w


def reliable(w, threshold):
    return w.confidence is None or w.confidence >= threshold


def _pick(choices):
    """Keep tied or inconsistent alternatives for the caller to withhold."""
    by_text = {}
    for w in choices:
        by_text.setdefault(w.text, w)
    return list(by_text.values())


def _status_choice(words, stamp):
    # A column or row of issue options needs a human to read its tick or highlight.
    alternatives = {
        "PRELIMINARY",
        "DETAILED",
        "FEASIBILITY",
        "CONCEPT",
        "CONSTRUCTION",
        "TENDER",
        "DRAFT",
        "PROPOSED",
        "APPROVAL",
        "COMMENT",
        "INFORMATION",
        "COSTING",
    }
    # OCR often renders an empty checkbox as O, 0, or a copyright
    # symbol. Several aligned boxes are evidence of a form even if the
    # neighbouring option labels are illegible or a tick is visible.
    squares = {"□", "☐", "☑", "☒", "■"}
    boxes = [
        v
        for v in words
        if (v.text in squares or (v.confidence is not None and v.text in {"O", "0", "©", "o", "@"}))
        and 0.45 < v.height / stamp.height < 1.9
        and abs(v.cy - stamp.cy) < max(16, 2.5 * stamp.height)
        and abs(v.cx - stamp.left) < 105
    ]
    if any(
        v.text in squares
        and abs(v.cy - stamp.cy) < stamp.height * 0.65
        and -1 <= stamp.left - v.right < max(6, stamp.height)
        for v in boxes
    ) or any(
        abs(v.cy - stamp.cy) < stamp.height * 0.55
        and -1 <= stamp.left - v.right < max(6, stamp.height)
        and any(
            other != v
            and abs(other.cy - v.cy) < stamp.height * 0.6
            and abs(other.left - v.left) > stamp.height * 2
            for other in boxes
        )
        for v in boxes
    ):
        return True
    # A vertically centred stack of choices may have very different
    # left edges. Look for two aligned alternatives in the same column.
    # A single remote issue entry must not hide a separate record mark.
    stacked = [
        w
        for w in words
        if w.token in alternatives
        and reliable(w, 60)
        and 0.65 < w.height / stamp.height < 1.45
        and abs(w.cx - stamp.cx) <= 1.25 * stamp.height
        and 0.62 < abs(w.cy - stamp.cy) / stamp.height < 2.65
    ]
    if len({w.token for w in stacked}) >= 2 and any(
        abs(a.cy - b.cy) >= 0.6 * stamp.height for a in stacked[:8] for b in stacked[:8]
    ):
        return True
    return any(
        w.token in alternatives
        and reliable(w, 55)
        and (
            (abs(stamp.left - w.left) < 15 and abs(stamp.cy - w.cy) < 28)
            or (abs(stamp.cy - w.cy) < 5 and abs(stamp.left - w.left) < 95)
        )
        for w in words
    )


STAMP = {"ASBUILT", "ASBUILTS", "ASCONSTRUCTED"}
BUILT = {"BUILT", "BUILTS", "CONSTRUCTED"}
_REQUEST = {
    "REQUIRED",
    "REQUIREMENT",
    "REQUIREMENTS",
    "REQUEST",
    "REQUESTED",
    "BRIEF",
    "SPECIFICATION",
    "SPECIFICATIONS",
    "SCOPE",
    "PROPOSED",
    "DRAFT",
    "NOT",
    "VOID",
    "CANCELLED",
    "SUPERSEDED",
    "WITHDRAWN",
    "OBSOLETE",
}


def _stamp_words(row, i):
    w = row[i]
    # Do not turn the end of a path or a sentence into a stamp.
    if re.fullmatch(r"as[-‐‑–— ]?(?:builts?|constructed)", w.text, re.I):
        return [w]
    if w.token == "AS" and i + 1 < len(row):
        end = i + 1
        if row[end].text in {"-", "–", "—", "‑"} and end + 1 < len(row):
            end += 1
        if (
            re.fullmatch(r"builts?|constructed", row[end].text, re.I)
            and row[end].left - w.right <= max(8, 1.35 * w.height)
            and w.text.upper().rstrip("-–—‑") == "AS"
        ):
            return row[i : end + 1]
    return []


def _record_heading(row, i, parts, stamp, words):
    """Recognise a self-contained issue mark or an explicitly titled record survey."""
    if stamp.height < 8 or not reliable(stamp, 82):
        return
    before, after = row[:i], row[i + len(parts) :]
    if (
        before
        and before[-1].token == "ISSUED"
        and reliable(before[-1], 85)
        and 0 <= stamp.left - before[-1].right <= stamp.height
        and 0.72 < before[-1].height / stamp.height < 1.35
        and not any(q.token and 0 <= q.left - stamp.right < 1.6 * stamp.height for q in after)
    ):
        mark = join([before[-1], *parts])
        # Check negation, qualifiers, and revision-table entries to the left
        # of the whole phrase. An incomplete crop is checked separately.
        if not any(
            q.token
            and (
                (
                    abs(q.cy - mark.cy) < 0.7 * mark.height
                    and -1 <= mark.left - q.right < max(32, 3 * mark.height)
                )
                or (
                    q.token in {"NOT", "NO", "VOID", "CANCELLED", "DRAFT", "PROPOSED"}
                    and mark.left - 5 <= q.cx <= mark.right + 5
                    and -0.2 * mark.height <= mark.top - q.bottom < mark.height
                )
            )
            for q in words
        ):
            return mark
    if (
        len(before) >= 2
        and [w.token for w in before[-2:]] == ["DRAWING", "TITLE"]
        and 0 <= stamp.left - before[-1].right < stamp.height
        and before[-1].left - before[-2].right < stamp.height
        and len(after) >= 1
        and after[0].token in {"STORM", "FOUL", "WATER", "DRAINAGE", "TOPOGRAPHICAL", "SURVEY"}
        and 0 <= after[0].left - stamp.right < stamp.height
        and all(reliable(w, 82) for w in before[-2:] + after[:1])
    ):
        # Only an explicit survey title is enough. A brief asking for a
        # future as-built drawing, or a reference to one, is not evidence.
        # Check the rest of the title, including a qualifier after a long
        # survey name or on the next line. A fixed crop after "built" can
        # cut off the word "required".
        title = [
            v
            for v in words
            if before[-2].left - 3 <= v.left <= stamp.right + max(125, 14 * stamp.height)
            and -0.6 * stamp.height <= v.cy - stamp.cy <= 2.3 * stamp.height
        ]
        if any(v.token == "SURVEY" and reliable(v, 82) for v in title) and not any(
            v.token in _REQUEST or v.token == "FOR" for v in title
        ):
            return stamp


def _record_note(row, i, parts, stamp, words):
    """Keep the basis of a record drawing attached to its printed mark.

    Read complete statements in the same panel. A reference to an as-built,
    history entry or instruction to submit one does not qualify.
    """
    h = stamp.height
    if h < 4 or not reliable(stamp, 85) or stamp.left < 490:
        return
    if any(
        v.text in {"□", "☐", "☑", "☒", "■"} and -1 <= stamp.left - v.right < max(6, h)
        for v in row[:i]
    ):
        return
    if any(v.token and -1 <= stamp.left - v.right < max(16, h * 2) for v in row[:i]):
        return
    if stamp.confidence is None and h >= 9:
        # A large heading over much smaller disclaimers often describes
        # design intent. Keep the qualification with the mark even if a
        # distant revision table also contains a list of status words.
        below = [
            q
            for q in words
            if stamp.left - 3 <= q.left < stamp.right + 150
            and 0.45 * h < q.cy - stamp.cy < 2.7 * h
            and 0.19 * h <= q.height <= 0.60 * h
            and q.token
        ]
        if 9 <= len(below) <= 80:
            note = [q for group in lines(below) for q in group]
            if (
                " ".join(q.token for q in note[:9])
                == "THE TERM AS BUILT MEANS AS INTENDED FOR CONSTRUCTION"
                and abs(note[0].left - stamp.left) < 3
                and not any(
                    q.token in _REQUEST | {"NOT", "NO", "VOID", "DRAFT", "SUPERSEDED"}
                    and -h < stamp.top - q.bottom < h
                    and stamp.left - 2 * h < q.cx < stamp.right + 2 * h
                    for q in words
                )
            ):
                clause = join(note[:9])
                return {"basis": "design_intent", "bbox": bbox(clause), "raw": clause.text}
    # A smaller note can be centred below a large mark. The panel can also
    # start with a small "AS BUILT DRAWING" heading and a full-width note.
    area = [
        v
        for v in words
        if stamp.left - min(36, 3.2 * h) <= v.left <= stamp.right + 150
        and -0.45 * h <= v.cy - stamp.cy <= 5.5 * h
        and 0.28 <= v.height / h <= 1.6
    ]
    if len(area) > 90:
        return
    text = []
    for r in lines(area):
        # A note in the next column can share exactly the same baseline.
        for n, v in enumerate(r):
            if n and v.left - r[n - 1].right > 2.5 * h:
                break
            if v.token:
                text.append(v)
    if not text or text[0] != parts[0]:
        return
    tokens = " ".join(v.token for v in text)
    basis = None
    pattern = (
        r"AS ?BUILT DRAWING THIS DRAWING IS THE FINAL CONSTRUCTION ISSUE "
        r"AND DOES NOT PURPORT TO BE A SURVEY (?:RECORD )?OF THE WORKS AS CONSTRUCTED\b"
        r"|AS ?BUILT THIS DRAWING IS BADGED AS ?BUILT IT IS A REISSUE "
        r"OF THE LATEST CONSTRUCTION ISSUE IT IS NOT A RESURVEY DRAWING "
        r"OF ALL OR PARTS OF THE WORKS\b"
    )
    if match := re.match(pattern, tokens):
        basis = "survey_disclaimer"
    elif match := re.match(
        r"AS ?BUILT DRAWING (?:BASED ON|(?:DRAWING )?REFLECTS AS ?BUILT) "
        r"INFORMATION (?:PROVIDED|SUPPLIED) BY THE CONTRACTOR"
        r"( NOT AS ?BUILT (?:TOPOGRAPHICAL )?SURVEY INFORMATION)?\b",
        tokens,
    ):
        basis = "contractor_survey_disclaimer" if match[1] else "contractor"
    if not basis:
        return
    excerpt = text[: len(match[0].split())]
    if any(not reliable(v, 70) for v in excerpt):
        return
    # Don't extend into another issue row, accept a cropped negation,
    # or turn a wrapped cancellation into a record.
    if any(
        v not in excerpt
        and v.token in _REQUEST | {"NO", "NON", "PRELIMINARY", "FOR"}
        and stamp.left - 2.2 * h <= v.left <= stamp.right + 3 * h
        and -1.65 * h < v.cy - stamp.cy <= 2.1 * h
        for v in words
    ):
        return
    note = join(excerpt)
    return {"basis": basis, "bbox": bbox(note), "raw": note.text[:220]}


def contractor_disclaimer(words):
    """Find an explicit limitation away from the mark. Never sets status."""
    if not any(v.token == "INDEPENDENTLY" for v in words):
        return
    # Allow a short project reference between THE and CONTRACTOR. Require
    # an unbroken clause and confidence in the negation, not in that name.
    for start in [v for v in words if v.token == "THIS" and reliable(v, 85)][:30]:
        block = [
            v
            for v in words
            if start.left - 4 < v.left < start.left + 190
            and -0.55 < (v.cy - start.cy) / start.height <= 5
            and 0.4 < v.height / start.height < 2.2
            and v.token
        ]
        if not 19 <= len(block) <= 90:
            continue
        seq = []
        for row in lines(block):
            if abs(row[0].left - start.left) > 6:
                break
            for i, v in enumerate(row):
                if i and v.left - row[i - 1].right > 2.5 * start.height:
                    break
                seq.append(v)
        tokens = " ".join(v.token for v in seq)
        found = re.match(
            r"(THIS DRAWING HAS BEEN PRODUCED FROM AS ?BUILT INFORMATION RECEIVED FROM THE )"
            r"((?:[A-Z0-9]{1,14} ){0,7})"
            r"(CONTRACTOR AND HAS NOT BEEN INDEPENDENTLY VERIFIED)\b",
            tokens,
        )
        if not found:
            continue
        excerpt = seq[: len(found[0].split())]
        if any(not reliable(v, 75) for v in excerpt[: len(found[1].split())] + excerpt[-7:]):
            continue
        note = join(excerpt)
        return {
            "basis": "contractor_verification_disclaimer",
            "bbox": bbox(note),
            "raw": note.text[:230],
        }


def _second_title_line(words, stamp):
    """A proposed *subject* above a separate record line in a labelled title."""
    h = stamp.height
    above = [
        v
        for v in words
        if 0.75 < (stamp.cy - v.cy) / h < 1.75
        and abs(v.left - stamp.left) <= 85
        and reliable(v, 88)
    ]
    for group in lines(above):
        for q in range(len(group) - 2):
            a, b, c = group[q : q + 3]
            if (
                a.token == "TITLE"
                and b.token == "PROPOSED"
                and c.token in {"DRAINAGE", "LAYOUT", "ROAD", "SITE", "HIGHWAY", "WORKS"}
                and abs(b.left - stamp.left) < max(1.5, h / 2)
                and 0 < b.left - a.right < 3 * h
                and 0 < c.left - b.right < h
            ):
                return True
    return False


def _isolated_record_title(words, row, i, parts, stamp):
    """A short subject title below the notes, inside an identifiable title block."""
    if stamp.top < 620 or stamp.left < 620 or stamp.height < 7 or not reliable(stamp, 90):
        return False
    h = stamp.height
    if any(w.token and -1 < stamp.left - w.right < 4 * h for w in row[:i]):
        return False
    after = [w for w in row[i + len(parts) :] if w.left <= stamp.right + 10 * h and w.token]
    if not after or not re.fullmatch(
        r"(?:SECTION|SECTIONS|SURVEY|ELEVATIONS|(?:STREETLIGHTING|LIGHTING|DRAINAGE|DUCTING|"
        r"LANDSCAPING|ROAD|HIGHWAY|CABLE|SERVICES) LAYOUT)",
        " ".join(w.token for w in after),
    ):
        return False
    if not 0 <= after[0].left - stamp.right <= h or not reliable(join(after), 88):
        return False
    if any(abs(w.height / h - 1) > 0.30 for w in after):
        return False
    # A brief, legend or reference to another sheet cannot establish status.
    area = [v for v in words if stamp.left - 60 <= v.left <= after[-1].right + 50]
    if any(
        v.token
        in _REQUEST
        | {
            "DRAFT",
            "PROPOSED",
            "SUPERSEDED",
            "TENDER",
            "REQUIRED",
            "NOT",
            "VOID",
            "CANCELLED",
            "REFERENCE",
            "FOR",
            "EXAMPLE",
            "PLEASE",
            "PROVIDE",
            "ISSUE",
            "LEGEND",
            "REQUEST",
            "REQUIREMENTS",
            "PRELIMINARY",
            "SUBMIT",
            "PENDING",
            "EXCEPT",
            "FUTURE",
        }
        and abs(v.cy - stamp.cy) <= 2.95 * h
        for v in area
    ):
        return False
    nearby = {v.token for v in area if 0 < v.cy - stamp.cy < 310 and reliable(v, 85)}
    return bool(
        {"DWG", "NO", "REV"} <= nearby
        or {"DRAWING", "STATUS", "REVISION"} <= nearby
        or {"DRAWING", "NUMBER", "REVISION"} <= nearby
        or (
            after[0].token == "SURVEY"
            and stamp.top >= 740
            and stamp.left >= 795
            and stamp.height >= 10
            and bool({"A0", "A1", "A2", "A3", "A4"} & nearby)
            and any(
                re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", v.text) and 0 < v.cy - stamp.cy < 145
                for v in area
            )
            and not any(
                w.token
                and abs(w.cy - stamp.cy) < h * 0.7
                and w.left >= stamp.left - 40
                and w not in [*parts, *after]
                for w in area
            )
        )
    )


def _subject_title(words, row, i, parts, stamp):
    """An explicit drawing title ending in 'as builts', with no following instruction."""
    if _labelled_description(words, row, i, parts, stamp):
        return True
    if _isolated_record_title(words, row, i, parts, stamp):
        return True
    if not i or row[i - 1].token not in {"DRAINAGE", "SURVEY", "HIGHWAY", "DRAIN", "WATER"}:
        return False
    subject = row[i - 1]
    if (
        stamp.height < 5
        or stamp.top < 610
        or not reliable(stamp, 88)
        or not reliable(subject, 87)
        or not 0 < stamp.left - subject.right < stamp.height
        or any(v.token and 0 <= subject.left - v.right < stamp.height * 1.7 for v in row[: i - 1])
        or any(
            v.token and 0 <= v.left - stamp.right < stamp.height * 2 for v in row[i + len(parts) :]
        )
    ):
        return False
    context = [
        v
        for v in words
        if subject.left - 15 < v.left < stamp.right + 45
        and abs(stamp.cy - v.cy) <= 3 * stamp.height
    ]
    if any(
        v.token in _REQUEST | {"FOR", "PLEASE", "SUBMIT"}
        or v.token == "NO"
        and not v.text.endswith((".", ":"))
        for v in context
    ):
        return False
    for group in lines(context):
        for a, b in zip(group, group[1:]):
            if (
                a.token == "DRAWING"
                and b.token == "TITLE"
                and 0 < stamp.cy - a.cy < 2.7 * stamp.height
                and abs(a.left - subject.left) < 6
                and reliable(a, 83)
                and reliable(b, 83)
            ):
                return True
    return False


def _labelled_description(words, row, i, parts, stamp):
    """Only beneath a complete heading in the lower title block, away from revision text."""
    h = stamp.height
    if h < 5 or stamp.top < 640 or stamp.left < 580 or not reliable(stamp, 88):
        return False
    before = [v for v in row[:i] if v.token and stamp.left - v.right < h * 4]
    after = [v for v in row[i + len(parts) :] if v.token and v.left - stamp.right < h * 9]
    # Section number followed by a mark, or the named subject of a record.
    if (
        len(before) == 1
        and re.fullmatch(r"[S$]\d{2,3}", before[0].text, re.I)
        and reliable(before[0], 85)
        and 0 <= stamp.left - before[0].right < h
        and not after
    ):
        x = before[0].left
        headers = {"DRAWINGDETAIL", "DRAWINGTITLE"}
    elif (
        not before
        and after
        and after[0].token
        in {
            "SURCHARGE",
            "DRAINAGE",
            "RETAINING",
            "FOUL",
            "ROAD",
            "BRIDGE",
            "CULVERT",
            "LAYOUT",
            "OUTBUILDING",
            "ELEVATIONS",
            "MANHOLE",
        }
        and 0 <= after[0].left - stamp.right < h
        and reliable(after[0], 87)
    ):
        x = stamp.left
        headers = {"DESCRIPTION", "DRAWINGTITLE"}
    else:
        return False
    context = [
        v
        for v in words
        if x - 24 <= v.left <= stamp.right + max(136, h * 16)
        and -2.8 * h < v.cy - stamp.cy <= 2.5 * h
    ]
    if any(
        v.token
        in _REQUEST
        | {
            "NOT",
            "DRAFT",
            "CANCELLED",
            "VOID",
            "PROPOSED",
            "FOR",
            "PRELIMINARY",
            "DATE",
            "BY",
            "SUBMIT",
            "PROVIDE",
            "FUTURE",
            "REFERENCE",
            "EXAMPLE",
            "SUPERSEDED",
        }
        for v in context
    ):
        return False
    above = [
        v
        for v in context
        if 0.65 * h < stamp.cy - v.cy < 2.6 * h and -2.25 * h < v.left - x < 5 * h
    ]
    for group in lines(above):
        for j, v in enumerate(group):
            if -2 <= x - v.left < 2.25 * h and reliable(v, 85):
                if v.token in headers:
                    return True
                if (
                    j + 1 < len(group)
                    and v.token + group[j + 1].token in headers
                    and 0 <= group[j + 1].left - v.right < h
                    and reliable(group[j + 1], 85)
                ):
                    return True
    # Some CAD exports use outlines for all the printed headings. Only
    # accept a short, centred title over a full serial, scale and date.
    if (
        stamp.confidence is not None
        or stamp.left < 760
        or stamp.top < 840
        or before
        or " ".join(w.token for w in after) not in {"DRAINAGE", "MANHOLE SCHEDULE"}
    ):
        return False
    line = join(parts + after)
    panel = [v for v in words if abs(v.cx - line.cx) < 92 and -6.8 * h < v.cy - line.cy < 12 * h]
    if any(
        v.token
        in _REQUEST | {"NOT", "NO", "FOR", "PROPOSED", "DRAFT", "EXAMPLE", "REVISION", "FUTURE"}
        for v in panel
    ):
        return False
    lower = [v for v in panel if 1.5 * h < v.cy - line.cy]
    return (
        any(
            re.fullmatch(r"\d{3,8}/[A-Z]{1,5}/[A-Z]{1,5}\d{2,6}", v.text)
            and 1.5 * h < v.cy - line.cy < 4.2 * h
            for v in lower
        )
        and any(re.fullmatch(r"1:\d{2,5}", v.text) for v in lower)
        and any(re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", v.text) for v in lower)
        and any(
            abs(join(r).cx - line.cx) < 2 * h and len(r) >= 2
            for r in lines([v for v in panel if 2 * h < line.cy - v.cy < 6.5 * h])
        )
    )


def status_hits(words, labels, method, *, framed=False):
    from .issue_cells import current_status, explicit_issue

    found = []
    # A form can have both a checklist and a larger, separate record mark.
    # Never read the option itself as selected, even when its text is large.
    options = [w for w in words if w.token in STAMP and _status_choice(words, w)]
    # Small, low-confidence flecks under scan lettering can split a stamp.
    for row in lines([w for w in words if w.height > 1.5 or reliable(w, 45)]):
        for i, w in enumerate(row):
            parts = _stamp_words(row, i)
            parenthesis = method == "layout" and re.fullmatch(
                r"\(as[-‐‑–—](?:built|constructed)\)", w.text, re.I
            )
            if parenthesis:
                parts = [w]
            if not parts:
                continue
            stamp = join(parts)
            rest = row[:i] + row[i + len(parts) :]
            # On a report cover "Revision    As Built" describes the report.
            # Leave independent drawing stamps on other rows available.
            if any(v.token == "REVISION" and v.right < stamp.left for v in row[:i]) and {
                "REPORT",
                "PREPARED",
                "ISSUE",
                "PURPOSE",
            } <= {v.token for v in words}:
                continue
            # A mention in the revision history, a note or a filename is not a status.
            if not reliable(stamp, 65):
                continue
            note = _record_note(row, i, parts, stamp, words)
            if note:
                item = hit(
                    "document_type", stamp, "Qualified as-built mark", method, value="as-built"
                )
                item.update(source_text=stamp.text, record_note=note, separate_mark=True)
                found.append(item)
                continue
            second = (
                method == "layout"
                and stamp.top > 650
                and stamp.height >= 5
                and not any(
                    v.token and min(abs(v.right - stamp.left), abs(v.left - stamp.right)) < 18
                    for v in rest
                )
                and _second_title_line(words, stamp)
            )
            if _status_choice(words, stamp) and not second:
                continue
            # A wrapped request or cancellation can appear directly below
            # a would-be mark. Never promote the heading in isolation.
            if any(
                v.token in _REQUEST
                and stamp.left - stamp.height <= v.left <= stamp.right + 3 * stamp.height
                and -0.55 * stamp.height <= v.cy - stamp.cy <= 2.1 * stamp.height
                for v in words
            ):
                continue
            if any(
                v.token
                in {
                    "NOT",
                    "NO",
                    "NON",
                    "ISNT",
                    "EXCEPT",
                    "NOTAN",
                    "NOTAS",
                    "VOID",
                    "SUPERSEDED",
                    "CANCELLED",
                    "WITHDRAWN",
                    "OBSOLETE",
                    "DRAFT",
                    "PRELIMINARY",
                    "PROPOSED",
                    "FOR",
                }
                and (
                    (
                        abs(v.cy - stamp.cy) < stamp.height * 0.7
                        and -2 < stamp.left - v.right < max(24, stamp.height * 3)
                    )
                    or (
                        v.token in {"NOT", "NO", "VOID", "SUPERSEDED", "CANCELLED", "WITHDRAWN"}
                        and abs(v.cx - stamp.cx) < max(8, (stamp.right - stamp.left) / 2)
                        and -0.2 * stamp.height <= stamp.top - v.bottom < 0.95 * stamp.height
                    )
                )
                for v in words
            ):
                continue
            # Issue logs often contain a literal "As built" next to initials and a date.
            if any(
                abs(v.cy - stamp.cy) < stamp.height * 0.65
                and re.fullmatch(r"\d{1,4}[-./]\d{1,2}[-./]\d{1,4}", v.text)
                and abs(v.cx - stamp.cx) < 130
                for v in rest
            ):
                continue
            if method == "layout" and (specific := explicit_issue(words, row, i, parts, stamp)):
                mark, label = specific
                item = hit("document_type", mark, label, method, value="as-built")
                item["source_text"] = mark.text
                found.append(item)
                continue
            if parenthesis:
                # Brackets can denote a reference or an option. Accept them
                # only as part of the complete, labelled title tested above.
                continue
            adjacent = [
                v
                for v in rest
                if v.token
                and not (
                    v.token == "AB"
                    and v.right <= stamp.left
                    and reliable(v, 80)
                    and (
                        any(
                            q.token == "SUITABILITY"
                            and abs(q.left - v.left) < (24 if method == "layout" else 12)
                            and 0 < stamp.cy - q.cy < 20
                            for q in labels
                        )
                        or any(q.text == "|" and v.right <= q.cx <= stamp.left for q in rest)
                    )
                )
                and min(abs(v.right - stamp.left), abs(v.left - stamp.right))
                < max(8, stamp.height * 1.2)
            ]
            title = (
                len(adjacent) == 1
                and adjacent[0].token in {"DRAWING", "DRAWINGS"}
                and adjacent[0].left >= stamp.right
                and not any(
                    q.token and 0 <= q.left - adjacent[0].right < max(10, stamp.height * 1.3)
                    for q in rest
                )
                and (
                    stamp.height >= 8
                    or any(
                        w.token == "TITLE"
                        and abs(w.left - stamp.left) < 40
                        and 0 < stamp.cy - w.cy < 15
                        for w in words
                    )
                )
            )
            explicit = _record_heading(row, i, parts, stamp, words)
            if not explicit and _subject_title(words, row, i, parts, stamp):
                explicit = stamp
            if not (explicit or title) and any(
                x.token not in {"STATUS", "STAGE"} for x in adjacent
            ):
                continue
            below = any(
                stamp.left >= q.left - 8 and stamp.left - q.left < 53 and 0 < stamp.cy - q.cy < 30
                for q in labels
            )
            coded = any(
                v.token == "AB"
                and reliable(v, 80)
                and 0 <= stamp.left - v.right <= 12
                and any(q.text == "|" and v.right <= q.cx <= stamp.left for q in rest)
                for v in rest
            )
            inline = (
                len(adjacent) == 1
                and adjacent[0].token in {"STATUS", "STAGE"}
                and adjacent[0].left < stamp.left
            )
            stacked = any(
                v.token in {"DRAWING", "DRAWINGS"}
                and abs(v.cx - stamp.cx) <= max(5, 0.22 * (stamp.right - stamp.left))
                and 0.65 * stamp.height < v.cy - stamp.cy < 1.95 * stamp.height
                and 0.6 < v.height / stamp.height < 1.65
                and reliable(v, 75)
                for v in words
            )
            separate = (
                stamp.height >= 8
                and reliable(stamp, 85)
                and not adjacent
                and any(
                    1.2 * w.height < stamp.cy - w.cy < 40
                    and abs(stamp.cx - w.cx) < 38
                    and stamp.height >= w.height * 1.13
                    for w in options
                )
            )
            # A nearby issue log can also contain "as built" and "construction".
            # A distant, labelled status cell is a separate piece of evidence.
            labelled_status = (
                below
                and (not adjacent or title)
                and reliable(stamp, 80)
                and any(
                    v.token in {"STATUS", "STAGE", "SUITABILITY"}
                    and abs(stamp.left - v.left) <= 8
                    and 0 < stamp.cy - v.cy < 17
                    for v in labels
                )
                and any(w.token in STAMP | BUILT and _status_choice(words, w) for w in words)
                and not any(
                    w.token in STAMP | BUILT
                    and _status_choice(words, w)
                    and abs(w.cy - stamp.cy) < 75
                    and abs(w.cx - stamp.cx) < 112
                    for w in words
                )
            )
            if (
                below
                or explicit
                or second
                or inline
                or title
                or separate
                or (coded and not adjacent and reliable(stamp, 75))
                or (stacked and stamp.height >= 5 and not adjacent)
                or (
                    method == "layout"
                    and stamp.height >= 6
                    and stamp.top > 730
                    and stamp.left > 620
                    and not adjacent
                    and _handover_cell(stamp, words)
                )
                or (
                    stamp.height >= 8
                    and not adjacent
                    and (stamp.left > 530 or stamp.height >= 14 or framed)
                )
            ):
                item = hit(
                    "document_type", explicit or stamp, "As-built stamp", method, value="as-built"
                )
                item["source_text"] = (explicit or stamp).text
                if explicit is stamp:
                    item["label"] = "As-built drawing title"
                if second:
                    item["label"] = "As-built line under proposed title"
                    item["mixed_title"] = True
                if method == "layout" and not (adjacent or below) and current_status(words, stamp):
                    item["label"] = "As-built status (separate revision key)"
                    item["separate_mark"] = True
                if separate or labelled_status or second:
                    item["separate_mark"] = True
                found.append(item)
    return found


def _handover_cell(stamp, words):
    """Only corroborate an isolated small mark with a separate handover row."""
    region = [
        w for w in words if stamp.cx - 24 < w.cx < stamp.cx + 165 and 18 < w.cy - stamp.cy < 92
    ]
    if any(w.token in _REQUEST | {"NOT", "VOID", "SUPERSEDED", "PRELIMINARY"} for w in region):
        return False
    for line in lines(region):
        for a, b, c in zip(line, line[1:], line[2:]):
            if (
                a.token == "ASBUILT"
                and b.text == "/"
                and c.token == "HANDOVER"
                and 0 <= b.left - a.right < a.height
                and 0 <= c.left - b.right < a.height
                and any(
                    w.token == "AB"
                    and 0 < w.left - c.right < 4 * a.height
                    and abs(w.cy - c.cy) <= a.height
                    for w in region
                )
                and any(
                    w.token == "STATUS"
                    and 0 < w.left - c.right < 4 * a.height
                    and 0 < c.cy - w.cy < 2.2 * a.height
                    for w in region
                )
            ):
                return True
    return False


def _compact_table(words):
    """Require the column names and a complete seven-part value on the next row."""
    schema = (
        {"PROJECT", "SCHEME", "PIN"},
        {"ORIGINATOR"},
        {"ZONE", "VOLUME"},
        {"LEVEL", "LOCATION"},
        {"TYPE"},
        {"ROLE"},
        {"NUMBER"},
    )
    for row in lines([w for w in words if w.top >= 750 and w.left >= 460 and w.token]):
        for i, first in enumerate(row):
            if first.token not in schema[0]:
                continue
            headers = row[i : i + 7]
            if len(headers) != 7 or not all(
                h.token in expected and reliable(h, 70)
                for h, expected in zip(headers, schema, strict=True)
            ):
                continue
            heading = join(headers)
            for w in words:
                if not (
                    abs(w.left - first.left) <= 8
                    and 0.5 * first.height < w.cy - first.cy < max(14, 3 * first.height)
                    and w.right <= heading.right + 12
                    and reliable(w, 75)
                ):
                    continue
                value = w.text.rstrip("|") if w.confidence is not None else w.text
                parts = value.split("-")
                if (
                    len(parts) == 7
                    and all(parts)
                    and re.search(r"\d", parts[0])
                    and parts[-1].isdigit()
                    and drawing_number(value)
                ):
                    yield heading, replace(w, text=value)


def _continued_number(scope, label, stop):
    """Follow only explicit hyphens within one native title cell.

    A split prefix or dangling separator rules out returning an interior
    fragment. Withhold the number if the rest is missing or another cell
    intervenes. Never infer a missing separator from whitespace.
    """
    words = [
        w
        for w in scope
        if w.left >= label.left - 3
        and w.right < stop
        and w.height >= label.height * 0.75
        and re.fullmatch(r"[A-Za-z0-9_./-]+", w.text)
        and not heading(w.text)
    ]
    markers = [w for w in words if w.text.endswith("-") or w.text.startswith("-")]
    if any(w.text.endswith("_") for w in words):
        # A filename printed on two lines can share a title block with
        # another reference. Its final line is not a complete drawing ID.
        return True, None
    if markers and all(w.text == "-" for w in markers):
        # A separate client-number row can contain a dash for "none".
        # It cannot extend a complete, inline structured serial across a new heading.
        if any(
            w.left > label.right
            and abs(w.cy - label.cy) < w.height * 0.5
            and re.fullmatch(r"[A-Z0-9_]{2,16}(?:-[A-Z0-9_]{1,16}){3,9}-\d{2,7}", w.text)
            and all(
                any(
                    v.token in {"CLIENT", "PURPOSE", "INTERNAL"}
                    and w.cy + w.height * 0.6 < v.cy <= mark.cy
                    and v.left < mark.left
                    for v in scope
                )
                for mark in markers
            )
            for w in words
        ):
            return False, None
    if not markers:
        # Some identifiers contain a space inside a place name. A title
        # cell can contain two individually plausible codes. Keep the
        # original spacing and case only if one structured number is clear.
        # Never fall through to a plausible, truncated first half.
        for first in words:
            if not (
                abs(first.left - label.left) < 5
                and 0.5 * first.height < first.cy - label.cy < 3 * first.height
                and re.fullmatch(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+){1,5}-[A-Za-z]+", first.text)
            ):
                continue
            rest = [
                w
                for w in words
                if 0 < w.left - first.right < 0.7 * first.height
                and abs(w.cy - first.cy) < 0.35 * first.height
                and "-" in w.text
            ]
            if not rest:
                continue
            last = rest[0]
            if (
                stop < 1000
                and len(rest) == 1
                and 0.8 < last.height / first.height < 1.25
                and re.fullmatch(r"[A-Za-z]+-[A-Z]{1,3}-[0-9]{2,7}", last.text)
                and not any(
                    v not in (first, last) and v.token and abs(v.cy - first.cy) < first.height / 2
                    for v in scope
                )
                and drawing_number(first.text + "_" + last.text)
            ):
                return True, join([first, last])
            return True, None
        return False, None
    if len(markers) > 10:
        return True, None
    height = max(w.height for w in markers)
    words = [
        w
        for w in words
        if w.height >= 0.72 * height and any(abs(w.cy - m.cy) < 1.8 * height for m in markers)
    ]
    if not 2 <= len(words) <= 10:
        return True, None
    runs = lines(words)
    if len(runs) > 2:
        return True, None
    first = runs[0][0]
    # Some centred values sit beneath a left-aligned label. Only extend
    # the search when an aligned revision column bounds the cell and
    # there is a complete, explicitly separated serial on one line.
    centred = (
        stop < 1000
        and label.token in {"DRAWINGNO", "DRAWINGNUMBER", "DWGNO"}
        and len(runs) == 1
        and len(markers) >= 2
        and abs((first.left + runs[0][-1].right) / 2 - (label.left + stop) / 2)
        <= max(5, first.height)
        and re.fullmatch(r"[0-9]{2,7}", runs[0][-1].text)
    )
    if (
        not centred and abs(first.left - label.left) > max(8, label.height)
    ) or first.cy - label.cy > 25:
        return True, None
    parts = []
    for row in runs:
        for i, w in enumerate(row):
            if not 0.70 <= w.height / first.height <= 1.40:
                return True, None
            if parts:
                prev = parts[-1]
                if not (prev.text.endswith("-") or w.text.startswith("-")):
                    return True, None
                if i:
                    if not -1 <= w.left - prev.right < 0.7 * first.height:
                        return True, None
                elif (
                    abs(w.left - first.left) > 4 or not 0.5 < (w.cy - first.cy) / first.height < 1.8
                ):
                    return True, None
            parts.append(w)
    code = join(parts, "")
    if "--" in code.text or not drawing_number(code.text) or (centred and code.text.count("-") < 2):
        return True, None
    return True, code


def centred_serial(words):
    """OCR candidate with visible separators, flanked by aligned title headings."""
    labels, revs, _ = anchors(words)
    for label in labels[:8]:
        if (
            label.token not in {"DRAWINGNO", "DRAWINGNUMBER", "DWGNO", "DRGNO"}
            or not reliable(label, 85)
            or label.top < 780
        ):
            continue
        bounds = [
            v
            for v in revs
            if abs(v.cy - label.cy) < 5 and 45 < v.left - label.left < 260 and reliable(v, 80)
        ]
        if len(bounds) != 1:
            continue
        stop = bounds[0].left
        row = sorted(
            [
                w
                for w in words
                if label.left - 2 <= w.cx < stop
                and label.bottom + 1 < w.cy < label.cy + max(18, 4.1 * label.height)
            ],
            key=lambda w: w.left,
        )
        if not 5 <= len(row) <= 9 or len(row) % 2 != 1:
            continue
        ref = row[0]
        if (
            not re.fullmatch(r"[A-Z]{1,5}\d{3,8}", ref.text)
            or not re.fullmatch(r"\d{2,6}", row[-1].text)
            or abs((ref.left + row[-1].right) / 2 - (label.left + stop) / 2) > ref.height
            or any(not reliable(w, 86) or abs(w.cy - ref.cy) > 0.4 * ref.height for w in row)
            or any(w.text != "-" for w in row[1::2])
            or any(not re.fullmatch("[A-Z0-9]{1,6}", w.text) for w in row[2:-1:2])
            or any(not -1 <= b.left - a.right < ref.height * 0.72 for a, b in zip(row, row[1:]))
        ):
            continue
        return join(row, "")


def _short_code(words, label):
    """Some drawing-number boxes contain a letter prefix and a separate numeric serial."""
    if label.token not in {"DRAWINGNO", "DWGNO", "DRGNO", "DRAWINGNUMBER"}:
        return
    below = [
        w
        for w in words
        if w.left >= label.left - 3
        and w.right < label.right + 80
        and 0.6 * label.height < w.cy - label.cy < min(60, 5.5 * label.height)
        and w.height >= 0.8 * label.height
        and reliable(w, 78)
    ]
    if below:
        top = min(w.cy for w in below)
        below = [w for w in below if w.cy - top < 0.55 * label.height]
    if len(below) == 2:
        a, b = sorted(below, key=lambda x: x.left)
        if (
            re.fullmatch("[A-Z]{2,4}", a.text)
            and not heading(a.text)
            and re.fullmatch(r"[0-9]{3,6}(?:-\d{2,4}){0,3}", b.text)
            and abs(a.cy - b.cy) < min(a.height, b.height) * 0.35
            and 0 < b.left - a.right < max(a.height, b.height)
        ):
            return join([a, b])


def _number_after_scale(words):
    """A short 'No.' is only credible alongside scale, date and a multi-part number."""
    for anchor in words:
        if anchor.text.casefold() != "no." or anchor.top < 820 or not reliable(anchor, 80):
            continue
        context = {
            w.token
            for w in words
            if anchor.left - 16 < w.left < anchor.left + 140
            and 0 < anchor.cy - w.cy < 42
            and reliable(w, 75)
        }
        if {"DATE", "SCALE"} <= context:
            for w in words:
                if (
                    0 <= w.left - anchor.right < 14
                    and abs(anchor.cy - w.cy) <= 3
                    and reliable(w, 82)
                    and re.fullmatch(r"[A-Z]{2,6}/\d{1,4}/\d{4,9}/\d{1,3}", w.text)
                ):
                    yield anchor, w


def _project_and_serial(words):
    """Three adjacent headings can separate a project, a drawing serial and a revision."""
    for row in lines([w for w in words if w.top >= 800 and w.token and reliable(w, 75)]):
        for i, project in enumerate(row):
            cells = row[i : i + 4]
            if [w.token for w in cells] != ["PROJECT", "NUMBER", "DRAWING", "REVISION"]:
                continue
            _, number, serial, rev = cells
            if not any(
                w.token == "DRAWING"
                and project.left < w.left < rev.left
                and 0 < project.cy - w.cy < 26
                for w in words
            ):
                continue
            data = [
                w
                for w in words
                if project.left - 5 <= w.cx < rev.left
                and 0.65 * serial.height < w.cy - serial.cy < 3.5 * serial.height
                and w.height >= 0.75 * serial.height
                and reliable(w, 72)
                and w.token
            ]
            if len(data) != 2:
                continue
            a, b = sorted(data, key=lambda x: x.left)
            if (
                a.left >= project.left - 6
                and a.cx <= number.right + 4
                and abs(b.cx - serial.cx) < 8
                and abs(a.cy - b.cy) < 3
                and re.fullmatch("[A-Z]{1,6}[0-9]{2,9}", a.text)
                and re.fullmatch("[0-9]{3,8}", b.text)
                and reliable(b, 85)
            ):
                yield join([a, b], "-")


def _fused_number(words):
    """Only split an OCR token starting with a literal mixed-case No after Drawing."""
    for row in lines([w for w in words if w.top > 785 and w.token and reliable(w, 80)]):
        for label, word in zip(row, row[1:]):
            if label.token != "DRAWING" or not 0 < word.left - label.right < 18:
                continue
            match = re.fullmatch(r"No\.?([A-Z]{1,5}\d{2,8}[-–—][A-Z]{1,5}\d{1,6})", word.text)
            if match:
                yield label, word, re.sub("[–—]", "-", match[1])


def ambiguous_ocr_number(text):
    """Withhold high-risk letters at prefix/serial boundaries and between digits."""
    return bool(
        re.search(r"^[A-Z]{1,3}[OI][0-9]+(?:-|/|[0-9])", text)
        or re.fullmatch(r"[A-Z]{1,2}[OoIl]{1,3}\d{1,4}", text)
        or re.search(r"[0-9][ol][0-9]", text)
        or re.fullmatch(r"[0-9]+of[0-9]*", text, re.I)
        or re.search(r"[0-9][OI][0-9]", text)
        or re.fullmatch(r"\d{2,}/[A-Z]{1,4}O\d{1,3}", text)
        or re.fullmatch(r"O\d{1,3}O[A-Z]{1,3}", text)
        # A mixed reference cell such as ABC1 can conceal a digit
        # at a letter/serial boundary. Do not silently replace O with 0.
        or text.count("-") >= 5
        and re.search(r"-[A-Z]{2}[OI]\d{1,3}-", text)
        # A slash followed by a word may be just the first part of a description.
        or re.search(r"[/_-][A-Za-z][a-z]{3,}$", text)
        or text.count("-") >= 4
        and re.search(r"-[A-Za-z0-9]$", text)
        or re.search(r"\.(?:pdf|dxf|dwg|dgn)$", text, re.I)
    )


def _confusable(text):
    return bool(re.fullmatch(r"[A-Z]{1,2}[OI]\d+[A-Z]?", text))


def _divided_rows(scope, method):
    """Read two rows with complete separators, including codes printed across cells."""
    headers = {"ORIGINATOR", "VOLUME", "LOCATION", "TYPE", "ROLE", "NUMBER"}
    if sum(w.token in headers for w in scope) < 4:
        return
    runs = []
    for row in lines(scope):
        values = [w for w in row if re.fullmatch("[A-Z0-9_–-]+", w.text) and not heading(w.text)]
        if not values or not any("-" in w.text or "–" in w.text for w in values):
            continue
        if any(not reliable(w, 72) and w.token for w in values):
            return
        if len(values) > 11 or any(
            not (a.text.endswith(("-", "–")) or b.text.startswith(("-", "–")))
            for a, b in zip(values, values[1:])
        ):
            return
        runs.append(join(values, ""))
    if len(runs) != 2 or not runs[0].text.endswith(("-", "–")):
        return
    a, b = runs
    if abs(a.left - b.left) > 16 or not 0.6 < (b.cy - a.cy) / a.height < 2.4:
        return
    code = join(runs, "")
    parts = code.text.replace("–", "-").split("-")
    if not (
        len(parts) == 7 and all(parts) and re.search("[0-9]", parts[0]) and parts[-1].isdigit()
    ):
        return
    if method == "ocr" and ambiguous_ocr_number(code.text):
        return
    return replace(code, text="-".join(parts))


def scan_warnings(words):
    warnings = status_warnings(words)
    for anchor in anchors(words)[1][:15]:
        if any(_confusable(w.text) for w in near_words(anchor, words, 1000)):
            warnings.append("check_ocr_revision")
            break
    return warnings


def conflicts_with_history(value, words):
    """Veto a confusable OCR glyph when a dated issue column contradicts it.

    Never use the last row in a revision history to *supply* a current revision.
    """
    other = {"0": "O", "O": "0", "1": "I", "I": "1", "8": "B", "B": "8"}.get(value)
    if not other:
        return False
    dates = [
        w
        for w in words
        if w.left > 530 and w.cy > 300 and re.fullmatch(r"\d{1,4}[-./]\d{1,2}[-./]\d{1,4}", w.text)
    ]
    if not dates:
        return False
    for code in words:
        if code.text != other or code.left < 500 or code.cy < 300:
            continue
        if not any(
            8 < date.left - code.right < 195 and abs(date.cy - code.cy) < code.height * 0.6
            for date in dates
        ):
            continue
        if any(
            abs(v.cx - code.cx) < max(2.2, code.height * 0.6)
            and 0.85 < abs(v.cy - code.cy) / code.height < 5
            and len(v.text) == 1
            and v.text.isalpha() == other.isalpha()
            and abs(ord(v.text) - ord(other)) == 1
            for v in words
        ):
            return True
    return False


def uncertain_stamp(words):
    """Point a reviewer to damaged lettering. Never autocorrect a status."""
    for row in lines(words):
        for a, b in zip(row, row[1:]):
            if not (
                a.token == "AS"
                and reliable(a, 45)
                and a.left > 610
                and a.cy > 635
                and 4 <= a.height < 29
                and 0 <= b.left - a.right < max(8, a.height)
                and re.fullmatch(r"B[UIVL1]{1,3}[LAI1]?T", b.token)
                and b.token != "BUT"
                and reliable(b, 25)
            ):
                continue
            stamp = join([a, b])
            if _status_choice(words, stamp) or any(
                t is not a
                and t is not b
                and t.token
                and min(abs(t.right - a.left), abs(t.left - b.right)) < max(13, a.height * 2)
                for t in row
            ):
                continue
            return {
                "bbox": bbox(stamp),
                "method": "ocr",
                "confidence": stamp.confidence,
                "review_required": True,
            }


def _valid_revision(word, method):
    # A plausible-looking O or I between letters and digits is not evidence of a zero or one.
    return (
        revision(word.text)
        and reliable(word, 75)
        and not (method == "ocr" and _confusable(word.text))
    )


def _stage_heading(anchor, words):
    """End the issue cell at the next PW stage heading, including its abbreviation."""
    for pw in words:
        if (
            pw.token != "PW"
            or abs(pw.left - anchor.left) > max(5, anchor.height)
            or not 0 < pw.cy - anchor.cy < 45
        ):
            continue
        if any(
            w.token in {"STAGE", "STG", "STAGECODE", "STGCODE"}
            and -1 < w.left - pw.right < 2 * pw.height
            and abs(w.cy - pw.cy) < 0.6 * max(w.height, pw.height)
            for w in words
        ):
            return pw.top
    return 1000


def _sheet_identifier(words):
    """A sheet serial can also be the project-prefixed, seven-part drawing code."""
    projects = []
    sheets = []
    for row in lines([w for w in words if w.left > 650 and w.top > 715]):
        for left, right in zip(row, row[1:]):
            if right.token != "NUMBER" or right.left - left.right > left.height:
                continue
            if left.token == "PROJECT":
                projects.append(left)
            if left.token == "SHEET":
                sheets.append(left)
    if len(projects) != 1 or len(sheets) != 1:
        return
    project, sheet = projects[0], sheets[0]
    if not (abs(project.left - sheet.left) < 5 and 15 < sheet.cy - project.cy < 200):
        return
    refs = [
        w
        for w in words
        if abs(w.left - project.left) < 4
        and 0 < w.cy - project.cy < 25
        and re.fullmatch("[A-Z0-9]{5,12}", w.text)
        and not heading(w.text)
    ]
    if len(refs) != 1:
        return
    codes = [
        w
        for w in words
        if abs(w.left - sheet.left) < 4
        and 0 < w.cy - sheet.cy < 25
        and (
            w.text.startswith(refs[0].text + "-")
            and re.fullmatch(r"[A-Z0-9]{5,12}(?:-[A-Z0-9_]{1,18}){5}-\d{4,7}", w.text)
            or w.text.startswith(refs[0].text + "/DWG/")
            and re.fullmatch(r"\d{5,12}/DWG/[A-Z0-9]{2,8}/\d{3,7}", w.text)
            and w.height >= 0.85 * sheet.height
        )
    ]
    if len(codes) == 1:
        return codes[0]


def _named_code(words):
    """A drawing can be filed under a structured Name, near Rev and Suitability.

    Do not accept a job number, file name or a generic Name on its own.
    """
    footer = [v for v in words if v.top > 720 and v.left > 625]
    names = [v for v in footer if v.token == "NAME"]
    if len(names) != 1:
        return
    label = names[0]
    if (
        not any(
            w.token == "SUITABILITY" and abs(w.left - label.left) < 8 and 0 < label.cy - w.cy < 65
            for w in footer
        )
        or not any(
            w.token == "TITLE"
            and label.left < w.left < label.left + 55
            and 0 < label.cy - w.cy < 160
            for w in footer
        )
        or any(
            abs(w.cy - label.cy) < label.height and 0 <= label.left - w.right < 25 for w in footer
        )
    ):
        return
    codes = [
        v
        for v in footer
        if re.fullmatch(
            r"[A-Z0-9_]{2,15}(?:-[A-Z0-9_]{1,12}){3,6}-DR(?:-[A-Z]{1,2})?-\d{4,7}", v.text
        )
        and abs(v.left - label.left) < 3
        and 0.5 < (v.cy - label.cy) / v.height < 2.5
        and drawing_number(v.text)
    ]
    if len(codes) != 1:
        return
    code = codes[0]
    if any(
        0 <= w.left - code.right < code.height and abs(w.cy - code.cy) < code.height * 0.5
        for w in footer
    ):
        return
    return label, code


def _component_columns(words):
    """Read aligned, individually labelled columns with their own issue field."""
    for col_names, patterns in [
        (
            ("PROJECT", "ORG", "FUNCTION", "SPATIAL", "FORM", "DISCIPLINE", "NUMBER", "REV"),
            (
                r"[A-Z0-9]{2,12}",
                r"[A-Z0-9]{2,8}",
                r"[A-Z0-9]{2,6}",
                r"[A-Z0-9]{2,6}",
                r"[A-Z]{1,2}",
                r"[A-Z]",
                r"\d{3,7}",
                r"[A-Z]\d{2}",
            ),
        ),
        (
            ("PUBLISHER", "ZONE", "CATEGORY", "NUMBER", "REVISION"),
            (r"[A-Z]{2,6}", r"[A-Z0-9]{2,6}", r"\d{2,4}", r"\d{3,6}", r"[A-Z]\d{2}"),
        ),
        (
            ("REF", "ORG", "ZONE", "LEVEL", "TYPE", "ROLE", "NUMBER", "REV"),
            (
                r"[A-Z0-9]{2,12}",
                r"[A-Z0-9]{2,8}",
                r"[A-Z0-9]{2,6}",
                r"[A-Z0-9]{2,6}",
                r"[A-Z]{2}",
                r"[A-Z]",
                r"\d{3,6}",
                r"[A-Z]\d{2}",
            ),
        ),
    ]:
        for row in lines(
            [v for v in words if v.left >= 535 and v.cy >= 760 and v.token in col_names]
        ):
            for j, col in enumerate(row):
                if col.token != col_names[0]:
                    continue
                heads = row[j : j + len(col_names)]
                if tuple(h.token for h in heads) != col_names:
                    continue
                values = []
                for h, pattern in zip(heads, patterns, strict=True):
                    matches = [
                        v
                        for v in words
                        if v.top >= h.bottom - 0.6
                        and v.cy - h.cy < max(24, 3 * h.height)
                        and abs(v.cx - h.cx) < max(6, (h.right - h.left) * 0.48)
                        and re.fullmatch(pattern, v.text)
                        and v.height >= h.height * 0.85
                    ]
                    if len(matches) != 1:
                        break
                    values.extend(matches)
                if (
                    len(values) != len(heads)
                    or len(set(values)) != len(values)
                    or any(a.right > b.left for a, b in zip(values, values[1:]))
                    or max(w.cy for w in values) - min(w.cy for w in values)
                    > values[0].height * 0.4
                ):
                    continue
                code = join(values[:-1], "-")
                if drawing_number(code.text):
                    yield hit("drawing_id", code, "Drawing number (components)", "layout")
                    yield hit("revision", values[-1], "Revision", "layout")


def wide_footer(words):
    """Wide drawing cells can start left of the conventional title crop.

    Require a single centred structured number and an aligned, labelled
    revision and scale. Do not read project references or the history.
    """
    lower = [w for w in words if w.top > 825 and w.left > 80 and w.token]
    if len(lower) > 400:
        return []
    ids, revs, _ = anchors(lower)
    for name in ids:
        if name.left >= 430 or name.token not in {"DRAWINGNO", "DRAWINGNUMBER", "DWGNO"}:
            continue
        labels = [w for w in revs if abs(w.cy - name.cy) < 5 and w.left - name.left > 260]
        if len(labels) != 1:
            continue
        rev = labels[0]
        scales = [
            w for w in lower if w.token == "SCALE" and w.left > rev.right and abs(w.cy - rev.cy) < 4
        ]
        if len(scales) != 1:
            continue
        cells = [
            w
            for w in lower
            if name.left - 3 <= w.cx < scales[0].left
            and 3 < w.cy - name.cy <= 35
            and w.height > 0.8 * name.height
        ]
        if len(cells) != 2:
            continue
        number, issue = sorted(cells, key=lambda v: v.left)
        if not (
            drawing_number(number.text)
            and re.fullmatch(r"[A-Z0-9]{1,15}(?:[-/][A-Z0-9_]{1,15}){2,8}", number.text)
            and abs(number.cx - (name.left + rev.left) / 2) < 16
            and number.right < rev.left
            and issue.left > rev.left
            and issue.right < scales[0].left
            and abs(number.cy - issue.cy) < 3
            and _valid_revision(issue, "layout")
            and 0.75 < issue.height / number.height < 1.35
        ):
            continue
        return [
            hit("drawing_id", number, "Drawing number", "layout"),
            hit("revision", issue, "Revision", "layout"),
        ]
    return []


def _paired_serial(words, ident, neighbours, scope):
    """A short serial needs its own labelled cell beside a printed issue code."""
    if ident.token not in {"DRGNO", "DWGNO", "DRAWINGNO"} or len(scope) != 1:
        return
    serial = scope[0]
    if (
        not re.fullmatch(r"[0-9]{3}", serial.text)
        or not 1 < (serial.cy - ident.cy) / max(1, ident.height) < 5
        or not 1.2 * ident.height < serial.height < 6 * ident.height
        or serial.left < ident.left - 2
    ):
        return
    heads = [v for v in neighbours if abs(v.cy - ident.cy) < 0.5 * ident.height]
    if len(heads) != 1 or heads[0].left <= serial.right:
        return
    rev = heads[0]
    if abs(serial.cx - (ident.left + rev.left) / 2) > 0.4 * serial.height:
        return
    partner = [
        w
        for w in words
        if serial.right <= w.left < rev.right + 8 and abs(w.cy - serial.cy) < 0.3 * serial.height
    ]
    if len(partner) == 1 and (
        re.fullmatch(r"[A-Z]\d{1,2}", partner[0].text)
        and abs(partner[0].cx - rev.cx) < 0.45 * serial.height
        and abs(partner[0].height - serial.height) < 0.2 * serial.height
    ):
        return serial


def sheet_column(words, hits, *, allow_number=True):
    """Bound the revision by its own heading when Sheet is the next column."""
    for row in lines([v for v in words if v.left > 480 and v.cy > 680]):
        for index, heading in enumerate(row[:-1]):
            sheet = row[index + 1]
            if heading.token not in {"REV", "REVISION"} or sheet.token != "SHEET":
                continue
            if not 0 < sheet.left - heading.right < 8 * heading.height:
                continue
            if index < 2 or [v.token for v in row[index - 2 : index]] not in (
                ["DRAWING", "NO"],
                ["DRAWING", "NUMBER"],
            ):
                continue
            bottom = heading.cy + 5 * heading.height
            boundary = (heading.right + sheet.left) / 2
            for item in hits[:]:
                lft, top, right, base = item["bbox"]
                if (
                    item["key"] == "revision"
                    and heading.bottom < (top + base) / 2 < bottom
                    and boundary < (lft + right) / 2 < sheet.right + sheet.height
                ):
                    hits.remove(item)
            if not allow_number or any(item["key"] == "drawing_id" for item in hits):
                continue
            name = row[index - 2]
            codes = [
                v
                for v in words
                if re.fullmatch(r"[A-Z0-9]{4,10}_[A-Z]{2,5}\d{4,7}_[A-Z]", v.text)
                and name.left - 6 * name.height < v.left < name.cx < v.right <= heading.left
                and name.cy + 1.4 * name.height < v.cy < bottom
            ]
            if len(codes) == 1:
                hits.append(hit("drawing_id", codes[0], "Drawing number", "layout"))


def recognise(words, method, extra_cells=()):
    """Propose only explicit sheet metadata. No engineering values come from geometry."""
    from .issue_cells import wrapped_reference

    ids, revs, status = anchors(words)
    # Exclude the full printed plot path even where spaces turn a folder
    # name into a plausible second serial directly below the title block.
    if method == "layout" and any(w.token == "FILE" and w.cy > 905 for w in words):
        paths = set()
        for row in lines([w for w in words if w.cy > 905]):
            if len(row) >= 3 and re.search(r"\.(?:dwg|dgn|dxf)$", row[-1].text, re.I):
                for i, (a, b) in enumerate(zip(row, row[1:])):
                    if a.token == "FILE" and b.token == "LOCATION":
                        paths.update(row[i:])
                        break
        if paths:
            words = [w for w in words if w not in paths]
            ids, revs, status = anchors(words)
    hits = list(wrapped_reference(words)) if method == "layout" else []
    tables = []
    if method == "layout" and any(v.token in {"PUBLISHER", "ORG"} for v in words):
        component_hits = list(_component_columns(words))
        hits.extend(component_hits)
    else:
        component_hits = []
    if method == "layout" and not ids and revs and (named := _named_code(words)):
        label, code = named
        if any(w.left >= code.right and 0 < label.cy - w.cy < 40 for w in revs):
            tables.append(label)
            hits.append(hit("drawing_id", code, "Drawing name (structured number)", method))
    if method == "layout" and not ids and (sheet := _sheet_identifier(words)):
        hits.append(hit("drawing_id", sheet, "Sheet number (project prefix)", method))
    for label, code in _compact_table(words):
        tables.append(label)
        hits.append(hit("drawing_id", code, "Drawing number (components)", method))
    for label, code in _number_after_scale(words):
        hits.append(hit("drawing_id", code, "Drawing number", method))
    for code in _project_and_serial(words):
        hits.append(hit("drawing_id", code, "Drawing number (components)", method))
    if method == "ocr":
        for label, word, value in _fused_number(words):
            item = hit("drawing_id", word, "Drawing number", method, value=value)
            item["source_text"] = word.text
            hits.append(item)
            tables.append(label)
    for ident in ids[:10]:
        if ident.top < 550 or ident.left < 460:
            continue
        neighbours = [w for w in revs if w.left > ident.right and abs(w.cy - ident.cy) < 42]
        if ident.token in {"DRAWING", "DRAWI"} and not neighbours:
            continue
        stop = min(
            [
                w.left
                for w in neighbours
                if abs(w.cy - ident.cy) < 8 or (w.cy > ident.cy and w.left > ident.right + 60)
            ]
            or [1000]
        )
        # Project reference columns can sit above the revision, outside the drawing ID.
        reference = [
            w.left
            for w in words
            if w.token == "PROJECT" and w.left > ident.right + 50 and abs(w.cy - ident.cy) < 6
        ]
        if reference:
            stop = min(stop, *reference)
        scope = [
            w
            for w in words
            if ident.left - 5 <= w.cx < stop and ident.cy + 1 < w.cy < ident.cy + 53
        ]
        if method == "layout" and (serial := _paired_serial(words, ident, neighbours, scope)):
            hits.append(hit("drawing_id", serial, "Drawing number", method))
            continue
        if method == "layout" and neighbours and ident.token == "DRAWINGNO" and len(scope) >= 2:
            below = sorted(
                [w for w in scope if w.cy < ident.cy + 2.15 * ident.height],
                key=lambda w: w.cx,
            )
            if len(below) == 2:
                first, last = below
                if (
                    re.fullmatch(r"\d{3,6}", first.text)
                    and re.fullmatch(r"\(\d{1,2}\)", last.text)
                    and abs(first.left - ident.left) < 0.6 * ident.height
                    and first.height >= ident.height
                    and abs(first.height - last.height) < 0.15 * first.height
                    and abs(first.cy - last.cy) < 0.15 * first.height
                    and 0 < last.left - first.right < 0.5 * first.height
                ):
                    hits.append(
                        hit(
                            "drawing_id",
                            join([first, last]),
                            "Drawing number (printed suffix)",
                            method,
                        )
                    )
                    continue
        component_scope = [w for w in scope if w.cy < ident.cy + 44]
        # Keep all bottom-row headers if a taller layout has room for two lines.
        if not any(w.token == "ROLE" for w in component_scope):
            component_scope = scope
        split = segmented(component_scope) if 7 <= len(component_scope) < 130 else None
        if not split and 7 <= len(component_scope) < 130:
            split = _divided_rows(component_scope, method)
        # On tall cells the lower headings can sit well below the codes. Require
        # an originator header and an aligned lower row before extending the search.
        if not split and any(w.token == "ORIGINATOR" for w in scope):
            extended = [
                w
                for w in words
                if ident.left - 5 <= w.cx < stop and ident.cy + 1 < w.cy < ident.cy + 82
            ]
            if 7 <= len(extended) < 130:
                split = segmented(extended)
        if not split and extra_cells:
            split = segmented(
                [
                    w
                    for w in extra_cells
                    if ident.left - 5 <= w.cx < stop and ident.cy + 1 < w.cy < ident.cy + 53
                ]
            )
        if split:
            hits.append(hit("drawing_id", split, "Drawing number (components)", method))
            # In two-tier blocks the issue sits at the bottom of the full
            # component grid, far below a small revision heading.
            for label in neighbours:
                if not (
                    abs(label.cy - ident.cy) <= 8
                    and label.left > split.right
                    and split.height > 2 * label.height
                    and reliable(label, 75)
                ):
                    continue
                end = _stage_heading(label, words)
                codes = [
                    w
                    for w in words
                    if w.left >= label.left - 3
                    and w.cy < end
                    and w.right <= label.right + 12
                    and split.top <= w.cy < min(ident.cy + 85, split.bottom + 2 * label.height)
                    and abs(w.cx - label.cx) < max(9, label.height * 1.3)
                    and _valid_revision(w, method)
                    and reliable(w, 82)
                ]
                if len(codes) == 1:
                    hits.append(hit("revision", codes[0], "Revision", method))
            continue
        if sum(w.token in {"ORIGINATOR", "LOCATION", "VOLUME", "ROLE"} for w in scope) >= 2:
            # Some exports keep the *entire* number in one native text run,
            # above an otherwise divided code table. Never stitch missing cells.
            if method == "layout":
                whole = [
                    w
                    for w in scope
                    if re.fullmatch(r"[A-Z0-9._]{2,16}(?:-[A-Z0-9_]{1,14}){5,9}-\d{1,7}", w.text)
                    and w.height > ident.height
                    and w.cy - ident.cy < 22
                    and w.left - ident.left < 20
                    and w.right < stop
                    and drawing_number(w.text)
                ]
                if len(whole) == 1:
                    hits.append(hit("drawing_id", whole[0], "Drawing number", method))
            continue
        if method == "layout":
            continued, code = _continued_number(scope, ident, stop)
            if continued:
                if code:
                    hits.append(hit("drawing_id", code, "Drawing number (continued)", method))
                continue
        prefix_code = _short_code(words, ident)
        if prefix_code:
            hits.append(hit("drawing_id", prefix_code, "Drawing number (components)", method))
            continue
        if neighbours and ident.token in {"DRAWINGNO", "DRAWINGNUMBER"}:
            # A short numerical serial needs a separate sheet counter,
            # a drawing heading, and an aligned revision column.
            sheets = [
                v
                for v in words
                if v.token == "SHEET" and ident.right < v.left < stop and abs(v.cy - ident.cy) < 5
            ]
            if len(sheets) == 1:
                cells = [
                    v
                    for v in near_words(ident, words, sheets[0].left)
                    if re.fullmatch("[0-9]{3,4}", v.text)
                    and abs(v.left - ident.left) < 4
                    and reliable(v, 90)
                ]
                if len(cells) == 1:
                    num = cells[0]
                    counter = sorted(
                        [
                            v
                            for v in words
                            if sheets[0].left - 2 <= v.left < stop
                            and abs(v.cy - num.cy) < num.height / 2
                        ],
                        key=lambda v: v.left,
                    )
                    if (
                        re.fullmatch(r"\d{1,3}of\d{1,3}", "".join(w.token for w in counter), re.I)
                        and reliable(sheets[0], 85)
                        and all(reliable(w, 80) for w in counter if w.token)
                    ):
                        hits.append(
                            hit(
                                "drawing_id", num, "Drawing number (sheet counter separate)", method
                            )
                        )
                        continue
        choices = [
            w
            for w in near_words(ident, words, stop)
            if (
                drawing_number(w.text)
                or (
                    method == "layout"
                    and re.fullmatch(r"[1-9][0-9]{3,6}:[0-9]{2}", w.text)
                    and any(
                        abs(v.cy - ident.cy) < 8 and 0 < v.left - w.right < 25 for v in neighbours
                    )
                )
            )
            and not re.search(r"\.(?:dwg|dxf|dgn|pdf)$", w.text, re.I)
            and reliable(w, 70)
            and w.height >= ident.height * 0.60
            and not any(
                v.token in {"SHEET", "SHEETS", "PAGE"}
                and abs(v.cy - w.cy) < 0.5 * w.height
                and 0 < w.left - v.right < 2.5 * w.height
                for v in words
            )
        ]
        if ident.token in {"DRAWING", "DRAWI", "ORGNO"}:
            choices = [w for w in choices if len(w.text) >= 7 and re.search(r"[/_-]", w.text)]
        if method == "layout" and ident.token in {"DRAWINGNO", "DRAWINGNUMBER"}:
            # A small unlabelled code at the far right of the heading can
            # share this cell. Only take a complete serial aligned below.
            aligned = [
                q
                for q in near_words(ident, words, stop)
                if re.fullmatch(r"[1-9]\d{2}-\d{1,2}-\d{3,4}", q.text)
                and abs(q.left - ident.left) < 2
                and 1 < (q.cy - ident.cy) / q.height < 3
                and q.height >= 1.25 * ident.height
                and not any(
                    v.token
                    and v != q
                    and abs(q.cy - v.cy) <= q.height * 0.5
                    and -3 <= v.left - q.right < q.height
                    for v in scope
                )
            ]
            if not choices and len(aligned) == 1:
                choices = aligned
        # A drawing number can sit inline with the heading, followed by
        # an address several rows lower. Never read telephone or postcode
        # fragments as alternatives to that immediate value.
        inline = [
            v
            for v in choices
            if -0.15 * ident.height < v.left - ident.right < 2 * ident.height
            and abs(v.cy - ident.cy) < ident.height * 0.35
        ]
        if len(inline) == 1:
            choices = [w for w in choices if w.cy < ident.cy + 1.3 * ident.height]
        for w in _pick(choices)[:3]:
            if re.fullmatch(r"[A-Za-z0-9_-]{7,65}-DR-[A-Z]{1,2}", w.text):
                # A broken font map can drop the final separator. Do not
                # accept a truncated code or assume a missing character.
                # Require the complete identifier elsewhere on the sheet.
                tails = [
                    q
                    for q in words
                    if re.fullmatch(r"[0-9]{4,7}", q.text)
                    and 0 <= q.left - w.right < 0.5 * w.height
                    and abs(q.cy - w.cy) < 0.17 * w.height
                    and 0.8 <= q.height / w.height < 1.2
                ]
                if method == "layout" and len(tails) == 1:
                    complete = w.text + "-" + tails[0].text
                    if drawing_number(complete) and any(
                        q.text == complete and abs(q.cy - w.cy) > 2 * w.height for q in words
                    ):
                        hits.append(
                            hit(
                                "drawing_id",
                                join([w, tails[0]], "-"),
                                "Drawing number (separator confirmed by repeated code)",
                                method,
                            )
                        )
                continue
            if (
                method == "layout"
                and ident.token in {"DRAWINGNO", "DRAWINGNUMBER", "DWGNO"}
                and re.fullmatch(r"[A-Z]\d{1,2}\.\d{1,3}", w.text)
            ):
                prefix = [
                    v
                    for v in scope
                    if re.fullmatch(r"\d{3,6}", v.text)
                    and 0 <= w.left - v.right < 0.65 * w.height
                    and abs(v.cy - w.cy) < 0.2 * w.height
                    and abs(v.height - w.height) < 0.25 * w.height
                    and abs(v.left - ident.left) < 3
                ]
                if len(prefix) == 1 and neighbours:
                    hits.append(
                        hit("drawing_id", join([prefix[0], w]), "Drawing number (spaced)", "layout")
                    )
                    continue
            # A detached single-letter prefix is still part of the
            # printed number. Withhold it rather than losing the letter.
            if any(
                re.fullmatch(r"[A-Za-z©]", v.text)
                and 0 <= w.left - v.right < w.height
                and 0.55 < v.height / w.height < 1.75
                and abs(v.cy - w.cy) < w.height / 2
                for v in scope
            ):
                continue
            if method == "ocr" and any(
                v != w
                and (
                    v.text.startswith(("-", "/"))
                    or v.text.endswith(("-", "/"))
                    or (
                        len(w.text) >= 7
                        and -0.5 * w.height < v.left - w.right < 0.85 * w.height
                        and re.fullmatch(r"[A-Z]?\d{1,4}|[A-Z0-9]+(?:[-/][A-Z0-9_]+)+", v.text)
                    )
                )
                and abs(v.cy - w.cy) <= w.height * 0.6
                and min(abs(w.left - v.right), abs(w.right - v.left)) < w.height
                for v in words
            ):
                # An OCR'd prefix next to a separator or detached suffix is incomplete.
                continue
            hits.append(hit("drawing_id", w, "Drawing number", method))
    ids.extend(tables)
    if ids or hits:
        for anchor in revs[:15]:
            if anchor.token == "REVISION" and any(
                v.token in {"KEY", "REFERENCING", "CODES", "GUIDE", "LEGEND"}
                and 0 <= v.left - anchor.right < anchor.height
                and abs(v.cy - anchor.cy) < 0.45 * anchor.height
                for v in words
            ):
                continue
            # The bottom of an issue history may directly border the
            # numbered sheet grid. A date plus rows of approval headings
            # identify the history column even when it is the only Rev.
            neighbours = {
                v.token
                for v in words
                if abs(v.cy - anchor.cy) < max(6, anchor.height * 1.8)
                and 0 < v.left - anchor.right < 140
            }
            if (
                "DATE" in neighbours
                and len(
                    neighbours
                    & {"PURPOSE", "DESCRIPTION", "CHECKED", "APPROVED", "AUTHORISED", "DRAWN"}
                )
                >= 2
            ):
                continue
            # In "Rev. Status" the value is a suitability code. Do not
            # mistake it for the separately headed revision below.
            if any(
                s.token == "STATUS"
                and 0 <= s.left - anchor.right <= anchor.height
                and abs(s.cy - anchor.cy) <= anchor.height * 0.5
                for s in status
            ) and any(
                a != anchor
                and abs(a.left - anchor.left) < 12
                and any(abs(a.cy - d.cy) < 6 for d in ids)
                for a in revs
            ):
                continue
            # Exclude history rows with approval columns when another revision
            # label is inside the number block. Initials are valid-looking codes.
            if any(
                abs(anchor.cy - v.cy) < anchor.height
                and v.token in {"DRAWN", "AUTHORISED", "REVIEWED", "DESCRIPTION"}
                and 0 < v.left - anchor.right < 95
                for v in words
            ) and any(
                abs(v.left - i.left) < abs(anchor.left - i.left) and abs(v.cy - i.cy) < 55
                for i in ids
                for v in revs
            ):
                continue
            if not any(
                abs(anchor.cy - a.cy) < 55
                and abs(anchor.left - a.left) < 340
                and (a.token not in {"DRAWING", "DRAWI"} or a.left < anchor.left)
                for a in ids
            ):
                continue
            end = _stage_heading(anchor, words)
            options = [
                w
                for w in near_words(anchor, words, 1000)
                if _valid_revision(w, method)
                and w.cy < end
                and w.height >= anchor.height * 0.7
                and w.left < anchor.right + max(20, anchor.height * 3)
                and not any(
                    s.token in {"SUITABILITY", "STATUS"}
                    and abs(s.left - anchor.left) < max(3, anchor.height)
                    and anchor.cy + anchor.height < s.cy < w.cy + 0.2 * w.height
                    for s in status
                )
            ]
            if (
                len(options) > 1
                and anchor.token == "REVISION"
                and any(
                    w.right <= anchor.right + 3 and w.left >= anchor.left - 2 and reliable(w, 85)
                    for w in options
                )
            ):
                # Exclude border grid references one column beyond the printed label.
                options = [w for w in options if w.left - anchor.right < max(14, 3 * anchor.height)]
            if (
                method == "layout"
                and len(options) == 2
                and anchor.token == "REVISION"
                and any(
                    h["key"] == "drawing_id"
                    and h["bbox"][2] < anchor.left
                    and abs(h["bbox"][1] - options[0].top) < 3
                    for h in hits
                )
            ):
                # Tracking can split the two glyphs centred under a revision heading.
                first, last = sorted(options, key=lambda t: t.left)
                if (
                    re.fullmatch("[A-Z]", first.text)
                    and re.fullmatch("[0-9]", last.text)
                    and first.left >= anchor.left - 1
                    and last.right <= anchor.right + 1
                    and abs(first.cy - last.cy) < 1
                    and abs(first.height - last.height) < 1
                    and 0 < last.left - first.right < first.height * 0.35
                ):
                    options = [join([first, last], "")]
            if method == "layout" and "SHEET" in neighbours:
                # Exclude the adjoining sheet before merging duplicates.
                # Both legitimate cells may independently contain "1".
                stops = [
                    (anchor.right + v.left) / 2
                    for v in words
                    if v.token == "SHEET"
                    and 0 < v.left - anchor.right < 8 * anchor.height
                    and abs(v.cy - anchor.cy) < 0.5 * anchor.height
                ]
                if stops:
                    options = [v for v in options if v.cx < min(stops)]
            for w in _pick(options)[:3]:
                hits.append(hit("revision", w, "Revision", method))
        hits.extend(status_hits(words, status, method))
    if method == "layout" and any(w.token == "SHEET" for w in words):
        sheet_column(words, hits)
    if len(component_hits) == 2:
        # The same block can print the concatenated filename directly
        # above its component grid. Only split an exact, local repeat.
        number, issue = component_hits
        left, top, right, _ = number["bbox"]
        combined = number["value"] + "-" + issue["value"]
        hits = [
            item
            for item in hits
            if not (
                item["key"] == "drawing_id"
                and item["value"] == combined
                and left - 10 < item["bbox"][0] < right
                and 0 < top - item["bbox"][3] < 32
            )
        ]
    seen = set()
    result = []
    for item in hits:
        key = (item["key"], item["value"], tuple(item["bbox"]))
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result[:16]


def proposed_title(words):
    """Flag a proposed drawing heading alongside an actual record mark."""
    for w in words:
        if (
            w.token != "PROPOSED"
            or w.left < 600
            or w.cy < 600
            or w.height < 5
            or not reliable(w, 85)
        ):
            continue
        if not any(
            v.token in {"DRAWING", "TITLE", "DRAWINGTITLE"}
            and reliable(v, 80)
            and -5 < w.left - v.left < 105
            and 0 < w.cy - v.cy < 26
            for v in words
        ):
            continue
        if any(
            v.token
            and reliable(v, 85)
            and 0 < v.left - w.right < w.height
            and abs(v.cy - w.cy) < w.height / 2
            for v in words
        ):
            return True
    return False


def construction_history(words):
    """Flag a construction issue mentioned on a marked page, without assigning its status."""
    if not any(w.token == "CONSTRUCTION" for w in words):
        return False
    for row in lines(words):
        for a, b, c in zip(row, row[1:], row[2:]):
            if (
                (a.token, b.token, c.token) == ("FINAL", "CONSTRUCTION", "ISSUE")
                and all(reliable(w, 85) for w in (a, b, c))
                and -1 <= b.left - a.right < b.height
                and -1 <= c.left - b.right < b.height
            ):
                return True
    return False


def competing_issue(words, method):
    """Check the actual issue cell, away from the construction history and notes."""
    labels = [w for w in words if w.token in {"STATUS", "SUITABILITY", "STAGE"} and reliable(w, 80)]
    if not labels:
        return
    for w in words:
        if w.token != "AWAITING" or not reliable(w, 85):
            continue
        following = [
            v
            for v in words
            if v.token == "APPROVAL"
            and reliable(v, 85)
            and abs(w.cy - v.cy) < w.height * 0.4
            and 0 <= v.left - w.right < w.height
        ]
        if len(following) == 1 and any(
            q.token == "STATUS" and -3 < w.cy - q.cy < 24 and -5 < w.left - q.left < 35
            for q in labels
        ):
            phrase = join([w, following[0]])
            return {"raw": phrase.text, "method": method, "bbox": bbox(phrase)}
    for row in lines(words):
        for i, w in enumerate(row):
            if w.token not in {"CONSTRUCTION", "TENDER", "PRELIMINARY", "DRAFT", "PROPOSED"}:
                continue
            start = i
            if (
                i
                and row[i - 1].token in {"FOR", "FINAL"}
                and 0 <= w.left - row[i - 1].right < w.height
            ):
                start -= 1
            phrase = join(row[start : i + 1])
            if not reliable(phrase, 85) or phrase.height < 4:
                continue
            if (i + 1 < len(row) and row[i + 1].left - w.right < w.height) or (
                start
                and row[start - 1].token not in {"STATUS", "STAGE", "SUITABILITY"}
                and phrase.left - row[start - 1].right < w.height
            ):
                continue
            for label in labels[:18]:
                if (
                    0 < phrase.cy - label.cy < 24
                    and -28 <= phrase.left - label.left < 34
                    and phrase.height >= label.height * 0.85
                    and phrase.top >= label.bottom - label.height * 0.2
                ) or (
                    abs(label.cy - phrase.cy) < phrase.height / 2
                    and 0 < phrase.left - label.right < 16
                ):
                    return {"raw": phrase.text, "method": method, "bbox": bbox(phrase)}


def _listed_option(words):
    # A word such as "constructed" in a sentence can align with unrelated
    # "information". Require a complete as-built phrase for a choice.
    if not any(w.token in STAMP | {"AS"} for w in words):
        return False
    for row in lines(words):
        for i, w in enumerate(row):
            if w.token not in STAMP | {"AS"}:
                continue
            parts = _stamp_words(row, i)
            if not parts or not _status_choice(words, join(parts)):
                continue
            if i and row[i - 1].token in {"NOT", "WORKS", "PROVIDE", "REFLECTS"}:
                continue
            end = i + len(parts)
            if end < len(row) and row[end].token in {"DRAWING", "INFORMATION", "SURVEY"}:
                continue
            if any(
                re.fullmatch(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}", v.text) and abs(v.cx - w.cx) < 100
                for v in row
            ):
                continue
            return True
    return False


def status_warnings(words):
    """Surface literal adverse issue marks. Absence never certifies a current issue."""
    options = _listed_option(words)
    # A civil detail can say "void area" or "void filled". Keep the
    # standalone cancellation and avoid treating these as issue stamps.
    physical = {
        a
        for row in (lines(words) if any(w.token == "VOID" for w in words) else [])
        for a, b in zip(row, row[1:])
        if a.token == "VOID"
        and b.token in {"AREA", "FILLED", "BENEATH", "RATIO", "SPACE"}
        and 0 < b.left - a.right < a.height
    }
    if any(w.token == "VOID" for w in words):
        physical.update(
            b
            for row in lines(words)
            for a, b in zip(row, row[1:])
            if b.token == "VOID"
            and b.text.endswith(")")
            and re.fullmatch(r"\d{1,2}(?:\.\d+)?%", a.text)
            and 0 < b.left - a.right < b.height
        )
    return sorted(
        ({"check_status_options"} if options else set())
        | {
            "check_" + w.token.lower()
            for w in words
            if w.token
            in {"SUPERSEDED", "WITHDRAWN", "OBSOLETE", "CANCELLED", "PRELIMINARY", "VOID"}
            and reliable(w, 75)
            and w not in physical
            and not (options and w.token == "PRELIMINARY")
            and w.height >= 5
        }
    )
