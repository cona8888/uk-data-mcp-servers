"""Two printed copies of a drawing number, with separately drawn title headings."""

from __future__ import annotations

import re

from . import printed_codes, ruled_scans
from .title_block import hit, join, reliable, revision, status_warnings

_SERIAL = re.compile(r"\d{2,4}/[A-Z]{1,4}/[0-9]{3,6}(?:/[0-9]{2,5}){1,3}")


def find(words):
    """Require an exact second reference in the opposite corner of the same column."""
    nums = [w for w in words if w.left > 800 and _SERIAL.fullmatch(w.text)]
    if len(nums) != 2:
        return
    a, b = sorted(nums, key=lambda w: w.cy)
    if (
        a.text != b.text
        or a.cy > 130
        or not 867 < b.cy < 970
        or abs(a.cx - b.cx) > 26
        or not 3 < b.height < 12
        or not 1.25 < a.height / b.height < 3.8
    ):
        return
    return b


def _issue(serial, words):
    tail = sorted(
        (
            w
            for w in words
            if 0 < w.left - serial.right < 4.5 * serial.height
            and abs(w.cy - serial.cy) < 0.28 * serial.height
        ),
        key=lambda w: w.left,
    )
    if (
        len(tail) == 2
        and tail[0].text.upper() in {"REV", "REV."}
        and revision(tail[1].text)
        and re.fullmatch(r"[A-Z]?[1-9]\d?|[A-Z]", tail[1].text)
        and tail[0].left - serial.right < serial.height
        and 0 < tail[1].left - tail[0].right < serial.height
    ):
        return tail[1]


def _status(source, api, serial, words, region, read):
    # Search a complete ruled cell above the title. Both its heading and
    # the unqualified phrase must survive two renders. A history entry,
    # legend, issue code or date by itself supplies no status.
    top = round(serial.cy) - 230
    area = (800, top, 990, top + 120)
    marks = []
    for edge in (6680, 7420):
        image = region(source, area, edge)
        xs = [round(800 + 190 * x / image.width) for x in ruled_scans.rules(image, True, 0.72)]
        ys = [round(top + 120 * y / image.height) for y in ruled_scans.rules(image, False, 0.64)]
        if len(xs) != 2 or not 104 < xs[1] - xs[0] < 172:
            return
        found = read(api, image, area)
        if status_warnings(found):
            return
        cells = []
        for y, b in zip(ys, ys[1:]):
            if not 31 < b - y < 77:
                continue
            x, r = xs
            if any(x < w.cx < r and y < w.cy < b for w in words):
                continue
            inside = [w for w in found if x < w.cx < r and y < w.cy < b]
            if any(w.token not in {"STATUS", "AS", "BUILT"} for w in inside):
                continue
            cell = (x + 18, y + 7, r - 18, b - 5)
            row = read(api, region(source, cell, edge), cell, 7)
            if len(row) != 2:
                continue
            mark = join(row)
            if (
                mark.text.upper() != "AS BUILT"
                or not reliable(mark, 80)
                or abs(row[0].cy - row[1].cy) > 1.5
                or not 0 < row[1].left - row[0].right < mark.height
                or abs(mark.cx - (x + r) / 2) > 0.16 * (r - x)
                or abs(mark.cy - (y + b) / 2) > 0.13 * (b - y)
            ):
                continue
            # Reject an otherwise unrecognised preface, option or date
            # sharing this row. Include the blank margins inside the cell.
            strip = (x + 2, round(mark.top) - 1, r - 2, round(mark.bottom) + 1)
            if not (x + 2 < mark.left < mark.right < r - 2):
                continue
            middle = region(source, strip, edge)
            left = round((mark.left - strip[0] - 1) * middle.width / (strip[2] - strip[0]))
            right = round((mark.right - strip[0] + 1) * middle.width / (strip[2] - strip[0]))
            if (
                not 1 < left < right < middle.width - 1
                or middle.crop((0, 0, left, middle.height)).getextrema()[0] < 154
                or middle.crop((right, 0, middle.width, middle.height)).getextrema()[0] < 154
            ):
                continue
            box = (x + 2, y - 3, x + 38, y + 19)
            head = read(api, region(source, box, edge), box, 7)
            if len(head) == 1 and head[0].text.upper() == "STATUS" and reliable(head[0], 85):
                cells.append(mark)
        if len(cells) != 1:
            return
        marks.extend(cells)
    if max(m.confidence for m in marks) >= 90 and (item := printed_codes.printed_title(*marks)):
        return {**item, "label": "As-built in ruled status cell"}


def inspect(source, api, serial, words, extra):
    from .recognition import region, tess_words

    area = (806, max(805, round(serial.cy - 26)), 995, min(995, round(serial.cy + 31)))
    issue = _issue(serial, words)
    for edge in (7100, 6530):
        patch = region(source, area, edge)
        values = tess_words(api, patch, area)
        near = sorted([v for v in values if abs(v.cy - serial.cy) < 4], key=lambda w: w.left)
        if len(near) < 3 or join(near[:2]).text.upper().rstrip(".") not in {
            "DRAWING NO",
            "DRAWING NUMBER",
        }:
            return
        code = near[2]
        if (
            code.text != serial.text
            or abs(code.cx - serial.cx) > 2
            or not reliable(join(near[:2]), 80)
            or not reliable(code, 75)
            or not 4 < code.left - near[1].right < 55
        ):
            return
        if issue and (
            len(near) < 5
            or near[3].text.upper().rstrip(".") != "REV"
            or near[4].text != issue.text
            or not reliable(join(near[3:5]), 84)
            or abs(near[4].cx - issue.cx) > 2
        ):
            issue = None
    extra.append(
        {**hit("drawing_id", serial, "Repeated drawing number", "layout"), "pass": "ocr_heading"}
    )
    if issue:
        extra.append(
            {
                **hit("revision", issue, "Revision beside drawing number", "layout"),
                "pass": "ocr_heading",
            }
        )
    if not status_warnings(words) and (
        mark := _status(source, api, serial, words, region, tess_words)
    ):
        extra.append(mark)
