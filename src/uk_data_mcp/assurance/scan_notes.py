"""Small scan notes with explicit units. Use low-resolution words only as locators."""

from __future__ import annotations

import re
from dataclasses import replace

from PIL import Image, ImageOps

from .dimensions import _candidate, _segments
from .title_block import join

_MM = re.compile(r"([1-9][0-9]{1,3})mm", re.I)
_LEADING = re.compile(r"[@Ø∅⌀0-9]?[1-9][0-9]{1,3}mm", re.I)
_LIMIT = 6
_QUALIFIERS = {
    "VARIES",
    "VARIABLE",
    "VAR",
    "MAX",
    "MAXIMUM",
    "MIN",
    "MINIMUM",
    "TYP",
    "TYPICAL",
    "NOM",
    "NOMINAL",
    "APPROX",
    "APPROXIMATELY",
    "TOLERANCE",
    "ASSUMED",
    "EXCEPT",
    "PROVISIONAL",
    "TO",
    "NOT",
    "UPTO",
    "ALTERNATIVE",
}


def _targets(words):
    """Find likely leaders and materials before committing to two costly crops."""
    # Work on bounded bins for sheets full of repeats. Never infer a figure from a locator.
    index = {}
    for w in words:
        if w.token:
            index.setdefault((int(w.cx // 50), int(w.cy // 50)), set()).add(w.token)
    seen = []
    for a in words:
        token = a.token
        if not (
            token in {"HOLE", "THICKNESS", "TOPSOIL", "SURROUND", "MASONRY", "DIGEST", "MM"}
            or re.fullmatch(r"\d{2,5}(?:MM)?", token)
        ):
            continue
        x, y = round(a.cx), round(a.cy)
        near = set().union(
            *(
                index.get((k, j), ())
                for k in range(x // 50 - 1, x // 50 + 2)
                for j in range(y // 50 - 1, y // 50 + 2)
            )
        )
        pipe = True
        if token == "HOLE" and ({"SLAB", "DRILL", "THICKNESS", "CONCRETE", "THROUGH"} & near):
            x -= 13
        elif token == "THICKNESS" and any(w.endswith("TERMINE") for w in near):
            x -= 15
            y -= 12
        elif token.endswith("MM") and token != "MM" and ({"PIPE", "ADAPTOR", "ADAPTER"} & near):
            pass
        elif (
            token == "MM"
            and {"HICK", "THICK", "DEEP"} & near
            or token == "TOPSOIL"
            or token == "MASONRY"
            and "WALL" in near
            or token == "SURROUND"
            and "CONCRETE" in near
            or token == "DIGEST"
            and "BRE" in near
            and "CONCRETE" in near
            or token.isdecimal()
            and "BRICK" in near
        ):
            pipe = False
        else:
            continue
        if any(abs(x - u) < 46 and abs(y - v) < 38 and pipe == p for u, v, p in seen):
            continue
        seen.append((x, y, pipe))
        w, t, r, b = (66, 26, 88, 46) if pipe else (88, 46, 106, 50)
        yield (max(0, x - w), max(0, y - t), min(1000, x + r), min(1000, y + b)), pipe
        if len(seen) >= _LIMIT:
            break


def _after_symbol(crop):
    """Check for a ring crossed from bottom left to top right, then isolate the suffix.

    OCR sometimes treats Ø as an initial 0 or 2. A non-zero leading digit must
    never be discarded on string evidence alone. Reject touching glyphs.
    """
    mask = crop.point([255] * 150 + [0] * 106)
    proj = mask.resize((mask.width, 1), Image.Resampling.BOX).tobytes()
    first = re.match(rb"\x00{0,3}(\x01+)\x00+\x01", bytes(int(n > 20) for n in proj))
    if not first:
        return
    start, end = first.span(1)
    symbol = mask.crop((start, 0, end, mask.height))
    symbol = symbol.crop(symbol.getbbox())
    if (
        symbol.height < 16
        or symbol.height < 0.65 * mask.height
        or not 0.53 <= symbol.width / symbol.height <= 1.13
        or mask.width - end < symbol.height
    ):
        return
    grid = symbol.resize((7, 7), Image.Resampling.BOX)
    if any(
        grid.getpixel(pt) < 100 for pt in ((3, 0), (3, 6), (0, 3), (6, 3), (2, 4), (3, 3), (4, 2))
    ):
        return
    if max(grid.getpixel((2, 2)), grid.getpixel((4, 4))) > 50:
        return
    return ImageOps.expand(crop.crop((end, 0, crop.width, crop.height)), 14, fill=255)


def _suffix(im, rect, a, read):
    x, y, r, b = rect
    u, t, v, s = [
        round((p - z) * size / q)
        for p, z, size, q in zip(
            (a.left, a.top, a.right, a.bottom),
            (x, y, x, y),
            im.size * 2,
            (r - x, b - y, r - x, b - y),
            strict=True,
        )
    ]
    if u < 2 or t < 2 or v + 2 > im.width or s + 2 > im.height or v <= u or s <= t:
        return
    suffix = _after_symbol(im.crop((u - 2, t - 2, v + 2, s + 2)))
    if suffix is None:
        return
    isolated = read(suffix, (0, 0, 1000, 1000), 7)
    if len(isolated) != 1 or (isolated[0].confidence or 0) < 80:
        return
    text = isolated[0].text
    if not _MM.fullmatch(text) or not a.text.upper().endswith(text.upper()):
        return
    return replace(a, text="Ø" + text, confidence=isolated[0].confidence)


def _qualified(a, words):
    """Include a qualifier on an aligned line immediately above or below."""
    return any(
        (w.token in _QUALIFIERS - {"TO"} or re.search(r"[<>≤≥±≈~]", w.text))
        and abs(w.left - a.left) < 1.75 * a.height
        and abs(w.cy - a.cy) < 2.5 * a.height
        for w in words
    )


def _pipe_label(a, row, words):
    if _qualified(a, words):
        return
    if (
        len(row) == 3
        and row[1] is a
        and row[0].token == "DRILL"
        and row[2].token == "HOLE"
        and min(row[0].confidence or 0, row[2].confidence or 0) >= 80
    ):
        return "Drill hole", [row[0], row[2]]
    if row[0] is not a or len(row) > 2 or (len(row) > 1 and not row[1].text.isalpha()):
        return
    below = [w for w in words if abs(w.cx - a.cx) < 46 and 5 < w.cy - a.cy < 38]
    if any(w.token in _QUALIFIERS or w.token == "OR" for w in row + below):
        return
    by_name = {w.token: w for w in below if (w.confidence or 0) >= 80}
    for tokens, label in [
        (("VENTILATION", "PIPE"), "Ventilation pipe"),
        (("BS", "EN", "PIPE"), "Pipe diameter"),
        (("BS", "EN", "FLANGE", "ADAPTOR"), "Flange adaptor"),
        (("BS", "EN", "FLANGE", "ADAPTER"), "Flange adapter"),
    ]:
        if all(t in by_name for t in tokens):
            refs = [by_name[t] for t in tokens]
            if not (refs[0].cx < refs[1].cx and abs(refs[0].cy - refs[1].cy) < a.height * 0.55):
                continue
            if len(refs) > 2 and refs[2].cy - refs[0].cy < a.height * 0.8:
                continue
            return label, refs


def _diameter(rows, words, im, rect, read):
    for row in rows:
        for a in row:
            if _LEADING.fullmatch(a.text) and (context := _pipe_label(a, row, words)):
                if fig := _suffix(im, rect, a, read):
                    label, refs = context
                    return _candidate(
                        "diameter",
                        label,
                        fig,
                        fig.text[1:-2],
                        "mm",
                        "value",
                        "ocr",
                        ref=join([fig, *refs]),
                    )
                return


def _adjacent(rows, fig, direction=1):
    """Return a single aligned continuation. A wide gap may merge two text columns."""
    aligned = []
    for row in rows:
        for j, w in enumerate(row):
            if (
                abs(w.left - fig.left) < fig.height
                and 0.8 * fig.height < direction * (w.cy - fig.cy) < 2.5 * fig.height
                and (not j or w.left - row[j - 1].right > 1.35 * fig.height)
            ):
                aligned.append(row[j:])
    return aligned[0] if len(aligned) == 1 else []


def _tokens(row):
    return " ".join(w.text.rstrip(".").upper() for w in row)


def _planting(rest, after):
    """Keep the complete condition on a topsoil specification, including a wrapped line."""
    if _tokens(rest[:3]) != "TOPSOIL IN AREAS" or len(rest) < 5:
        return
    phrase = rest if rest[-1].text.endswith(".") else rest + after
    if not phrase[-1].text.endswith(".") or not 5 <= len(phrase) <= 13:
        return
    # Only emit familiar landscaping terms. Exclude any other words or
    # numbers that could change the application or qualify the dimension.
    terms = {
        "OF",
        "WHERE",
        "AND",
        "OR",
        "WITH",
        "SHRUBS",
        "HERBACEOUS",
        "GRASS",
        "GRASSED",
        "PLANTING",
        "SEEDED",
        "TURFED",
        "TREES",
        "WILD",
        "FLOWERS",
        "WILDFLOWERS",
        "MEADOW",
        "HEDGES",
        "SHRUB",
        "BEDS",
        "PERENNIALS",
        "TURF",
        "LAWNS",
        "SOFT",
        "LANDSCAPING",
    }
    if phrase[3].token not in {"OF", "WHERE"} or phrase[-1].token in {
        "OF",
        "AND",
        "OR",
        "WITH",
        "WHERE",
    }:
        return
    text = _tokens(phrase)
    if len(text) > 78 or any(v.text.rstrip(".").upper() not in terms for v in phrase[3:]):
        return
    return text.capitalize(), phrase[len(rest) :]


def _layer(rows, row):
    prefix = []
    if _tokens(row[:2]) == "CONCRETE SURROUND":
        prefix, row = row[:2], row[2:]
    if len(row) < 2:
        return
    if row[1].text.upper() == "MM" and row[1].left - row[0].right < row[0].height:
        fig, rest = join(row[:2], ""), row[2:]
    else:
        fig, rest = row[0], row[1:]
    if not _MM.fullmatch(fig.text) or (fig.confidence or 0) < 80 or not rest:
        return
    if _qualified(fig, (w for r in rows for w in r)):
        return
    if _tokens(rest) == "THICK" and not prefix:
        head = _adjacent(rows, fig, -1)
        if _tokens(head) == "CONCRETE SURROUND":
            prefix = head
    key = _tokens(rest)
    ref = [*prefix, fig, *rest]
    kind = "thickness"
    if prefix:
        if key != "THICK":
            return
        label = "Concrete surround"
    else:
        # Return only complete captions. Never strip a qualifying tail such as
        # "minimum", accept a range, or copy arbitrary OCR text into a label.
        after = _adjacent(rows, fig)
        if key == "THICK" and _tokens(after) == "MASONRY WALL":
            label = "Masonry wall"
        elif (
            key == "THICK"
            and _tokens(after) == "RC RETAINING"
            and _tokens(end := _adjacent(rows, after[0])) == "WALL"
        ):
            label = "RC retaining wall"
            after = after + end
        elif key == "THICK POROUS" and _tokens(after) == "SUB-BASE":
            label = "Porous sub-base"
        elif key == "DEEP RC" and _tokens(after) in {"BASE SLAB", "RETAINING SLAB"}:
            kind = "depth"
            label = "RC base slab" if after[0].token == "BASE" else "RC retaining slab"
        elif condition := _planting(rest, after):
            label, after = condition
        else:
            return
        ref.extend(after)
    if min(w.confidence or 0 for w in ref) < 65:
        return
    if _qualified(ref[-1], (w for r in rows for w in r)):
        return
    return _candidate(kind, label, fig, fig.text[:-2], "mm", "value", "ocr", ref=join(ref))


def _repeat(left, right):
    return all(left[k] == right[k] for k in ("kind", "label", "value_mm", "raw")) and all(
        abs(a - b) <= (3 if k == "bbox" else 6)
        for k in ("bbox", "label_bbox")
        for a, b in zip(left[k], right[k], strict=True)
    )


def confirmed(overview, render, read, enhance):
    """Check a bounded number of detail notes at two scales in upright page space."""
    for rect, pipe in _targets(overview):
        previous = None
        edges = (5800, 6600) if pipe else (5860, 6100)
        if not pipe and any(
            a.token == "TOPSOIL" and rect[0] < a.cx < rect[2] and rect[1] < a.cy < rect[3]
            for a in overview
        ):
            edges = (4460, 4630)
        if not pipe and any(
            a.token == "SURROUND" and rect[0] < a.cx < rect[2] and rect[1] < a.cy < rect[3]
            for a in overview
        ):
            edges = (6380, 7150)
        for edge in edges:
            im = render(rect, edge)
            words = read(im if pipe else enhance(im), rect, 11)
            if not words or len(words) > 220:
                break
            rows = list(_segments(words))
            if pipe:
                item = _diameter(rows, words, im, rect, read)
                current = [item] if item else []
            else:
                current = [item for row in rows if (item := _layer(rows, row))]
            if not current:
                break
            if previous:
                for old in previous:
                    matches = [item for item in current if _repeat(old, item)]
                    if len(matches) == 1:
                        yield {
                            **old,
                            "confidence": min(old["confidence"], matches[0]["confidence"]),
                        }
            previous = current
