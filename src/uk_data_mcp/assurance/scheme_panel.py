"""Separated scheme/job/series/number and revision on an outlined title block."""

from __future__ import annotations

import re

from PIL import ImageOps

from . import ruled_scans as rs
from .drawing import drawing_identifier
from .title_block import Word, hit, revision

_TITLE = (824, 740, 991, 951)
_PATTERN = re.compile(r"(\d{4,9}-[A-Z]{2,6})/([A-Z]{2,6})/([A-Z]{2,4}-DR)/([A-Z][-/]\d{3,6})")


def _frame(view):
    panel = rs.Panel(view, _TITLE, None)
    cuts = rs.rules(view, False, 0.67)
    for y, z in zip(cuts, cuts[1:]):
        _, t, _, b = panel.box((0, y, 1, z))
        if not 14 <= b - t <= 25:
            continue
        edges = rs.rules(view.crop((0, y + 2, view.width, z - 2)), True, 0.86, 1)
        if len(edges) != 3:
            continue
        x, a, r = [panel.box((i, 0, i, 1))[0] for i in edges]
        if 3.2 < (a - x) / (r - a) < 5.5 and x >= 825 and r < 991:
            yield round(x), round(t), round(a), round(r), round(b)


def _combine(headers, codes, issues):
    """Use the slashes actually transcribed. Never assume a common final separator."""
    if len(headers) < 2 or len(codes) < 2 or len(set(codes)) != 1:
        return
    code = codes[0]
    match = _PATTERN.fullmatch(code)
    if not match or not drawing_identifier(code):
        return
    # A slash can be read as a divider and vice versa. Check the two
    # leading fields independently and inspect the final field as a whole.
    keys = {"SCHEME", "JOB", "DFT", "DRAWING", "REVISION"}
    words = {w.token for row in headers for w in row if w.confidence >= 75}
    if not keys <= words or not all(
        any(w.text.upper() == match[1] and w.confidence >= 78 for w in row) for row in headers
    ):
        return
    if not all(
        any(w.text.upper() == match[2] and w.confidence >= 76 for w in row) for row in headers
    ):
        return
    usable = [s for s, q in issues if revision(s) and q >= 55 and re.fullmatch(r"[A-Z]\d{1,2}", s)]
    if len(usable) >= 2 and len({s for s, q in issues if q >= 55}) == 1:
        issue = usable[0]
        printed = [w for group in headers for w in group if "REV." in w.text.upper()]
        if sum(v.text.upper().endswith("REV." + issue) for v in printed) >= 2 and all(
            v.text.upper().endswith("REV." + issue) or v.confidence < 50 for v in printed
        ):
            return code, issue
    return code, None


def read(source, api):
    from .recognition import region, tess_words

    boxes = list(_frame(region(source, _TITLE, 3900)))
    if len(boxes) != 1:
        return []
    x, t, a, r, b = boxes[0]
    heading = (x - 1, t - 1, r - 1, b)
    headers = []
    for scale in (5500, 7200):
        view = ImageOps.expand(region(source, heading, scale), 16, 255)
        headers.append(tess_words(api, view, heading))
    if not any(w.token == "SCHEME" for w in headers[0]):
        return []
    title = (x + 1, t + 1, a - 1, b - 6)
    codes = []
    legible = 0
    for scale in (4530, 6250, 7880):
        view = ImageOps.expand(region(source, title, scale), 13, 255)
        words = tess_words(api, view, title, 7)
        s = "".join(w.text.upper() for w in words)
        if _PATTERN.fullmatch(s):
            codes.append(s)
            if min(w.confidence for w in words) >= 20:
                legible += 1
    if legible < 2 or len(set(codes)) != 1:
        return []
    # The short drawing number can contain a dash or a slash.
    tail = (a - round((a - x) * 0.20), t + 1, a - 1, b - 6)
    for edge in (4530, 6250):
        view = ImageOps.expand(region(source, tail, edge), 13, 255)
        words = tess_words(api, view, tail, 7)
        if (
            len(words) != 1
            or words[0].confidence < 72
            or not codes[0].endswith("/" + words[0].text.upper())
        ):
            return []
    issue_box = (a + 1, t + 1, r - 2, b - 6)
    issues = []
    for edge, trim in ((4900, 0), (5700, 1), (7280, 0)):
        box = (*issue_box[:3], issue_box[-1] - trim)
        words = tess_words(api, region(source, box, edge), box, 7)
        if len(words) == 1 and words[0].text.upper().startswith("REV."):
            issues.append((words[0].text[4:].upper(), words[0].confidence))
    if reading := _combine(headers, codes, issues):
        code, rev = reading
        result = [hit("drawing_id", Word(code, *title), "Scheme, job, series and number", "ocr")]
        if rev:
            result.append(hit("revision", Word(rev, *issue_box), "Separate revision cell", "ocr"))
        for item in result:
            item["review_required"] = True
        return result
    return []
