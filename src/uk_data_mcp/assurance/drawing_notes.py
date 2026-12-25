"""Read short, printed UK drainage, surfacing and road-marking specifications.

Each grammar must match a complete local line or an aligned continuation. It can
only contribute a positioned review note. A gap, road diagram number, slope,
material class or quantity never supplies a measurement.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .title_block import join

# The named group identifies the printed number. Include the unit on each
# reading even when unrelated dimensions, ratings and standards share a row.
_MM = r"(?P<size>[1-9]\d{0,4}(?:\.\d{1,3})?)mm"
_UNIT = r"(?P<size>[1-9]\d{0,4}(?:\.\d{1,3})?)(?P<unit>mm|m|cm)"
_LIMIT = re.compile(
    r"(?:\b(?:min(?:imum)?|max(?:imum)?|approx(?:imately)?|not|typ(?:ical)?|"
    r"nom(?:inal)?|less|more|between|or|range|tolerance|varies|except|if|unless)\b|"
    r"[±<>≥≤~≈=×%])",
    re.I,
)
_DIA = r"(?:ø|⌀|∅)"
_SYMBOL = re.compile(rf"(?:{_DIA}\s*)?{_MM}(?:\s*{_DIA})?", re.I)
_CONTEXT = "Drawing specification, verify the detail and issue on the original"


def _line(row):
    return " ".join(w.text for w in row)


def _reading(row, match, kind, label, candidate, *, context=_CONTEXT):
    # Locate by character offset even if identical quantities occur twice.
    start, end = match.span("size")
    pos = 0
    for i, w in enumerate(row):
        if pos <= start and end <= pos + len(w.text):
            unit = (match.groupdict().get("unit") or "mm").lower()
            if "unit" in match.groupdict() and match.end("unit") > pos + len(w.text):
                w = join(row[i : i + 2])
            hit = candidate(kind, label, w, match["size"], unit, "value", "layout", ref=join(row))
            if hit:
                yield {**hit, "context": context}
            return
        pos += len(w.text) + 1


def _diameters(row, text, candidate):
    for m in _SYMBOL.finditer(text):
        if not re.search(_DIA, m[0], re.I):
            continue
        left, right = text[: m.start()], text[m.end() :]
        # Never complete a long number or a range from its last few digits.
        if (left and not left.endswith(" ")) or (right and not right.startswith(" ")):
            continue
        if not re.fullmatch(
            r"(?:existing |proposed |new |ex\.? |(?:surface |foul )?(?:water |sewer )?"
            r"(?:drains?|pipes?|culverts?|ducts?) |"
            r"(?:\d{1,2}\. )?(?:all )?(?:tails to down pipes|drain and sewer pipes|"
            r"pipes|drains|ducts|culverts) (?:are |to be |shall be ))?",
            left,
            re.I,
        ):
            continue
        if not re.fullmatch(
            r"(?: (?:culverted(?: \w+)?|pipes?|drains?|existing|culverts?|ducts?|"
            r"uno\.?|and laid|sewer|foul|storm|concrete|plastic|hdpe|upvc))?",
            right,
            re.I,
        ):
            continue
        if re.search(r"\b(?:level|depth|width|radius|bore|chainage|fall|gradient)\b", left, re.I):
            continue
        yield from _reading(row, m, "diameter", "Diameter symbol", candidate)


def _pattern(expression, kind, label):
    return re.compile(expression, re.I), kind, label


_NOTES = (
    _pattern(
        rf"(?:\w{{1,3}} \d{{2,3}}x\d{{2,3}} )?{_MM} upstand"
        r"(?: e\.?g\.? (?:shared access kerb edge|dropped kerbing to|vehicle))?",
        "height",
        "Kerb upstand",
    ),
    _pattern(
        rf"{_MM} (?:topsoil|subsoil)",
        "thickness",
        "Soil layer thickness",
    ),
    _pattern(
        rf"{_MM} subsoil cover",
        "cover",
        "Subsoil cover",
    ),
    _pattern(
        rf"{_MM} (?:thick (?:ground bearing |suspended )?(?:concrete )?|c\d{{2}}/\d{{2}} )slab\.?",
        "thickness",
        "Slab thickness",
    ),
    _pattern(
        rf"{_MM} (?:m\d{{1,2}} )?mortar bed(?: to)?",
        "thickness",
        "Mortar bed thickness",
    ),
    _pattern(
        rf"(?:mineral wool insulation|cement board(?: fixed to sfs)?), {_MM}",
        "thickness",
        "Material thickness",
    ),
    _pattern(
        rf"(?:on )?{_MM} dp\.? (?:in-?situ concrete (?:screed|slab|base)"
        r"(?: with [a-z]\d{2,4} mesh(?: strips)?)?|solid prestressed slab)",
        "depth",
        "Concrete depth",
    ),
    _pattern(
        r"\d+(?:\.\d+)?m[²2] x (?P<size>(?:0\.\d{1,3}|[1-9]\d{0,4}(?:\.\d{1,3})?))"
        r"(?P<unit>mm|cm|m) deep soakaway",
        "depth",
        "Soakaway depth",
    ),
    _pattern(rf"mounting height: {_MM}, at post", "height", "Mounting height at post"),
    _pattern(rf"post \d{{1,2}} length: {_MM}", "length", "Post length"),
    _pattern(
        rf"(?:type |existing )?[a-z]{{1,3}}\d? kerb with {_MM} upstand(?: at(?: crossings?)?)?",
        "height",
        "Kerb upstand",
    ),
    _pattern(
        rf"(?:single|double) yellow lines? ?\({_MM}\)",
        "width",
        "Yellow line width in key",
    ),
    _pattern(
        rf"bund {_UNIT} high",
        "height",
        "Bund height",
    ),
    _pattern(
        rf"{_MM} deep frame\.(?: mortar haunch is to stop)?",
        "depth",
        "Frame depth",
    ),
    _pattern(
        rf"{_MM} in[- ]situ concrete surround(?: - gen\d)?",
        "thickness",
        "Concrete surround thickness",
    ),
    _pattern(
        rf"{_MM} (?:permeable )?block paving(?: to bs en \d+(?: &)?)?",
        "thickness",
        "Block paving thickness",
    ),
    _pattern(
        rf"{_MM} (?:coarse )?sand laying course(?: to bs \d+(?:-\d+)?(?: category [ivx]+)?)?",
        "thickness",
        "Laying course thickness",
    ),
    _pattern(
        rf"(?:[a-zŵŷ]+ )?peipiau {_MM} (?:plastic|plastig|concrit)",
        "diameter",
        "Pipe size (peipiau), check diameter basis",
    ),
    _pattern(
        rf"(?:in \d+mm letter laid at )?{_MM} cover in (?:footways?|roads?|carriageways?)"
        r"(?: and| \(size and quantity indicated\))?",
        "cover",
        "Service cover",
    ),
    _pattern(
        rf"(?:(?:single|double) door )?{_MM} wide feeder pillar(?: \(as [a-z]+)?",
        "width",
        "Feeder pillar width",
    ),
    _pattern(
        rf"(?:c\d{{1,2}} |gen\d )?concrete surround {_MM} thick(?: with(?: sulphate)?)?",
        "thickness",
        "Concrete surround thickness",
    ),
    _pattern(
        rf"{_MM} thick (?:gen\d concrete surround(?: to)?|rc slab(?: with)?)",
        "thickness",
        "Concrete thickness",
    ),
    _pattern(
        rf"{_MM} thickness with [ab]\d{{2,4}} mesh(?: to each)?",
        "thickness",
        "Reinforced section thickness",
    ),
    _pattern(
        rf"(?:\d{{2,4}}x\d{{2,4}} - )?frame depth {_MM}\)?",
        "depth",
        "Frame depth",
    ),
    _pattern(
        rf"(?:n n no\. )?{_MM} diameter (?:black duct|high density polyethylene,"
        r" smooth (?:single|double) wall \w+ (?:service )?duct,?)(?: [\w, ]+)?",
        "diameter",
        "Duct diameter",
    ),
    _pattern(
        rf"(?:concrete surround \d{{2,4}}mm from frame to a )?depth of {_MM} to "
        r"(?:all )?duct access chambers(?: in (?:verge|footway|carriageway))?",
        "depth",
        "Access chamber surround depth",
    ),
    _pattern(
        r"(?P<size>[1-9]\d?(?:\.\d+)?) (?P<unit>m)etres? high (?:steel |concrete )?(?:lighting )?"
        r"column(?: with [a-z ]+)?",
        "height",
        "Column height",
    ),
    _pattern(
        rf"(?:[a-z]+/[\d.]+ )?\(text {_MM} high\)",
        "height",
        "Marking text height",
    ),
    _pattern(
        rf"(?:[a-z]+ )?['‘]h['’] marking - {_MM} wide line,?",
        "width",
        "H marking line width",
    ),
    _pattern(
        rf"with {_UNIT} end bars",
        "length",
        "Marking end bar length",
    ),
)

_MARKING = re.compile(
    r"(?:(?:\d+ )?(?:centre line|boundary line|(?:give way|edge of carriageway|stop line|lane|"
    r"hatched) markings?|[a-z ]+ arrow),? )?"
    r"(?:\d{1,5}mm mark, )?(?:\d{1,5}mm gap, )?"
    r"\d{1,5}mm wide[;,]?(?: to diagram [\d.]+)?",
    re.I,
)
_MARK = re.compile(rf"{_MM} (?:mark|line)\b", re.I)
_WIDTH = re.compile(rf"{_MM} wide\b", re.I)
_DASH = re.compile(
    r"\d{1,5}mm line, \d{1,5}mm gap, \d{1,5}mm wide, vary gap to suit size of bay", re.I
)


def _paired_rows(rows):
    """Join complete line-and-gap legends only across the next aligned baseline."""
    endings = [other for other in rows if other[0].token in {"GAP", "WIDE"} and len(other) < 15][
        :50
    ]
    for row in rows:
        if not 2 <= len(row) <= 17 or not re.fullmatch(r"\d{1,5}mm", row[-1].text, re.I):
            continue
        if not any(v.token in {"MARK", "LINE"} for v in row):
            continue
        fig = row[-1]
        near = [
            other
            for other in endings
            if 0.74 * fig.height <= other[0].cy - fig.cy <= 1.6 * fig.height
            and any(abs(other[0].left - v.left) <= 2 for v in row[:2])
            and 0.65 < other[0].height / fig.height < 1.5
        ]
        if len(near) == 1:
            yield row + near[0]


def _markings(row, text, candidate):
    if not (_DASH.fullmatch(text) or _MARKING.fullmatch(text)):
        return
    if not re.search(r"\b(?:line|mark|markings?|arrow)\b", text, re.I):
        return
    for regex, kind, label in (
        (_MARK, "length", "Road marking length"),
        (_WIDTH, "width", "Road marking width"),
    ):
        if m := regex.search(text):
            yield from _reading(
                row, m, kind, label, candidate, context="Road marking specification"
            )


def _schedules(row, text, candidate):
    if m := re.fullmatch(rf"[1-9]\d? x {_MM} (?:wallboards?|plasterboards?|boards?)", text, re.I):
        yield from _reading(
            row,
            m,
            "thickness",
            "Individual board thickness",
            candidate,
            context="One board only, check layer count and overall build-up",
        )
    if re.fullmatch(r"width: \d{1,5}mm, height: \d{1,5}mm", text, re.I):
        for m, field in zip(re.finditer(_MM, text, re.I), ("width", "height")):
            yield from _reading(row, m, field, field.capitalize(), candidate)
    # A count and a steel grade may be on the same line as several
    # strand diameters. A section width is a different measurement.
    if re.fullmatch(
        r"(?:\d{1,3}no\.? \d{1,3}(?:\.\d+)?mm [Øø∅⌀] \+ ){0,3}"
        r"\d{1,3}no\.? \d{1,3}(?:\.\d+)?mm [Øø∅⌀] [a-z]\d{3,4}[a-z0-9]* strands "
        r"per \d+(?:\.\d+)?m wide plank(?: \))?",
        text,
        re.I,
    ):
        for m in re.finditer(rf"{_MM} {_DIA}", text, re.I):
            yield from _reading(row, m, "diameter", "Strand diameter", candidate)
        if m := re.search(rf"per {_UNIT} wide plank", text, re.I):
            yield from _reading(row, m, "width", "Plank width", candidate)


def wrap_constraints(rows):
    """Find lines where a wrapped qualifier could be mistaken for a fixed size.

    Compare the adjacent lines in the same column. Use narrow horizontal bins
    and cap the local search so a large sheet cannot cause a quadratic scan.
    """
    qualifiers = defaultdict(list)
    prefix = re.compile(
        r"(?:\b(?:not exceeding|less than|more than|up to|at least|no greater than|"
        r"no less than|between|min(?:imum)?|max(?:imum)?|nom(?:inal)?|approx(?:imately)?)"
        r"[.:]?|[<>≤≥±~])$",
        re.I,
    )
    suffix = re.compile(r"^(?:min(?:imum)?|max(?:imum)?|nominal|or greater|or less)\b", re.I)
    for row in rows:
        anchor = row[0]
        if not 1 <= anchor.height <= 30:
            continue
        text = _line(row)
        if prefix.search(text):
            qualifiers[int(anchor.left // 10)].append((anchor, 1))
        if suffix.search(text):
            qualifiers[int(anchor.left // 10)].append((anchor, -1))
    if not qualifiers:
        return set()
    blocked = set()
    for row in rows:
        first = row[0]
        if not 1 <= first.height <= 30:
            continue
        band = int(first.left // 10)
        for n in range(band - 1, band + 2):
            near = qualifiers.get(n, ())
            if len(near) > 100 or any(
                abs(a.left - first.left) < min(9, first.height * 1.25)
                and 0.6 < a.height / first.height < 1.8
                and 0.6 < direction * (first.cy - a.cy) / first.height < 2
                for a, direction in near
            ):
                blocked.add(first)
                break
    return blocked


def section_widths(words, candidate):
    """Match cross-section widths to centred captions, including named verges.

    An isolated number could be a level. Require at least two aligned
    metre values, one with an explicit carriageway or footway caption.
    Do not transfer the unit, read an offset or calculate between points.
    """
    values = [w for w in words if re.fullmatch(r"[0-9]{1,2}\.\d{1,3}m", w.text, re.I)]
    if not 2 <= len(values) <= 64:
        return
    routes = {"CARRIAGEWAY", "FOOTWAY", "CYCLEWAY", "FOOTWAYCYCLEWAY", "SHAREDWAY"}
    pairs = []
    for v in values:
        h = v.height
        if not 1.5 <= h <= 15:
            continue
        tags = [
            a
            for a in words
            if 0.65 < a.height / h < 1.6
            and 0.85 * h < v.cy - a.cy < 1.9 * h
            and abs(a.cx - v.cx) <= h * 0.55
            and a.token
        ]
        if len(tags) != 1 or tags[0].token not in routes | {"VERGE", "STRIP", "RESERVE"}:
            continue
        tag = tags[0]
        labels = [tag]
        if tag.token in {"STRIP", "RESERVE"}:
            above = [
                a
                for a in words
                if 0.85 * h < tag.cy - a.cy < 1.9 * h
                and abs(a.cx - tag.cx) < h * 0.55
                and a.token == ("MAINTENANCE" if tag.token == "STRIP" else "CENTRAL")
            ]
            if len(above) != 1:
                continue
            labels.insert(0, above[0])
        if any(
            a != v
            and abs(a.cy - v.cy) < 0.7 * h
            and max(v.left - a.right, a.left - v.right) < 0.95 * h
            for a in words
        ) or any(
            a not in labels
            and abs(a.cx - tag.cx) < 7 * h
            and abs(a.cy - tag.cy) < 2 * h
            and (_LIMIT.search(a.text) or a.token in {"VARIES", "MIN", "MAX", "VARIABLE"})
            for a in words
        ):
            continue
        if all(re.fullmatch(r"[a-zA-Z]+(?:[/ -][a-zA-Z]+)?", a.text) for a in labels):
            pairs.append((tag, v, join(labels)))
    for tag, v, label in pairs:
        if not any(
            (tag.token in routes or other.token in routes)
            and abs(x.cy - v.cy) < v.height * 0.48
            and abs(tag.cy - other.cy) < v.height * 0.48
            and abs(x.cx - v.cx) > v.height * 3
            for other, x, _ in pairs
        ):
            continue
        if item := candidate(
            "width", label.text + " width", v, v.text[:-1], "m", "value", "layout", ref=label
        ):
            yield {**item, "context": "Cross-section label, check the width at this section only"}


def continued_layers(rows, candidate):
    """Require a single aligned specification clause on the following line."""
    ends = [
        row
        for row in rows
        if re.fullmatch(
            r"(?:clause )?\d{2,4} (?:of )?shw and bs en \d{4,5}(?:-\d)?", _line(row), re.I
        )
    ]
    if not ends or len(ends) > 64:
        return
    for row in rows:
        m = re.fullmatch(
            rf"{_MM} ac ?\d{{1,2}} dense (?:surf|bin|base) \d{{1,3}}/\d{{1,3}} to( clause)?",
            _line(row),
            re.I,
        )
        if not m:
            continue
        fig = row[0]
        aligned = [
            r
            for r in ends
            if 0.6 * fig.height < r[0].cy - fig.cy < 1.9 * fig.height
            and 0.75 * fig.height < r[0].height < 1.3 * fig.height
            and (
                abs(join(r).cx - join(row).cx) < 1.2 * fig.height
                or abs(r[0].left - fig.left) < 0.6 * fig.height
            )
            and (r[0].token == "CLAUSE") != bool(m[2])
        ]
        if len(aligned) == 1:
            yield from _reading(
                row + aligned[0], m, "thickness", "Asphalt course thickness", candidate
            )


def note_readings(rows, candidate):
    for row in rows:
        if not 1 <= len(row) <= 24:
            continue
        text = _line(row)
        if not re.search(r"\d(?:mm|m | metre)", text, re.I) or _LIMIT.search(text):
            continue
        # The numbered legend key or a quantity symbol can sit in its
        # own column. Keep the complete size and its object together.
        start = int(row[0].text.isdigit() or row[0].text == "n")
        if any(
            b.left - a.right > 2 * min(a.height, b.height)
            for a, b in zip(row[start:], row[start + 1 :])
        ):
            continue
        yield from _diameters(row, text, candidate)
        yield from _schedules(row, text, candidate)
        for rule, kind, label in _NOTES:
            if m := rule.fullmatch(text):
                yield from _reading(row, m, kind, label, candidate)
                break
        yield from _markings(row, text, candidate)
    for row in _paired_rows(rows):
        yield from _markings(row, _line(row), candidate)
