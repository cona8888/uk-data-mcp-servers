"""New and existing culvert callouts. Scale, slope and levels are never dimensions."""

from __future__ import annotations

import re

from .title_block import bbox, join

_NEW = re.compile(r"([1-9]\d?) NO\.? ([1-9]\d{1,3})mm DIA\.? NEW( PIPE)?", re.I)
_OLD = re.compile(r"EXISTING ([1-9]\d{1,3})mm DIA\.? PIPE CULVERT", re.I)


def _descriptions(rows, words, clear):
    retained = [join(r) for r in rows if len(r) == 3 and join(r).text.upper() == "TO BE RETAINED"]
    for row in rows:
        # A column break may be smaller than the generic row splitter's
        # threshold. Only detach this self-contained phrase across a real gap.
        if (
            len(row) > 5
            and row[-5].text.upper() == "EXISTING"
            and (row[-5].left - row[-6].right > 1.8 * row[-5].height)
        ):
            row = row[-5:]
        if not 5 <= len(row) <= 6:
            continue
        title = join(row)
        h = row[1].height
        if (
            not 2 <= h < 14
            or any(abs(w.cy - title.cy) > 0.24 * h for w in row)
            or any(v.left - w.right > 1.5 * h for w, v in zip(row, row[1:]))
        ):
            continue
        if old := _OLD.fullmatch(title.text):
            below = [
                v
                for v in retained
                if abs(v.left - title.left) < 0.5 * h and 0.7 * h < v.cy - title.cy < 1.5 * h
            ]
            ignore = [
                v
                for v in words
                if v.token == "TO"
                and any(
                    abs(v.left - b.left) < 0.15 * h and abs(v.cy - b.cy) < 0.2 * h for b in below
                )
            ]
            if clear(title, [w for w in words if w not in ignore], h):
                yield title, row[1], old[1], None
            continue
        new = _NEW.fullmatch(title.text)
        if not new or not clear(title, words, h):
            continue
        if not new[3]:
            wrapped = [
                r[0]
                for r in rows
                if len(r) == 1
                and r[0].text.upper() == "PIPE"
                and abs(r[0].left - title.left) < h * 0.45
                and 0.7 < (r[0].cy - title.cy) / h < 1.56
            ]
            if len(wrapped) != 1 or not clear(wrapped[0], words, h):
                continue
            title = join([title, wrapped[0]])
        yield title, row[2], new[2], new[1]


def diameters(rows, words, candidate, clear):
    """Retain the quantity and existing/new distinction on each printed callout."""
    for title, figure, value, count in _descriptions(rows, words, clear):
        name = "New pipe diameter" if count else "Existing pipe diameter"
        item = candidate("diameter", name, figure, value, "mm", "value", "layout", ref=title)
        if not item:
            continue
        if count:
            item["context"] = (
                f"Quantity {count}. Diameter per new pipe. Check the specification "
                "and distinguish the proposed work from the existing culvert."
            )
        else:
            item["context"] = "Existing culvert callout. Verify on site before using the size."
        yield item


def _headers(rows):
    plans, sections = [], []
    for row in rows:
        if len(row) not in {2, 3}:
            continue
        title = join(row)
        if title.text.upper() == "PLAN ON CULVERT":
            plans.append(title)
        elif re.fullmatch(r"SECTION ([A-Z])-\1", title.text.upper()):
            sections.append(title)
    if len(plans) == 1:
        plan = plans[0]
        below = [
            s
            for s in sections
            if abs(s.cx - plan.cx) < 3 * plan.height
            and 6 * plan.height < s.cy - plan.cy < 24 * plan.height
        ]
        below.sort(key=lambda s: s.cy)
        if below and (len(below) == 1 or below[1].cy - below[0].cy > 4 * plan.height):
            return plan, below[0]


def _totals(rows, words, section, lines, clear):
    """A printed total can sit below a split chain with two coincident extension lines."""
    for row in rows:
        if len(row) != 2:
            continue
        label = join(row)
        if label.text.upper() != "TOTAL LENGTH" or abs(label.cx - section.cx) > 3 * section.height:
            continue
        h = label.height
        if not h < section.cy - label.cy < 9 * h or not clear(label, words, h):
            continue
        figures = [
            other[0]
            for other in rows
            if len(other) == 1
            and re.fullmatch(r"[1-9]\d{3,5}", other[0].text)
            and abs(other[0].cx - label.cx) < 0.55 * h
            and 0.85 * h < label.cy - other[0].cy < 1.95 * h
        ]
        if len(figures) != 1 or not clear(figures[0], words, h):
            continue
        fig = figures[0]
        for left in lines:
            x, y, r, _ = left["line_bbox"]
            if not (x < r < fig.cx + 45 * h and 0 < fig.cy - y < 3.5 * h):
                continue
            for right in lines:
                u, a, b, _ = right["line_bbox"]
                if not (abs(r - u) < 3 and abs(a - y) < 2 and u < b):
                    continue
                if abs((x + b) / 2 - fig.cx) > 0.65 * h:
                    continue
                if int(left["raw"]) + int(right["raw"]) == int(fig.text):
                    yield label, fig


