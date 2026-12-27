"""Read complete component descriptions in notes and gross widths in sections."""

from __future__ import annotations

import re

from .title_block import join

_WORD = re.compile(
    r"\b(?:not|except|variable|allow|varies|about|circa|approx\w*|typ\w*|"
    r"subject|estimated|indicative|assumed|max\w*|min\w*|nom\w*|TBC|between|up to|or)\b"
    r"|[±≤≥<>~≈%]",
    re.I,
)
_MM = re.compile(r"([1-9]\d{0,3})mm")
_WHAT = {
    "deep plate girders": ("depth", "Plate girder depth"),
    "deep plate girder": ("depth", "Plate girder depth"),
    "deep steel beams": ("depth", "Steel beam depth"),
    "deep steel girders": ("depth", "Steel girder depth"),
    "thick rc slab": ("thickness", "RC slab thickness"),
    "thick rc propping slab": ("thickness", "RC propping slab thickness"),
    "thick concrete slab": ("thickness", "Concrete slab thickness"),
    "thick flood defence wall": ("thickness", "Flood defence wall thickness"),
    "thick retaining wall": ("thickness", "Retaining wall thickness"),
    "thick deck slab": ("thickness", "Deck slab thickness"),
}


def _near(parts):
    return all(
        b.height > 0
        and abs(a.cy - b.cy) < 0.15 * a.height
        and 0.77 < a.height / b.height < 1.3
        and -0.1 * a.height < b.left - a.right < 0.82 * a.height
        for a, b in zip(parts, parts[1:])
    )


def _lower(row, rows):
    first = row[0]
    lower = [
        r
        for r in rows
        if abs(first.left - r[0].left) < first.height * 0.48
        and 0.90 * first.height < r[0].cy - first.cy < 1.75 * first.height
        and 0.73 < r[0].height / first.height < 1.34
        and len(r) <= 22
        and _near(r)
    ]
    return lower[0] if len(lower) == 1 else []


def _components(rows, note, candidate):
    if not note or note["unit"] != "mm" or note["method"] != "layout":
        return
    count = 0
    for row in rows:
        if (
            not 2 <= len(row) <= 6
            or not re.fullmatch(r"[1-9]\d{1,3}", row[0].text)
            or row[1].token not in {"THICK", "DEEP"}
            or not _near(row)
        ):
            continue
        count += 1
        if count > 48:
            return
        label = row[1:]
        if join(label).text.lower() not in _WHAT:
            continuation = _lower(row, rows)
            # A separate length in parentheses leaves the thickness unqualified.
            if len(continuation) > 1 and re.fullmatch(
                r"\(length = \d+\)", join(continuation[1:]).text, re.I
            ):
                continuation = continuation[:1]
            label = label + continuation
        descriptor = _WHAT.get(join(label).text.lower())
        if not descriptor:
            continue
        fig = row[0]
        if any(
            w is not fig
            and -1.7 * fig.height < w.cx - fig.left < 0
            and abs(w.cy - fig.cy) < 0.55 * fig.height
            for r in rows
            for w in r
        ):
            continue
        item = candidate(
            *descriptor, fig, fig.text, "mm", "sheet_note", "layout", note=note, ref=join(label)
        )
        if item:
            yield {
                **item,
                "context": "Component note. Verify material, issue and any part described on the next line.",
            }


