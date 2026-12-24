"""Find the relationship between title-block labels and values on a rendered sheet.

Boxes are fractions of the displayed page in thousandths, with origin at top left.
No drawing identifiers, client templates or file names are used for matching.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
    baseline = None
    for w in sorted(words, key=lambda t: t.cy):
        # Tiny symbols elsewhere on a plan must not split a long identifier
        # between two rows. Anchor each row to its tallest glyph.
        if baseline is None or w.cy - baseline.cy > 0.58 * max(baseline.height, w.height):
            rows.append([])
            baseline = w
        elif w.height > baseline.height:
            baseline = w
        rows[-1].append(w)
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
    return re.sub(r"[^a-z0-9]", "", value.casefold()) in HEADINGS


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


def segmented(words):
    """Read divided UK drawing numbers only when both labelled component rows exist."""
    words = [w for w in words if w.text and (w.confidence is None or w.confidence >= 45)]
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
        match = [w for w in words if w.token in alternatives]
        if len(match) != 1:
            return
        headers.append(match[0])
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
                    if w.left - 3 <= x.cx < limit
                    and 0.45 * w.height < (x.cy - w.cy) * direction < max(2.7 * w.height, 7)
                    and (len(group) != 3 or x.cy < min(v.cy for v in headers[3:]))
                    and (not parts or x.cy > max(v.cy for v in parts) + w.height * 0.5)
                    and re.fullmatch("[A-Z0-9_]{1,22}", x.text)
                    and not heading(x.text)
                ]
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
    if not re.search(r"\d", parts[0].text) or not parts[-1].text.isdigit():
        return
    composed = join(parts, "-")
    if drawing_number(composed.text):
        return composed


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
            if not reliable(stamp, 65):
                continue
            adjacent = [
                v
                for v in rest
                if v.token
                and min(abs(v.right - stamp.left), abs(v.left - stamp.right))
                < max(8, stamp.height * 1.2)
            ]
            if any(x.token not in {"STATUS", "STAGE"} for x in adjacent):
                continue
            below = any(
                stamp.left >= q.left - 8 and stamp.left - q.left < 53 and 0 < stamp.cy - q.cy < 30
                for q in labels
            )
            if below or (stamp.height >= 9 and not adjacent and stamp.left > 530):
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
        stop = min([w.left for w in neighbours if abs(w.cy - ident.cy) < 8] or [1000])
        scope = [
            w for w in words if ident.left - 5 <= w.cx < stop and ident.cy < w.cy < ident.cy + 44
        ]
        split = segmented(scope) if 7 <= len(scope) < 130 else None
        if not split and extra_cells:
            split = segmented(
                [
                    w
                    for w in extra_cells
                    if ident.left - 5 <= w.cx < stop and ident.cy < w.cy < ident.cy + 44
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
            if not any(abs(anchor.cy - a.cy) < 55 and abs(anchor.left - a.left) < 340 for a in ids):
                continue
            options = [
                w
                for w in near_words(anchor, words, 1000)
                if revision(w.text)
                and reliable(w, 75)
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
    return sorted(
        {
            "check_" + w.token.lower()
            for w in words
            if w.token
            in {"SUPERSEDED", "WITHDRAWN", "OBSOLETE", "CANCELLED", "PRELIMINARY", "VOID"}
            and reliable(w, 75)
            and w.height >= 5
        }
    )
