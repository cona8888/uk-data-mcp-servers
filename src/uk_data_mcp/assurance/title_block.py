"""Find the relationship between title-block labels and values on a rendered sheet.

Boxes are fractions of the displayed page in thousandths, with origin at top left.
No drawing identifiers, client templates or file names are used for matching.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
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

    @property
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


def lines(words):
    """Group by vertical centre. Ignore isolated specks when estimating the baseline."""
    rows = []
    # Match compatible baselines, not just the preceding item in the PDF.
    # Tall symbols on the plan must not fuse two lines of smaller lettering.
    for w in sorted(words, key=lambda t: (t.cy, t.left)):
        for row in reversed(rows[-8:]):
            anchor = row[0]
            if w.cy - anchor.cy <= max(0.65, 0.61 * min(anchor.height, w.height)) and max(
                anchor.height, w.height
            ) <= 2.6 * min(anchor.height, w.height):
                row.append(w)
                break
        else:
            rows.append([w])
    return [sorted(row, key=lambda w: w.left) for row in rows]


def words_from_glyphs(chars, aspect):
    """Reconstruct runs without trusting the PDF content stream's reading order."""
    out = []
    for row in lines(chars):
        run = []
        gap = max(0.15, median(w.height for w in row) * aspect * 0.16)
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
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]*[A-Za-z0-9]", value, re.ASCII)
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
            elif norm in {"DRAWING", "DWG", "DRG", "DRWG", "DRAWINGN", "DRAWI", "ORG"}:
                if following and following.token in {"NO", "N0", "ID", "NUMBER", "REF", "NR"}:
                    if norm == "ORG" and (w.confidence is None or not i):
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
        {"PIN", "PROJECT", "PROJECTID"},
        {"ORIGINATOR"},
        {"VOLUME", "VOLUMESYSTEM"},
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
                    and 0.45 * w.height < (x.cy - w.cy) * direction < max(2.7 * w.height, 7)
                    and (len(group) != 3 or x.cy < min(v.cy for v in headers[3:]))
                    and (not parts or x.cy > max(v.cy for v in parts) + w.height * 0.5)
                    and re.fullmatch("[A-Z0-9_]{1,22}", x.text)
                    and not heading(x.text)
                ]
                if len(candidates) == 2 and i == 0 and len(group) == 4:
                    # A location may include a space. It still has to be a single cell.
                    a, b = sorted(candidates, key=lambda q: q.left)
                    if (
                        0 < b.left - a.right < max(a.height, b.height)
                        and abs(a.cy - b.cy) < min(a.height, b.height) * 0.4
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
    alternatives = {"PRELIMINARY", "CONSTRUCTION", "TENDER", "DRAFT", "PROPOSED", "APPROVAL"}
    return any(
        w.token in alternatives
        and reliable(w, 65)
        and (
            (abs(stamp.left - w.left) < 15 and abs(stamp.cy - w.cy) < 28)
            or (abs(stamp.cy - w.cy) < 5 and abs(stamp.left - w.left) < 95)
        )
        for w in words
    )


def status_hits(words, labels, method):
    found = []
    # Small, low-confidence flecks under scan lettering can split a stamp.
    for row in lines([w for w in words if w.height > 1.5 or reliable(w, 45)]):
        for i, w in enumerate(row):
            if w.token in {"ASBUILT", "ASCONSTRUCTED"}:
                stamp = w
                rest = row[:i] + row[i + 1 :]
            elif (
                w.token == "AS"
                and i + 1 < len(row)
                and row[i + 1].token in {"BUILT", "CONSTRUCTED"}
                and row[i + 1].left - w.right <= max(8, w.height)
            ):
                stamp = join(row[i : i + 2])
                rest = row[:i] + row[i + 2 :]
            else:
                continue
            # A mention in the revision history, a note or a filename is not a status.
            if not reliable(stamp, 65) or _status_choice(words, stamp):
                continue
            adjacent = [
                v
                for v in rest
                if v.token
                and min(abs(v.right - stamp.left), abs(v.left - stamp.right))
                < max(8, stamp.height * 1.2)
            ]
            title = (
                len(adjacent) == 1
                and adjacent[0].token == "DRAWING"
                and adjacent[0].left >= stamp.right
                and any(
                    w.token == "TITLE"
                    and abs(w.left - stamp.left) < 40
                    and 0 < stamp.cy - w.cy < 15
                    for w in words
                )
            )
            if not title and any(x.token not in {"STATUS", "STAGE"} for x in adjacent):
                continue
            below = any(
                stamp.left >= q.left - 8 and stamp.left - q.left < 53 and 0 < stamp.cy - q.cy < 30
                for q in labels
            )
            inline = (
                len(adjacent) == 1
                and adjacent[0].token in {"STATUS", "STAGE"}
                and adjacent[0].left < stamp.left
            )
            if (
                below
                or inline
                or title
                or (stamp.height >= 9 and not adjacent and stamp.left > 530)
            ):
                found.append(
                    hit("document_type", stamp, "As-built stamp", method, value="as-built")
                )
    return found


def recognise(words, method, extra_cells=()):
    """Propose only explicit sheet metadata. No engineering values come from geometry."""
    ids, revs, status = anchors(words)
    hits = []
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
        component_scope = [w for w in scope if w.cy < ident.cy + 44]
        # Keep all bottom-row headers if a taller layout has room for two lines.
        if not any(w.token == "ROLE" for w in component_scope):
            component_scope = scope
        split = segmented(component_scope) if 7 <= len(component_scope) < 130 else None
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
            continue
        if sum(w.token in {"ORIGINATOR", "LOCATION", "VOLUME", "ROLE"} for w in scope) >= 2:
            continue
        choices = [
            w
            for w in near_words(ident, words, stop)
            if drawing_number(w.text) and reliable(w, 70) and w.height >= ident.height * 0.60
        ]
        if ident.token in {"DRAWING", "DRAWI", "ORGNO"}:
            choices = [w for w in choices if len(w.text) >= 7 and re.search(r"[/_-]", w.text)]
        for w in _pick(choices)[:3]:
            hits.append(hit("drawing_id", w, "Drawing number", method))
    if ids or hits:
        for anchor in revs[:15]:
            if not any(
                abs(anchor.cy - a.cy) < 55
                and abs(anchor.left - a.left) < 340
                and (a.token not in {"DRAWING", "DRAWI"} or a.left < anchor.left)
                for a in ids
            ):
                continue
            options = [
                w
                for w in near_words(anchor, words, 1000)
                if revision(w.text)
                and reliable(w, 75)
                # High-risk O/0 and I/1 pairs are left for review, never silently corrected.
                and not (method == "ocr" and re.fullmatch(r"[A-Z][OI][0-9]+", w.text))
                and w.height >= anchor.height * 0.7
                and w.left < anchor.right + max(20, anchor.height * 3)
            ]
            for w in _pick(options)[:3]:
                hits.append(hit("revision", w, "Revision", method))
        hits.extend(status_hits(words, status, method))
    seen = set()
    result = []
    for item in hits:
        key = (item["key"], item["value"], tuple(item["bbox"]))
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result[:16]


def status_warnings(words):
    """Surface literal adverse issue marks. Absence never certifies a current issue."""
    options = any(
        w.token in {"ASBUILT", "ASCONSTRUCTED"} and _status_choice(words, w) for w in words
    )
    return sorted(
        ({"check_status_options"} if options else set())
        | {
            "check_" + w.token.lower()
            for w in words
            if w.token
            in {"SUPERSEDED", "WITHDRAWN", "OBSOLETE", "CANCELLED", "PRELIMINARY", "VOID"}
            and reliable(w, 75)
            and not (options and w.token == "PRELIMINARY")
            and w.height >= 5
        }
    )