def _inline(row, i, rows):
    """Do not turn a qualified requirement or dimension range into a fixed size."""
    pre = row[:i]
    fig = row[i]
    post = row[i + 1 :]
    lower = [v.text.lower() for v in post]
    if (
        len(pre) >= 3
        and [w.token for w in pre[-3:]] == ["OVERALL", "HEIGHT", "OF"]
        and re.fullmatch(r"[1-9]\d?(?:\.\d{1,3})?m", fig.text)
        and _near(row[max(i - 3, 0) : i + 2])
        and (len(pre) == 3 or pre[-4].text.endswith(".") and not _WORD.search(pre[-4].text))
        and (not post or lower == ["above"])
    ):
        yield ("height", "Overall height", fig, fig.text[:-1], "m", join(pre[-3:]))
    m = _MM.fullmatch(fig.text)
    if not m:
        return
    if (
        len(post) >= 4
        and lower[:3] == ["overall", "thickness", "of"]
        and _near([fig, *post])
        and not _WORD.search(join(post).text)
        and (
            not pre
            or pre[-1].text.endswith((",", ".", ":"))
            and not _WORD.search(join(pre[-3:]).text)
        )
        and re.fullmatch(
            r"(?:waterproofing(?: and surfacing)?|surfacing|pavement|deck slab|concrete)\.?",
            " ".join(lower[3:]),
        )
    ):
        yield (
            "thickness",
            "Overall " + " ".join(lower[3:]).rstrip(".") + " thickness",
            fig,
            m[1],
            "mm",
            join(post),
        )
    if (
        len(post) not in (5, 7)
        or lower[:3] != ["(joint", "width)", "x"]
        or not (second := _MM.fullmatch(post[3].text))
        or lower[4] != "(edge"
        or pre
        and (
            not pre[-1].text.endswith(".")
            or _WORD.search(pre[-1].text)
            # A movement capacity in percent ends a separate sentence.
            # It does not qualify a separately stated joint width.
            and not re.fullmatch(r"±?\d+(?:\.\d+)?%\.", pre[-1].text)
        )
        or not _near(row[i:])
    ):
        return
    rest = post[4:]
    if len(rest) == 1:
        more = _lower(row, rows)
        if len(more) < 2 or not more[1].text.endswith(")."):
            return
        rest = rest + more[:2]
    if join(rest).text.lower().rstrip(".") != "(edge plate thickness)":
        return
    yield ("width", "Joint width", fig, m[1], "mm", join(post[:2]))
    yield ("thickness", "Edge plate thickness", post[3], second[1], "mm", join(rest))


def notes(rows, note, candidate):
    yield from _components(rows, note, candidate)
    count = 0
    for row in rows:
        if not 4 <= len(row) <= 24 or not any(v.token in {"OVERALL", "JOINT"} for v in row):
            continue
        for i, w in enumerate(row):
            if not w.text.endswith("m") or not 1.9 < w.height < 16:
                continue
            count += 1
            if count > 96:
                return
            for kind, title, fig, value, unit, label in _inline(row, i, rows):
                item = candidate(kind, title, fig, value, unit, "value", "layout", ref=label)
                if item:
                    yield {
                        **item,
                        "context": "Printed requirement in notes. Check the full clause and reference surface.",
                    }


def totals(figures, items):
    """Retain a printed total only alongside a complete agreeing cross section."""
    parts = [
        v
        for v in items
        if v["method"] == "layout"
        and v["kind"] == "width"
        and v["unit_basis"] == "sheet_note"
        and v["unit_note"]["unit"] == "mm"
        and v.get("label_bbox")
        and v.get("label")
        in {
            "Footpath width",
            "Footway width",
            "Cycleway width",
            "Carriageway width",
            "Verge width",
            "Hard shoulder width",
            "Central reserve width",
        }
    ]
    for item in figures:
        x, t, r, b = item["bbox"]
        h = b - t
        lo, y, hi, end = item["line_bbox"]
        if (
            not 2 <= h < 14
            or hi - lo < 60
            or end - y > 3
            or abs(x + r - lo - hi) > h
            or item["kind"] != "unassigned"
        ):
            continue
        row = [
            v
            for v in parts
            if lo < v["bbox"][0] < v["bbox"][2] < hi
            and 1.15 * h < sum(v["bbox"][1::2]) / 2 - (t + b) / 2 < 3.8 * h
        ]
        if (
            not 3 <= len(row) <= 10
            or len({v["label"] for v in row}) < 2
            or not any(v["label"] == "Carriageway width" for v in row)
        ):
            continue
        row.sort(key=lambda v: v["bbox"][0])
        if (
            min(v["bbox"][1] for v in row) + 0.55 * h < max(v["bbox"][1] for v in row)
            or row[0]["bbox"][0] - lo > 0.16 * (hi - lo)
            or not 0 <= hi - max(row[-1]["label_bbox"][2], row[-1]["bbox"][2]) < 0.16 * (hi - lo)
            or any(not v["value_mm"].isdigit() for v in row)
            or str(sum(int(v["value_mm"]) for v in row)) != item["value_mm"]
        ):
            continue
        boxes = [v[key] for v in row for key in ("bbox", "label_bbox")]
        item.update(
            kind="width",
            label="Printed cross-section width",
            label_bbox=[fn(p[i] for p in boxes) for i, fn in enumerate((min, min, max, max))],
            context="Printed total agrees with the individual labelled widths. Check the section limits.",
        )
