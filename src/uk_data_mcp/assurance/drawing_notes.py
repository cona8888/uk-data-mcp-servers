"""Read short, printed UK drainage, surfacing and road-marking specifications.

Each grammar must match a complete local line or an aligned continuation. It can
only contribute a positioned review note. A gap, road diagram number, slope,
material class or quantity never supplies a measurement.
"""

from __future__ import annotations

import re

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
        for rule, kind, label in _NOTES:
            if m := rule.fullmatch(text):
                yield from _reading(row, m, kind, label, candidate)
                break
        yield from _markings(row, text, candidate)
    for row in _paired_rows(rows):
        yield from _markings(row, _line(row), candidate)
