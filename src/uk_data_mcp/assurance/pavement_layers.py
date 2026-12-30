"""Read leader captions in a pavement build-up as specified layer thicknesses."""

from __future__ import annotations

import re
from decimal import Decimal

from . import dimensions as dim
from .title_block import join

_SIZE = re.compile(r"([1-9]\d{0,2})MM", re.I)
_MATERIALS = (
    (
        r"HRA|HOT ROLLED ASPHALT \(HRA \d{1,2}/\d{1,2}[A-Z]? SURF \d{1,3}/\d{1,3} DES\)",
        "Hot rolled asphalt",
    ),
    (r"AC ?\d{1,2} DENSE (?:BASE|BIN|SURF) \d{1,3}/\d{1,3} DES", "Asphalt course"),
    (r"SMA", "Stone mastic asphalt"),
    (r"CONCRETE BLOCKS", "Concrete block"),
    (r"SHARP SAND OR CRUSHED ROCK TO \(CL \d{3,4}\)", "Bedding"),
    (r"TYPE 1 SUB-BASE TO CL ?\d{3,4}|GRANULAR SUB-BASE SHW CL \d{3,4}/\d{3,4}", "Sub-base"),
    (r"IMPORTED CLASS 5A TOPSOIL, SEEDED WITH", "Topsoil"),
)
_CONDITIONAL = (
    (r"GRANULAR SUB-BASE SHW CL \d{3,4}/\d{3,4}", "Sub-base"),
    (r"\dF\d? CAPPING SHW CL \d{3,4}:?", "Capping"),
)


def _text(row):
    return " ".join(w.text.upper() for w in row)


def _thickness(fig, label, ref, context):
    match = _SIZE.fullmatch(fig.text)
    if not match:
        return
    if item := dim._candidate(
        "thickness", label, fig, match[1], "mm", "value", "layout", ref=join(ref)
    ):
        item["context"] = context
        return item


def _compact(row):
    if not 2 <= len(row) <= 18:
        return False
    h = row[0].height
    return all(
        -0.2 * h < b.left - a.right < 1.25 * h and abs(a.cy - b.cy) < 0.5 * h
        for a, b in zip(row, row[1:])
    )


def _preceding(rows, row):
    """A continuation can have one predecessor within the same column."""
    first = row[0]
    nearby = [
        other
        for other in rows
        if 0.75 < (first.cy - other[0].cy) / first.height < 1.7
        and abs(first.left - other[0].left) < first.height * 0.65
        and _compact(other)
    ]
    if len(nearby) == 1:
        return nearby[0]


def read(rows, words):
    """The column, material and nearby specifications must agree."""
    if not 4 <= len(rows) <= 750 or any(not row or row[0].height <= 0 for row in rows):
        return
    stacks = []
    for row in rows:
        if not _compact(row):
            continue
        fig = row[0]
        if not _SIZE.fullmatch(fig.text) or not 2 < fig.height < 16:
            continue
        if any(
            v not in row
            and abs(v.cy - fig.cy) < fig.height / 2
            and v.right > fig.left - 2 * fig.height
            and v.left < row[-1].right + fig.height
            for v in words
        ):
            continue
        material = _text(row[1:])
        name = next((s for pattern, s in _MATERIALS if re.fullmatch(pattern, material)), None)
        if name:
            stacks.append((fig, row, name, False))
        elif re.fullmatch(r"\(ASSUMED SUB-GRADE CBR \d{1,2}(?:\.\d)?%\)", material):
            previous = _preceding(rows, row)
            if previous:
                for pattern, name in _CONDITIONAL:
                    if re.fullmatch(pattern, _text(previous)):
                        stacks.append((fig, previous + row, name, True))
    for fig, row, name, conditional in stacks:
        # Isolated references can be stock sizes or plan labels. Establish
        # a stack from two independently labelled sizes in this column.
        if not any(
            v != fig
            and abs(v.left - fig.left) < fig.height
            and 0.7 < abs(v.cy - fig.cy) / fig.height < 16
            and 0.75 < v.height / fig.height < 1.3
            for v, *_ in stacks
        ):
            continue
        label = name + " thickness"
        context = "Specified layer. Check material, layer limits and the installed thickness."
        if conditional:
            label += " (assumed CBR)"
            context = (
                f"Conditional specification. The drawing assumes a subgrade CBR of {row[-1].text[:-1]}. "
                "Verify the assumption and the installed thickness separately."
            )
        if item := _thickness(fig, label, row, context):
            yield item
        if name != "Asphalt course" or conditional:
            continue
        for sub in rows:
            if (
                len(sub) != 5
                or not re.fullmatch(r"\(LAID IN TWO [1-9]\d{0,2}MM LAYERS\)", _text(sub))
                or _preceding(rows, sub) != row
                or not _compact(sub)
                or 2 * Decimal(sub[3].text[:-2]) != Decimal(fig.text[:-2])
            ):
                continue
            if item := _thickness(
                sub[3],
                "Individual asphalt lift thickness",
                row + sub,
                "One of two lifts in the stated course. It is included in the total course thickness.",
            ):
                yield item
