"""Guard the boundary between printed callouts, unchecked OCR and register fields."""

from types import SimpleNamespace

import pytest
from PIL import Image
from test_bridge_crosscheck import duplicate_setting, encoded, mask

from uk_data_mcp.assurance import _pdf_worker as worker
from uk_data_mcp.assurance import (
    archive_number,
    bridge_labels,
    bridge_sections,
    dimension_lines,
    dimensions,
    drawing,
    scan_frames,
)
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance.title_block import Word
from uk_data_mcp.bridge_check import issue_cells, linework

NOTE = {"method": "layout", "unit": "mm", "bbox": [40, 60, 160, 65], "confidence": None}


@pytest.mark.parametrize("number,end", [("982/3C", "C"), ("MW/B765/7", "7"), ("982/5D", "5D")])
def test_archive_number_keeps_suffix_in_same_cell(number, end):
    read = archive_number._serial
    assert read([(number, 90), (number, 74)], [(end, 90), (end, 86)]) == number
    assert not read([(number, 90)], [(end, 90)])
    assert not read([(number, 90), (number, 74)], [(end, 45)])
    assert not read([(number, 90), (number, 74)], [(end, 90), ("8", 86)])
    # Whole-token repetition cannot overrule a conflicting isolated glyph.
    assert not read([("752/38", 91)] * 5, [("B", 94)] * 3)
    assert not read([("752/38", 91)] * 5 + [("752/3B", 55)], [("8", 94)] * 3)


def test_archive_grid_and_heading_are_both_required(monkeypatch):
    from PIL import ImageDraw

    image = Image.new("L", (1260, 843), 255)
    pen = ImageDraw.Draw(image)
    for y in (423, 583):
        pen.line((0, y, 1259, y), fill=0, width=3)
    for x in (465, 795):
        pen.line((x, 423, x, 583), fill=0, width=3)
    pen.rectangle((535, 442, 695, 456), fill=0)
    for i in range(6):
        x = 546 + i * 25
        pen.rectangle((x, 490, x + 16, 519), fill=0)
    monkeypatch.setattr(rec, "region", lambda *a: image)

    def candidate(heading, tail):
        labels = iter((heading, "953/9A", "953/9A", tail))
        monkeypatch.setattr(archive_number, "_reads", lambda *a: [(next(labels), 85)] * 3)
        issues = []
        return archive_number.read(image, None, issues), issues

    hit, issues = candidate("DRAWINGNUMBER", "A")
    assert hit["key"] == "drawing_id" and hit["value"] == "953/9A"
    assert issues == ["check_missing_issue"]
    assert candidate("PROJECTNUMBER", "A") == (None, [])
    assert candidate("DRAWINGNUMBER", "4") == (None, ["check_archive_number"])
    pen.line((465, 423, 465, 583), fill=255, width=8)
    assert candidate("DRAWINGNUMBER", "A") == (None, [])


def row(text, left=200, top=100):
    words = []
    for value in text.split():
        right = left + 3 * len(value)
        words.append(Word(value, left, top, right, top + 5))
        left = right + 1
    return words


def sections(*lines, note=NOTE):
    rows = [row("BRIDGE SECTION", top=20), *lines]
    return list(bridge_sections.sections(rows, note, dimensions._candidate))


def test_cross_section_needs_both_margins_and_keeps_each_side():
    trio = row("3100 FOOTPATH", 128), row("6800 CARRIAGEWAY"), row("3100 FOOTPATH", 293)
    labels = sections(*trio, row("14000", top=89))
    assert [r["value_mm"] for r in labels] == ["3100", "6800", "3100"]
    assert len({tuple(r["bbox"]) for r in labels}) == 3
    assert all(r["kind"] == "width" and r["unit_note"] == NOTE for r in labels)
    assert not sections(*trio[1:])
    assert not sections(*trio, note=None)
    assert not sections(*trio, note={**NOTE, "method": "ocr"})
    assert not sections(*trio, row("MIN", left=187))
    assert not sections(*trio[:2], row("3100 VERGE", 293))


