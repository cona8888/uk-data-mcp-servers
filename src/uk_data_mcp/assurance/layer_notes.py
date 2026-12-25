"""Recognise printed layer specifications and explicitly labelled detail sizes.

A mix designation, count, area or strength class is never a layer thickness.
Keep each reference next to the figure. No totals or inferred dimensions.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .title_block import join

_BLOCK = re.compile(
    r"\b(?:min(?:imum)?|max(?:imum)?|nom(?:inal)?|approx(?:imately)?|up to|less|"
    r"typ(?:ical)?|unless|var(?:ies|iable)?|between|range|except|not|where|if|"
    r"more|greater|tolerance|exceeding|alternative|either|each way|centres|"
    r"about|nearly|circa|target|upwards|offset|maximum|advisory)\b"
    r"|[±<>≈~≥≤%]|\d\s*[-–—]\s*\d+(?:\.\d+)?\s*(?:mm|cm|m)\b",
    re.I,
)
_MM = r"([1-9]\d{0,3}(?:\.\d{1,3})?|0\.\d{1,3})mm"
_COUNT = r"(?:\d{1,2}\. )?"
_SPEC = "Printed specification, confirm the detail, scope and installed size"
_MATERIAL = re.compile(
    r"(?:surface|binder|wearing|base|surfacing) course|sub[ -]?base|base|capping|"
    r"(?:permeable|porous) paving(?: \d{1,3}(?: - [\d.]+m²)?)?",
    re.I,
)
_LAYER = re.compile(
    r"(?:of )?(?:"
    r"ac ?\d{1,2} (?:open |dense |hdm )?(?:surf(?:ace)?|bin(?:der)?|base)(?: course)?"
    r"(?: \d{1,3}/\d{1,3})?(?: rec)?(?: to (?:bs ?en ?\d{4,5}(?:-\d+)?|cl(?:ause)?\.? ?\d{2,4}))?[,\.]?"
    r"|hra (?:\([a-z]+\) )?\d{1,2}/\d{1,2}[a-z]? ?[a-z]? surf(?: \d{1,3}/\d{1,3})?(?: pen)?(?: to)?"
    r"|lean mix concrete|(?:granular )?type [1-3](?: granular material)?"
    r"(?: to(?: cl(?:ause)?\.? ?\d{2,4}(?: & \d{2,4})?)?)?"
    r"|hot rolled asphalt|compacted depth of(?: ac ?\d{1,2})?)",
    re.I,
)
_THICKNESS = re.compile(
    r"(?:thick (?:grade )?(?:st\d|c\d{1,2}(?:/\d{2})?) concrete|blinding(?: concrete)?|"
    r"thick (?:gen ?[1-3](?: concrete)?|concrete)|"
    r"thick (?:concrete (?:base|slab|surround)|high density,? low|pre-coat aluminium|"
    r"galv(?:anised)?(?: fixed to)?|[a-z]{2,24} (?:[a-z]\d\+?|by others\.?|insulation))|"
    r"[a-z]{3,24} (?:[a-z]\d\+? )?insulation|(?:membrane|insulation|waterproofing) layer)",
    re.I,
)
_KIND = re.compile(r"(?P<num>[1-9]\d{0,4}(?:\.\d{1,3})?|0\.\d{1,3})(?P<unit>m|cm|mm)", re.I)
_PARENS = re.compile(r"\(([1-9]\d{0,3})(?:mm)?", re.I)


def _text(row):
    return " ".join(w.text for w in row)


def _report(candidate, kind, tag, fig, number, ref, *, unit="mm", context=_SPEC):
    if item := candidate(kind, tag, fig, number, unit, "value", "layout", ref=ref):
        yield {**item, "context": context}


def _layer(row, candidate, headings):
    """Require a layer name or an explicit thickness, never just a material grade."""
    first = row[0]
    i = 0
    tag = None
    for n in (2, 1):
        if len(row) > n and _MATERIAL.fullmatch(_text(row[:n]).rstrip(":")):
            tag = join(row[:n])
            i = n
            break
    if tag and i < len(row) and row[i].text in {"-", ":"}:
        i += 1
    if i >= len(row):
        return
    fig = row[i]
    if m := re.fullmatch(_MM, fig.text, re.I):
        number = m[1]
    elif fig.text.isdigit() and i + 1 < len(row) and row[i + 1].token == "MM":
        number = fig.text
        fig = join(row[i : i + 2])
        i += 1
    else:
        return
    if i + 1 >= len(row):
        return
    tail = row[i + 1 :]
    if len(tail) > 2 and _MATERIAL.fullmatch(_text(tail[:2])):
        if tag:
            return
        tag = join(tail[:2])
        tail = tail[2:]
    text = _text(tail)
    if _THICKNESS.fullmatch(text):
        yield from _report(candidate, "thickness", "Material thickness", fig, number, join(tail))
        return
    if re.fullmatch(r"deep (?:reinforced )?concrete (?:base|foundation|slab)\.?", text, re.I):
        yield from _report(candidate, "depth", "Concrete depth", fig, number, join(tail))
        return
    if not _LAYER.fullmatch(text):
        return
    if tag is None:
        h = first.height
        near = [
            t
            for t in headings
            if 0.65 * h < t.height < 1.5 * h
            and (
                (
                    0.8 * h < fig.cy - t.cy < 1.85 * h
                    and (
                        abs(t.left - first.left) < h
                        or abs(t.cx - join(row).cx) < 1.6 * h
                        or (
                            text.lower().startswith("compacted depth of")
                            and t.left >= first.left
                            and t.right <= row[-1].right + h
                        )
                    )
                )
                or (
                    abs(fig.cy - t.cy) < 0.28 * h
                    and 0 < t.left < t.right < first.left
                    and first.left - t.right < 4 * h
                )
            )
        ]
        if len(near) != 1:
            return
        tag = near[0]
    label = tag.text.split(" - ")[0].strip(":")
    if label.lower().startswith(("porous", "permeable")):
        if not re.fullmatch(r"type [1-3]", text, re.I):
            return
        label += " sub-base"
    yield from _report(
        candidate,
        "thickness",
        label + " thickness",
        fig,
        number,
        join([tag, *tail]),
        context="Layer specification, confirm the installed thickness",
    )


def _explicit_note(row, candidate):
    """Accept complete short clauses with both size and subject printed.

    Match the whole clause so a limit, instruction or second alternative
    cannot silently become a single, unqualified value.
    """
    text = _text(row)
    rules = (
        (r"[Ø⌀]\d{2,4}(?:mm)? pipe [x×] " + _MM + r" thk\.?", "thickness", "Pipe wall thickness"),
        (
            r"(?:pcc )?(?:(?:hb|bn)\d? )?(?:dropped )?kerb (?:\(\d{2,4}[x×]\d{2,4} )?\(?"
            + _MM
            + r" upstand\)?(?: \(\d+m\)| at (?:vehicular|pedestrian)(?: crossings?)?\)?)?",
            "height",
            "Kerb upstand",
        ),
        (r"(?:\d{2,4}mm\)\. )?" + _MM + r" mounting height\.?", "height", "Mounting height"),
        (_COUNT + r"stop lines? (?:are|is) " + _MM + r" wide\.?", "width", "Stop line width"),
        (
            _MM + r" dia\.? (?:traffic signal|cable) duct(?: \('[A-Z]' denotes number of ducts\))?",
            "diameter",
            "Duct diameter",
        ),
        (
            _COUNT
            + r"\d{1,3}mm (?:anti[ -]crack|steel|dowel) bars? "
            + _MM
            + r" long(?: to be placed)?",
            "length",
            "Bar length",
        ),
        (
            r"pile embedment into (?:pile )?cap (?:to be )?" + _MM + r"\.?",
            "depth",
            "Pile embedment into cap",
        ),
        (
            r"pile cut[ -]off level (?:to be )?"
            + _MM
            + r" below top of (?:pile )?cap(?: level)?\.?",
            "depth",
            "Cut-off below top of pile cap",
        ),
        (
            r"(?:means of |provide )?" + _MM + r" thick (?:fibreboard|joint filler)"
            r"(?:,? \(or polystyrene\))?,?(?: and [a-z ]{1,45})?",
            "thickness",
            "Joint filler thickness",
        ),
    )
    for pattern, kind, label in rules:
        m = re.fullmatch(pattern, text, re.I)
        if not m:
            continue
        start = text.count(" ", 0, m.start(1))
        fig = row[start]
        if fig.text.lstrip("(").rstrip(".").lower() != m[1].lower() + "mm":
            continue
        yield from _report(candidate, kind, label, fig, m[1], join(row))
        return


def _sizes(row, candidate):
    """Short notes with an explicit dimension type and a unit adjacent to the figure."""
    text = _text(row)
    if re.search(r"\bor\b", text, re.I):
        return
    for j, fig in enumerate(row):
        if m := _PARENS.fullmatch(fig.text):
            end = j + 1
            if not fig.text.lower().endswith("mm"):
                if end >= len(row) or row[end].text.lower() != "mm":
                    continue
                fig = join(row[j : j + 2])
                end += 1
            if not j or end >= len(row) or not re.fullmatch(r"thick\)[.,]?", row[end].text, re.I):
                continue
            left = row[max(0, j - 5) : j]
            if not any(
                t.token
                in {
                    "MORTAR",
                    "BRICKWORK",
                    "CONCRETE",
                    "AGGREGATE",
                    "BACKFILL",
                    "INSULATION",
                    "SLAB",
                    "WALL",
                    "MEMBRANE",
                }
                for t in left
            ):
                continue
            yield from _report(
                candidate, "thickness", "Detail thickness", fig, m[1], join(left + [row[end]])
            )
        if not (m := re.fullmatch(_MM, fig.text, re.I)):
            continue
        right = row[j + 1 :]
        left = row[:j]
        if not right:
            continue
        if (
            j
            and j == len(row) - 2
            and left[-1].text in {"x", "×", "X"}
            and re.fullmatch(_COUNT + r"(?:\d{1,4}mm [x×] ){2}" + _MM + r" thick", text, re.I)
        ):
            yield from _report(
                candidate, "thickness", "Third size marked thick", fig, m[1], join(row)
            )
            continue
        if j and left[-1].text in {"-", "/", "+", "x", "×", "X"}:
            continue
        if j and (
            re.fullmatch(r"\d{1,2}\. " + _MM + " " + _THICKNESS.pattern, text, re.I)
            or re.fullmatch(
                r"(?:board|insulation|overlay) (?:complete )?with " + _MM + r" thick", text, re.I
            )
        ):
            yield from _report(candidate, "thickness", "Material thickness", fig, m[1], join(row))
        elif right[0].token == "LAYERS" and re.fullmatch(
            _COUNT + r"(?:install )?\d{1,2} no\.? " + _MM + r" layers of [a-z][\w -]{1,50}",
            text,
            re.I,
        ):
            yield from _report(
                candidate,
                "thickness",
                "Individual layer thickness",
                fig,
                m[1],
                join(row),
                context="Each layer only, check count and total build-up separately",
            )
        elif right[0].token == "WIDE" and re.fullmatch(
            r"(?:with )?(?:a )?" + _MM + r" wide (?:border|strip|band|verge)(?: of)?", text, re.I
        ):
            yield from _report(candidate, "width", "Detail width", fig, m[1], join(row))
        elif j == 0 and re.fullmatch(r"(?:Ø|⌀|∅) circular section", _text(right), re.I):
            yield from _report(
                candidate, "diameter", "Circular section diameter", fig, m[1], join(right)
            )
        elif (
            right[0].token == "DIA"
            and len(right) >= 2
            and not re.search(r"\b(?:to|and|or)\s+\d+\s*mm\b", text, re.I)
            and not re.search(r"\d+mm\s*(?:[-–—/+×]|x\b)", text, re.I)
            and (
                j == 0
                or left[-1].token in {"VIA", "INTO", "USING", "PROVIDE", "PROPOSED", "A", "NEW"}
            )
        ):
            count = 3 if right[1].token in {"UPVC", "PVC", "HDPE"} else 2
            if re.fullmatch(
                r"dia\.? (?:upvc |pvc |hdpe )?(?:pipes?|ducts?|downpipes?)[.,]?",
                _text(right[:count]),
                re.I,
            ):
                yield from _report(
                    candidate, "diameter", "Pipe diameter", fig, m[1], join(right[:count])
                )


def _paired(rows, candidate):
    """Match aligned cover labels and dimension sequences explicitly tagged L/W/D."""
    start = []
    ends = defaultdict(list)
    covers = []
    for row in rows:
        if not 2 <= len(row) <= 24:
            continue
        if row[-1].text.upper() == "(L)" and _KIND.fullmatch(row[-2].text):
            if re.search(
                r"\b(?:units?|tank|chamber|box|crate|block|module|panel)\s+\d", _text(row), re.I
            ):
                start.append(row)
        if (
            len(row) >= 6
            and row[0].text.lower() in {"x", "×"}
            and row[3].text.lower() in {"x", "×"}
        ):
            if (
                row[2].text.upper() == "(W)"
                and row[5].text.upper().rstrip(".,") in {"(D)", "(H)"}
                and (len(row) == 6 or row[5].text.endswith("."))
            ):
                ends[int(row[0].left // 10)].append(row)
        if row[-1].text == "&":
            row = row[:-1]
        if (
            len(row) >= 3
            and row[-1].token in {"TOP", "BOTTOM"}
            and row[-2].token == "COVER"
            and re.fullmatch(_MM, row[-3].text, re.I)
        ):
            if len(row) == 3 or row[-3].left - row[-4].right > row[-3].height * 1.6:
                covers.append(row[-3:])
    if len(covers) <= 32:
        for row in covers:
            v = row[0]
            if (
                sum(
                    other[-1].token != row[-1].token
                    and abs(other[0].left - v.left) < 0.4 * v.height
                    and 0.7 * v.height < abs(other[0].cy - v.cy) < 1.7 * v.height
                    for other in covers
                )
                == 1
            ):
                yield from _report(
                    candidate, "cover", _text(row[1:]), v, v.text[:-2], join(row[1:])
                )
    for row in start[:32]:
        x, y, h = row[0].left, row[0].cy, row[0].height
        choices = [
            s
            for k in range(int(x // 10) - 1, int(x // 10) + 2)
            for s in ends.get(k, ())
            if abs(s[0].left - x) < h * 0.85 and 0.75 * h < s[0].cy - y < 1.8 * h
        ]
        if len(choices) != 1:
            continue
        end = choices[0]
        nums = [row[-2], end[1], end[4]]
        matched = [_KIND.fullmatch(v.text) for v in nums]
        if not all(matched) or len({m["unit"].lower() for m in matched}) != 1:
            continue
        kinds = ["length", "width", "height" if end[5].token == "H" else "depth"]
        for kind, v, m, tag in zip(kinds, nums, matched, [row[-1], end[2], end[5]]):
            yield from _report(
                candidate, kind, "Component " + kind, v, m["num"], tag, unit=m["unit"].lower()
            )


def _pipe_size(row, text, candidate):
    """A maximum depth or minimum cover does not qualify a separate diameter."""
    if re.fullmatch(_MM + r" dia\.? max(?:imum)? depth \d+(?:\.\d+)?(?:m|mm)", text, re.I):
        yield from _report(
            candidate, "diameter", "Diameter beside maximum depth", row[0], row[0].text[:-2], row[1]
        )
    if re.fullmatch(
        r"(?:a minimum cover of \d+mm is required above the crown of a )?"
        r"[Ø⌀]\d{2,4}mm [x×] " + _MM + r" pipe\.?",
        text,
        re.I,
    ):
        diameter, thickness = row[-4], row[-2]
        yield from _report(
            candidate, "diameter", "Pipe diameter", diameter, diameter.text[1:-2], join(row[-4:])
        )
        yield from _report(
            candidate,
            "thickness",
            "Pipe wall thickness",
            thickness,
            thickness.text[:-2],
            join(row[-4:]),
        )


def _wrapped_courses(row, nearby, candidate):
    text = _text(row)
    surround = re.fullmatch(r"outline of " + _MM, text, re.I)
    layers = re.fullmatch(_MM + r" (?:footway |road )?binder course with " + _MM, text, re.I)
    if not (surround or layers):
        return
    first = row[0]
    follow = [
        r
        for r in nearby
        if abs(r[0].left - first.left) < first.height * 0.6
        and 0.8 * first.height < r[0].cy - first.cy < 1.75 * first.height
        and 0.7 * first.height < r[0].height < 1.4 * first.height
    ]
    if len(follow) != 1:
        return
    tail = follow[0]
    if surround and _text(tail).lower() == "concrete surround":
        yield from _report(
            candidate, "thickness", "Concrete surround", row[-1], surround[1], join(tail)
        )
    if (
        layers
        and len(tail) >= 2
        and _text(tail[:2]).lower() == "surface course"
        and not _BLOCK.search(_text(tail))
    ):
        yield from _report(
            candidate, "thickness", "Binder course", row[0], layers[1], join(row[1:-2])
        )
        yield from _report(
            candidate, "thickness", "Surface course", row[-1], layers[2], join(tail[:2])
        )


def detail_sizes(rows, candidate):
    """Skip ambiguous clauses and limit work on dense plans."""
    useful = []
    headings = []
    continuations = [
        r for r in rows if 2 <= len(r) <= 16 and r[0].token in {"CONCRETE", "SURFACE"}
    ][:80]
    for row in rows:
        if not 1 <= len(row) <= 26:
            continue
        # A nearby CBR schedule sometimes aligns with the end of a full
        # standards reference. Require the end punctuation and a clear gap.
        if (
            len(row) >= 4
            and row[-2].text.endswith(".")
            and row[-1].left - row[-2].right > 2 * row[0].height
            and re.fullmatch(r"[<>]?\d+(?:\.\d+)?%", row[-1].text)
            and re.fullmatch(r"BSEN\d{4,5}-\d\.", row[-2].text, re.I)
        ):
            row = row[:-1]
        text = _text(row)
        if _MATERIAL.fullmatch(text.rstrip(":")) and len(headings) < 120:
            headings.append(join(row))
        if len(row) < 2 or len(text) > 235:
            continue
        if not re.search(r"\d\s*(?:m\b|mm\b|cm\b)", text, re.I):
            continue
        if any(w.height < 1 or w.height > 30 for w in row):
            continue
        yield from _pipe_size(row, text, candidate)
        if _BLOCK.search(text):
            continue
        yield from _wrapped_courses(row, continuations, candidate)
        useful.append(row)
        if len(useful) >= 400:
            break
    yields = set()
    for v in _paired(useful, candidate):
        yields.add(tuple(v["bbox"]))
        yield v
    for row in sorted(useful, key=lambda r: (r[0].cy, r[0].left)):
        for v in (
            *_layer(row, candidate, headings),
            *_sizes(row, candidate),
            *_explicit_note(row, candidate),
        ):
            if tuple(v["bbox"]) not in yields:
                yields.add(tuple(v["bbox"]))
                yield v