def printed_totals(rows, words, items, clear, candidate):
    """Only transcribe a visible number. Two chain parts serve as a check, never a source."""
    if not (headings := _headers(rows)):
        return
    lines = [
        v
        for v in items
        if v["kind"] == "unassigned"
        and v.get("line_bbox")
        and v["method"] == "layout"
        and v["unit_basis"] == "sheet_note"
        and v["unit_note"]["unit"] == "mm"
        and re.fullmatch(r"[1-9]\d{2,5}", v["raw"])
        and abs(v["line_bbox"][1] - v["line_bbox"][3]) <= 1
    ]
    if not lines or len(lines) > 30:
        return
    note = lines[0]["unit_note"]
    if any(v["unit_note"] != note for v in lines):
        return
    totals = list(_totals(rows, words, headings[1], lines, clear))
    if len(totals) != 1:
        return
    for label, fig in totals:
        if any(v["bbox"] == bbox(fig) for v in items):
            continue
        item = candidate(
            "length",
            "Total culvert length",
            fig,
            fig.text,
            "mm",
            "sheet_note",
            "layout",
            note=note,
            ref=label,
        )
        if item:
            item["context"] = (
                "Printed total checked against the split chain. "
                "Check existing and proposed reaches separately."
            )
            items.append(item)


def lengths(rows, words, figures, pipes, clear):
    """A unique dimension over the section also has to agree with its plan."""
    if not (headings := _headers(rows)):
        return
    plan, section = headings
    h = section.height
    labels = [v for v in pipes if v["kind"] == "diameter" and v["label"] == "New pipe diameter"]
    if not labels:
        return
    totals = [
        join(row) for row in rows if len(row) == 2 and join(row).text.upper() == "TOTAL LENGTH"
    ]
    # 'TO' can denote a range. Exempt only this complete, unrelated
    # specification where the word occurs on a separate line.
    separate = {
        row[1] for row in rows if len(row) == 3 and join(row).text.upper() == "SURROUND TO PIPE"
    }
    dimension_words = [w for w in words if w not in separate]
    choices = []
    for item in figures:
        a, y, b, end = item["line_bbox"]
        x = (a + b) / 2
        if not (
            item["kind"] == "unassigned"
            and b - a > 7 * h
            and abs(y - end) < 2
            and abs(x - section.cx) < 2.7 * h
            and h < section.cy - y < 5.5 * h
            and re.fullmatch(r"[1-9]\d{3,5}", item["raw"])
        ):
            continue
        if not any(
            0 < y - p["bbox"][1] < 6 * h and a - 4 * h < p["bbox"][0] < b + 4 * h for p in labels
        ):
            continue
        own = [
            w
            for w in words
            if w.text == item["raw"] and abs(w.cx - x) < 0.4 * h and 0 < y - w.cy < h
        ]
        if len(own) != 1 or not clear(own[0], dimension_words, own[0].height):
            continue
        stated = [
            v
            for v in totals
            if abs(x - v.cx) < h * 0.4 and y < v.cy < y + h and clear(v, words, v.height)
        ]
        if len(stated) == 1:
            choices.append((item, stated[0], "Total culvert length"))
            continue
        if any(0 < section.cy - v.cy < 6 * h for v in totals):
            continue
        # The longest traced dimension cannot by itself establish its purpose.
        # Require the same printed value on the plan, in the same alignment.
        matches = [
            w
            for w in words
            if w.text == item["raw"]
            and abs(w.cx - plan.cx) < 4 * h
            and abs(w.cx - x) < 3 * h
            and 3 * h < plan.cy - w.cy < 11 * h
            and clear(w, words, w.height)
        ]
        if len(matches) == 1:
            choices.append((item, section, "Culvert section length"))
    if len(choices) == 1:
        item, caption, name = choices[0]
        item.update(
            kind="length",
            label=name,
            label_bbox=bbox(caption),
            context=(
                "Section dimension with a printed total or matching plan figure. "
                "Check both ends and any retained length. Do not use as a pipe order length."
            ),
        )