@pytest.mark.parametrize("caption", ["SQUARE SPAN", "SKEW CLEAR SPAN", "MAIN BRIDGE SPAN"])
def test_span_basis_is_part_of_the_evidence(caption):
    rows = [row("BRIDGE", top=20), row(f"{caption} 10950")]
    words = sum(rows, [])

    def read(note=NOTE):
        return list(bridge_labels.read(rows, words, note, dimensions._candidate))

    (hit,) = read()
    assert hit["kind"] == "span" and hit["label"] == caption.capitalize()
    assert hit["review_required"] and hit["label_bbox"] and hit["unit_note"] == NOTE
    assert not read(None)
    assert not read({**NOTE, "unit": "m"})
    for text in ("TBC", "MINIMUM", "APPROX.", "±"):
        words.append(Word(text, 195, 100, 199, 105))
        assert not read()
        words.pop()


@pytest.mark.parametrize(
    "line", ["16/11/2019", "JAN 2019", "Printed on 2019", "2019 10:31", "2019-04-12"]
)
def test_printer_dates_are_not_vertical_dimensions(line):
    start = line.index("2019")
    assert bridge_sections._date(line, start, start + 4)
    assert not bridge_sections._date("2000 CLEAR SPAN", 0, 4)


def test_dense_native_rule_needs_one_central_number_note_and_separation(monkeypatch):
    # The graphic path can locate the figure, never supply its size or meaning.
    rules = [(100, 132, 107), (289, 419, 107)]
    monkeypatch.setattr(dimension_lines, "_terminal_arrows", lambda *args: iter(rules))
    words = row("BRIDGE SECTION", top=20) + row("2200", 110) + row("3140", 348)

    def read(note=NOTE, occupied=()):
        return list(
            dimension_lines.dense_callouts(None, words, note, occupied, dimensions._candidate, None)
        )

    first, second = read()
    assert [first["value_mm"], second["value_mm"]] == ["3140", "2200"]
    assert first["kind"] == "unassigned" and first["review_required"]
    assert first["line_bbox"][::2] == [289, 419]
    assert not read(None)
    assert not read({**NOTE, "method": "ocr"})
    assert not read(occupied=[first, second])
    words.extend(row("MIN", 96))
    words.extend(row("2950", 348))
    assert not read()


def arrow(i):
    left = 160 + i * 80
    return {
        "kind": "unassigned",
        "line_type": "opposing_arrows",
        "rotate_ccw": 0,
        "line_bbox": [left, 201, left + 80, 202],
        "bbox": [left + 35, 191, left + 45, 199],
        "value_mm": "2500",
        "printed_unit": "m",
    }


def test_segment_does_not_become_overall_width(monkeypatch):
    image = SimpleNamespace(width=4300)
    figures = [arrow(i) for i in range(3)]
    monkeypatch.setattr(scan_frames, "_section_caption", lambda *args: None)
    scan_frames._section_widths(image, None, figures)
    assert all(f["kind"] == "unassigned" for f in figures)
    monkeypatch.setattr(
        scan_frames, "_section_caption", lambda *args: ("SECTION C-C", [230, 300, 330, 320])
    )
    for changed in (
        {"rotate_ccw": 270},
        {"printed_unit": "mm"},
        {"line_type": "leader"},
        {"line_bbox": [269, 201, 320, 202]},
        {"value_mm": "35000"},
    ):
        trial = [arrow(0), {**arrow(1), **changed}, arrow(2)]
        scan_frames._section_widths(image, None, trial)
        assert all(f["kind"] == "unassigned" for f in trial)
    scan_frames._section_widths(image, None, figures)
    assert len(figures) == 3 and all(f["label"] == "Section segment width" for f in figures)
    assert all(f["kind"] == "width" and "C-C" in f["context"] for f in figures)


def test_anonymous_figures_need_metric_evidence():
    printed = {**arrow(1), "printed": "2.5m", "unit_basis": "printed_suffix", "confidence": 89}
    hit = scan_frames._figure(printed)
    assert hit["kind"] == "unassigned" and hit["printed_unit"] == "m" and hit["review_required"]
    assert not scan_frames._figure({**printed, "printed": "2500"})
    raw = {**printed, "unit_basis": "sheet_note", "printed": "2500"}
    assert not scan_frames._figure(raw)
    assert not scan_frames._figure({**raw, "unit_note": {**NOTE, "unit": "m"}})
    assert scan_frames._figure({**raw, "unit_note": NOTE})["unit_note"] == NOTE


