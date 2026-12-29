"""Distinguish an individually labelled sheet from an application set."""

from __future__ import annotations

import re
from contextlib import closing


def _numbered_sheet(words, panel):
    """Require 'Sheet k of n' next to the bottom title and revision."""
    x, y, right, bottom = panel
    captions = [
        w
        for w in words
        if w.token == "SHEET" and x < w.left < right and bottom < w.cy < bottom + 36
    ]
    if len(captions) != 1:
        return False
    label = captions[0]
    row = sorted(
        (w for w in words if label.right < w.left < label.right + 50 and abs(w.cy - label.cy) < 4),
        key=lambda w: w.left,
    )
    if any(a.right > b.left + 0.15 * a.height for a, b in zip(row, row[1:])):
        return False
    text = "".join(w.token for w in row)
    match = re.fullmatch(r"(\d{1,3})OF(\d{1,3})REV(?:ISION)?[A-Z0-9.]{0,8}", text)
    return bool(match and 1 <= int(match[1]) <= int(match[2]) and int(match[2]) > 1)


def reconcile(page, words, hits, issues):
    """A set reference alone cannot identify the numbered sheet within it."""
    # Share the geometry and ink checks with the separately pinned archive
    # worker. Only use its pure footer helper on an already opened page.
    from .._archive_worker import _footer

    ids = [h for h in hits if h["key"] == "drawing_id"]
    panels = [
        h
        for h in ids
        if h["method"] == "layout"
        and h["bbox"][0] > 600
        and h["bbox"][1] > 780
        and re.fullmatch(r"[A-Z]{2}\d{3,8}/APP/\d+(?:\.\d+)+", h["value"])
    ]
    if len(panels) != 1 or not _numbered_sheet(words, panels[0]["bbox"]):
        return
    issues.append("check_application_reference")
    hits.remove(panels[0])
    with closing(page.get_textpage()) as layer:
        ref = _footer(page, layer)
    # A component printed over the set number is insufficient on its own.
    # Never replace a different complete number elsewhere in the panel.
    x, y, right, bottom = panels[0]["bbox"]
    others = [h for h in ids if h is not panels[0]]
    for h in others:
        a, b, c, e = h["bbox"]
        if not (
            ref
            and h["method"] == "layout"
            and h["value"] == ref["source_text"].split("-")[0]
            and a < right
            and c > x
            and b < bottom
            and e > y
        ):
            hits[:] = [h for h in hits if h["key"] != "drawing_id"]
            return
    if ref:
        hits[:] = [h for h in hits if h["key"] != "drawing_id"]
        hits.append(
            {
                "key": "drawing_id",
                "value": ref["source_text"],
                "bbox": ref["bbox"],
                "label": "Drawing number (ProjectWise footer)",
                "method": "layout",
                "confidence": None,
            }
        )