def test_partial_frame_never_supplies_revision_or_document_status(monkeypatch):
    image = Image.new("L", (405, 300), 255)

    def partial(im, api, *, allow_missing_issue):
        assert allow_missing_issue
        return {"drawing_id": "AB-10020", "revision": None, "bbox": [700, 900, 855, 944]}

    monkeypatch.setattr(issue_cells, "inspect", partial)
    monkeypatch.setattr(linework, "callouts", lambda *a, **kw: iter(()))
    hits, warnings = [], []
    scan_frames.inspect(image, None, hits, [], warnings, checked_scan=True)
    assert [v["key"] for v in hits] == ["drawing_id"]
    assert hits[0]["method"] == "ocr" and hits[0]["review_required"]
    assert "check_missing_issue" in warnings


@pytest.mark.parametrize("turn", [0, 90, 270])
def test_disputed_digits_withheld_in_page_coordinates(monkeypatch, turn):
    box = [231, 510, 247, 517]
    item = {"method": "ocr", "raw": "3210", "bbox": box}
    api = rec._OCRSession(None, None)
    monkeypatch.setattr(rec, "_check_figure", lambda *a: item)
    monkeypatch.setattr(rec, "_upright", lambda *a: Image.new("L", (71, 41), 50))
    monkeypatch.setattr(linework, "votes", lambda *a: [])
    warnings, disputes = [], []
    args = (None, api, 0, 0, turn, None, None, disputes, warnings)
    for token in (None, "3210", "321", "3?10"):
        monkeypatch.setattr(linework, "agreed", lambda *a: token)
        assert rec._confirmed_figure(*args) == item
        assert not disputes
    monkeypatch.setattr(linework, "agreed", lambda *a: "3270")
    assert rec._confirmed_figure(*args) is None
    assert warnings == ["check_dimension_conflict"]
    assert rec._disputed([230, 511, 246, 517], disputes, turn)
    assert not rec._disputed([262, 511, 281, 517], disputes, turn)
    result = drawing._extract(
        {"pages": [""], "regions": [{"disputed_figures": disputes, "issues": warnings}]},
        "example",
        "a" * 64,
        "fixture",
    )
    assert result["status"] == "partial" and result["fields"] == {} and not result["dimensions"]
    (conflict,) = result["disputed_figures"]
    assert (conflict["page"], conflict["wide_read"], conflict["isolated_read"]) == (
        1,
        "3210",
        "3270",
    )
    assert conflict["bbox"] == (rec._turned_box(box, turn) if turn else box)


def test_dense_corner_retry_requires_repeated_matched_pair(monkeypatch):
    monkeypatch.setattr(rec, "region", lambda *a: Image.new("L", (60, 20), 50))

    def words(api, image, rect):
        if rect == rec.CORNER:
            raise rec._DenseArea
        return []

    monkeypatch.setattr(rec, "tess_words", words)
    box = [800, 939, 866, 958]
    title = {"key": "drawing_id", "value": "DR-2345", "bbox": box}
    rev = {"key": "revision", "value": "A", "bbox": box}
    status = {"key": "document_type", "value": "as_built", "bbox": box}
    monkeypatch.setattr(rec, "_in_context", lambda hits, *a: hits)
    for repeat, expected in (
        ([title, rev], [title, rev]),
        ([title], []),
        ([title, {**rev, "value": "B"}], []),
    ):
        attempts = iter([[title, rev, status], repeat])
        monkeypatch.setattr(rec, "recognise", lambda *a: next(attempts))
        got, warnings = rec.scan(None, None)
        assert got == expected and "check_dense_title" in warnings


def test_ordinary_reader_respects_catalog_and_mask_checks(monkeypatch):
    reader = rec.Reader()
    reader.remaining = 0

    def read(data):
        return worker.read_one(encoded(data), reader, False)

    valid = read(duplicate_setting())
    assert valid["problem"] == "check_pdf_view" and valid["pages"] == [""]
    for data in [
        duplicate_setting(nested=True),
        duplicate_setting(conflict=True),
        duplicate_setting().replace(b"/PageMode", b"/PageView"),
    ]:
        assert read(data) == {"problem": "strict_pdf_rejected"}
    monkeypatch.setattr(rec, "MAX_PIXELS", 100)
    monkeypatch.setattr(worker, "MAX_FAX_PREVIEW", 95000)
    assert "check_reduced_mask" in read(mask())["regions"][0]["issues"]
    assert "pdf_raster_limit" in read(mask(mirror=True))["regions"][0]["issues"]
    assert "pdf_raster_limit" in read(mask(columns=301))["regions"][0]["issues"]
