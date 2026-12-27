"""No publisher pages, text or expected drawing numbers in the software tests."""

from __future__ import annotations

import base64
import time
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from uk_data_mcp.assurance import _pdf_worker as worker
from uk_data_mcp.assurance import bridge_sections as bridge
from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import ruled_scans as grid
from uk_data_mcp.assurance import scan_callouts as call
from uk_data_mcp.assurance.drawing import _extract, drawing_identifier
from uk_data_mcp.assurance.title_block import Word, hit


def row(text, x=100, y=200, h=8, conf=96):
    result = []
    for word in text.split():
        next_x = x + 3 * len(word)
        result.append(Word(word, x, y, next_x, y + h, conf))
        x = next_x + 2
    return result


def metric(method="layout"):
    return {
        "unit": "mm",
        "method": method,
        "bbox": [70, 60, 110, 66],
        "raw": "All dimensions in millimetres",
        "confidence": 96 if method == "ocr" else None,
    }


def title_sample():
    p = Path(rec.__file__).parent / "samples" / "title-layout.pdf"
    return base64.b64encode(p.read_bytes()).decode("ascii")


def fail(*args, **kw):
    pytest.fail("Unexpected work outside the budget")


def test_ocr_timeout_stops_engine_without_retry(monkeypatch):
    class Engine:
        def SetPageSegMode(self, mode):
            assert mode == 7

        def SetImage(self, image):
            assert image is not None

        def SetSourceResolution(self, dpi):
            assert dpi == 250

        def Recognize(self, timeout):
            assert 0 < timeout <= 19000
            return False

        GetTSVText = fail

    image = Image.new("L", (128, 96))
    api = rec._OCRSession(Engine(), (time.monotonic(), time.process_time()))
    with pytest.raises(rec._TimeLimit, match="interrupted"):
        rec.tess_words(api, image, rec.PAGE, 7)
    assert api.stopped
    monkeypatch.setattr(api.engine, "SetImage", fail)
    with pytest.raises(rec._TimeLimit, match="budget"):
        rec.tess_words(api, image, rec.PAGE, 7)


def test_deadline_stops_a_pack_cleanly(monkeypatch):
    reader = rec.Reader()
    reader.started = (time.monotonic() - 60, time.process_time())
    assert worker.read_one(title_sample(), reader, False) == {"problem": "document_time_limit"}
    limits = iter([False, True])
    monkeypatch.setattr(reader, "out_of_time", lambda: next(limits))
    monkeypatch.setattr(reader, "examine", fail)
    data = worker.read_one(title_sample(), reader, True)
    doc = _extract(data, "a", "h", "p")
    assert not doc["fields"] and doc["status"] == "partial"
    assert any(p["problem"] == "document_time_limit" and p["page"] == 1 for p in doc["problems"])


def test_extreme_cad_uses_only_positioned_text(monkeypatch):
    monkeypatch.setattr(worker, "MAX_RENDER_STEPS", -1)
    monkeypatch.setattr(worker, "MAX_PATH_STEPS", -1)
    monkeypatch.setattr(rec, "region", fail)
    monkeypatch.setattr(rec, "preview", fail)
    monkeypatch.setattr(worker, "_large_image", fail)
    reader = rec.Reader()
    monkeypatch.setattr(reader, "engine", fail)
    page = title_sample()
    data = worker.read_one(page, reader, True)
    doc = _extract(data, "a", "h", "p")
    assert doc["status"] == "partial" and doc["dimensions"]
    assert {"check_render_limit", "check_cad_text_limit"} <= {v["problem"] for v in doc["problems"]}
    assert not any("preview_png" in v for v in doc["dimensions"])
    assert worker.read_one(page, reader, True, {"page": 1}) == {"problem": "check_render_limit"}


def test_loss_of_optional_stamp_ocr_does_not_lose_checked_title(monkeypatch):
    im = Image.new("L", (1200, 800), 255)
    reader = rec.Reader()
    api = rec._OCRSession(None, reader.started)
    monkeypatch.setattr(reader, "engine", lambda: api)

    def initial(*args):
        return [hit("drawing_id", row("BX-4321")[0], "Drawing number", "ocr")], []

    def timeout(*args, **kwargs):
        api.stopped = True
        raise rec._TimeLimit()

    monkeypatch.setattr(rec, "scan", initial)
    monkeypatch.setattr(rec.boxed_stamps, "read_frame", timeout)
    monkeypatch.setattr(rec, "preview", fail)
    page = reader.examine(im, allow_ocr=True, show=True)
    assert [item["value"] for item in page["hits"]] == ["BX-4321"]
    assert "ocr_time_limit" in page["issues"]


def test_components_recombine_broken_strokes_and_limit_noise(monkeypatch):
    im = Image.new("L", (60, 28), 255)
    d = ImageDraw.Draw(im)
    d.rectangle((1, 2, 5, 12), fill=0)
    d.rectangle((10, 2, 13, 12), fill=0)
    d.line((3, 12, 11, 12), fill=0)
    d.rectangle((14, 13, 17, 16), fill=0)
    d.rectangle((26, 3, 30, 11), fill=0)
    assert sorted(call._fragments(im)) == [(1, 2, 18, 17), (26, 3, 31, 12)]
    monkeypatch.setattr(call, "_MAX_RUNS", 8)
    with pytest.raises(ValueError, match="ink"):
        call._fragments(im)
    with pytest.raises(ValueError, match="image"):
        call._fragments(im.convert("RGB"))


def test_legacy_serial_needs_agreement_across_whole_cell():
    panel = grid.Panel(Image.new("L", (260, 52), 255), rec.PAGE, None)
    body = (10, 10, 236, 36)
    frame = (1, 2, 254, 46)
    panel.ocr = lambda *_: row("587 / M / 120")
    assert grid._slash_code(panel, body, frame).text == "587/M/120"
    panel.ocr = lambda *_: row("587 / M")
    assert grid._slash_code(panel, body, frame) is None
    conflicts = iter(["587/M/120", "587/M/128", "587/M/120", "587/M/120"])
    panel.ocr = lambda *_: row(next(conflicts))
    assert grid._slash_code(panel, body, frame) is None


def test_spaced_number_must_end_before_separate_revision():
    parts = row("DC-YZ123456 800-011 H", x=720, y=920, h=12)
    rev = row("C4", x=920, y=920, h=12)[0]
    fields = [
        hit("drawing_id", parts[0], "Drawing number", "layout"),
        hit("revision", rev, "Revision", "layout"),
    ]
    words = parts + [rev]
    grid.spaced_number(words, fields)
    assert fields[0]["value"] == parts[0].text
    grid.spaced_number(words + row("REV", x=920, y=911, h=6), fields)
    assert fields[0]["value"] == "DC-YZ123456 800-011 H"
    assert fields[0]["bbox"][2] == parts[-1].right
    assert drawing_identifier(fields[0]["value"])
    assert not drawing_identifier("DC-YZ123456 800-011 H or K")


def test_quoted_source_is_not_the_sheet(monkeypatch):
    words = row("DRAWING NUMBER XY-1448", 760, 900)
    h = hit("drawing_id", words[-1], "Drawing number", "layout")
    assert grid.source_reference(words, [h]) is None
    assert (
        grid.source_reference(words + row("THIS DRAWING IS BASED ON", 760, 887), [h]) == h["bbox"]
    )
    monkeypatch.setattr(rec, "region", lambda *args: Image.new("L", (100, 60)))
    replies = iter([[h], [h]])
    monkeypatch.setattr(rec, "tess_words", lambda *args: next(replies))
    monkeypatch.setattr(rec, "recognise", lambda a, b: a)
    assert rec._uncited_title(None, None, h["bbox"]) == []


@pytest.mark.parametrize(
    "suffix", ["NOT", "SUPERSEDED", "DRAFT", "REQUEST", "VOID", "PROPOSED", "FOR", "WITHDRAWN"]
)
def test_status_row_rejects_conflicting_words(suffix):
    line = row("Drawing Status AS BUILT DRAWING", 775, 895)
    mark = grid.status_row(line)
    assert mark["value"] == "as-built"
    assert mark["bbox"][0] == line[2].left
    assert grid.status_row(line + row(suffix, 783, 884)) is None
    near = row("Drawing Statue AS BUILT DRAWING", 775, 895)
    assert grid.status_row(near, locate=True) and not grid.status_row(near)


def test_damaged_print_is_only_a_pointer():
    hint = grid.damaged_hint(row("AB AS BUIT", 820, 922))
    assert hint["review_required"] and "value" not in hint
    assert not grid.damaged_hint(row("NOT AS BUILT", 820, 922))


def test_revision_history_is_located_without_status(monkeypatch):
    im = Image.new("L", (300, 100), 255)
    d = ImageDraw.Draw(im)
    for box in [(8, 53, 13, 59), (25, 52, 39, 58), (66, 52, 166, 62)]:
        d.rectangle(box, fill=0)
    p = grid.Panel(im, (0, 830, 1000, 1000), lambda *_: row("AS CONSTRUCTED"))
    monkeypatch.setattr(grid, "rules", lambda *args, **kw: [42, 68])
    entry = grid._history(p, (1, 20, 55, 190))
    assert (
        entry["context"] == "revision_history" and "value" not in entry and entry["review_required"]
    )
    p.ocr = lambda *_: row("NOT AS CONSTRUCTED")
    assert not grid._history(p, (1, 20, 55, 190))


def test_ocr_units_separate_levels_and_require_a_complete_phrase():
    start = row("ALL DIMENSIONS ON THESE DRAWINGS ARE SHOWN IN")
    ending = row("MILLIMETRES. LEVELS IN METRES", y=212)
    note = grid.wrapped_note(start + ending)
    assert note["unit"] == "mm" and "LEVELS" not in note["raw"]
    assert not grid.wrapped_note(start + row("METRES OR MILLIMETRES", y=212))
    assert not grid.wrapped_note(row("NOT DIMENSIONS ON THESE DRAWINGS ARE SHOWN IN") + ending)
    broken = start + row("MILLIV ETRES LEVELS IN METRES", y=212)
    assert not grid.wrapped_note(broken)
    assert grid.wrapped_note(broken, lambda *_: ending[0])["unit"] == "mm"


@pytest.mark.parametrize(
    ("caption", "kind", "amount"),
    [
        ("380mm thick - AC28 dense base", "thickness", "380"),
        ("420mm Ø perforated PVC pipe", "diameter", "420"),
        ("2.7m wide maintenance road", "width", "2700"),
        ("abutment bridge 19.05m long", "length", "19050"),
        ("500mm deep concrete (GEN1)", "depth", "500"),
        ("150mm concrete surround to shaft section", "thickness", "150"),
    ],
)
def test_metric_details_preserve_position_and_reject_limits(caption, kind, amount):
    readings = list(dim.labelled(row(caption), "layout"))
    assert [(v["kind"], v["value_mm"]) for v in readings] == [(kind, amount)]
    [item] = readings
    assert item["review_required"] and item["label_bbox"] and item["bbox"]
    assert not list(dim.labelled(row("minimum " + caption), "layout"))


def test_vector_width_needs_neighbours_and_unit_evidence():
    first = Word("3000", 100, 200, 120, 209)
    second = Word("1250", 165, 200, 185, 209)
    columns = [
        first,
        Word("CARRIAGEWAY", 91, 211, 129, 220),
        second,
        Word("VERGE", 165, 211, 185, 220),
    ]

    def check(words, units=metric()):
        return list(bridge.sections([[x] for x in words], units, dim._candidate))

    assert not check(columns[:2])
    assert not check(columns, None)
    results = check(columns)
    assert [(v["kind"], v["value_mm"]) for v in results] == [("width", "3000"), ("width", "1250")]
    assert all(v["unit_note"] == metric() for v in results)
    remaining = check(columns + [Word("MINIMUM", 121, 200, 153, 209)])
    assert [v["value_mm"] for v in remaining] == ["1250"]


def test_gully_sizes_are_distinct_and_keep_each_printed_point():
    line = row("420mm diameter x 790mm deep concrete gully")
    readings = list(dim.labelled(line, "layout"))
    assert {(v["kind"], v["value_mm"], v["bbox"][0]) for v in readings} == {
        ("diameter", "420", line[0].left),
        ("depth", "790", line[3].left),
    }
    assert not list(dim.labelled(row("420mm deep x 790mm deep concrete gully"), "layout"))


def test_deadline_still_returns_completed_labels(monkeypatch):
    def stop(*args):
        raise rec._TimeLimit()

    monkeypatch.setattr(rec, "tess_words", lambda *args: row("width"))
    monkeypatch.setattr(rec, "_read_labels", stop)
    monkeypatch.setattr(rec, "_focused_dimensions", stop)
    im = Image.new("L", (1000, 1000), 255)
    ImageDraw.Draw(im).rectangle((100, 200, 150, 208), fill=0)
    problems = []
    out = rec._dimensions(im, row("Width 870mm"), object(), problems)
    assert [i["value_mm"] for i in out] == ["870"]
    assert "ocr_detail_limit" in problems


def arrow_image(*, left=True, right=True):
    im = Image.new("L", (420, 238), 255)
    d = ImageDraw.Draw(im)
    d.line((111, 116, 309, 116), fill=0, width=1)
    if left:
        d.rectangle((114, 113, 124, 119), fill=0)
    if right:
        d.rectangle((296, 113, 306, 119), fill=0)
    return im


def test_raster_needs_opposing_arrows_and_unambiguous_metres(monkeypatch):
    good = row("3.60m", x=420, y=410)[0]
    panel = grid.Panel(arrow_image(), rec.PAGE, None)
    box = (191, 97, 229, 108)
    assert call._rule(panel.image, box)[0] == 116
    monkeypatch.setattr(call, "_read", lambda *args: [good])
    item = call._explicit(panel, box, 116, dim._candidate)
    assert item["kind"] == "unassigned" and item["value_mm"] == "3600"
    assert item["unit_basis"] == "value" and item["line_bbox"] and item["review_required"]
    for image in (
        arrow_image(left=False),
        arrow_image(right=False),
        arrow_image(left=False, right=False),
    ):
        assert not call._explicit(grid.Panel(image, rec.PAGE, None), box, 116, dim._candidate)
    for label in ("3.6", "3,60m", "3.60m-4.20m", "3.60m/min", "36m"):
        monkeypatch.setattr(call, "_read", lambda *args: [replace(good, text=label)])
        assert not call._explicit(panel, box, 116, dim._candidate)
    readings = iter([good, good, replace(good, text="8.60m"), good])
    monkeypatch.setattr(call, "_read", lambda *args: [next(readings)])
    assert not call._explicit(panel, box, 116, dim._candidate)


def test_vertical_lane_needs_repeated_caption_and_keeps_page_note(monkeypatch):
    im = Image.new("L", (500, 400), 255)
    note = metric("ocr")
    monkeypatch.setattr(call, "_fragments", lambda _: [])

    def regions(panel, parts, vertical, *args):
        if vertical:
            yield call._caption, (186, 85, 214, 99), 102

    monkeypatch.setattr(call, "_regions", regions)
    monkeypatch.setattr(call, "_read", lambda *args: [Word("3240", 475, 170, 525, 198, 92)])

    def check(label, units):
        return list(
            call.read(
                im,
                lambda *args: [Word(label, 470, 205, 530, 230, 94)],
                dim._candidate,
                rec._turned_box,
                note=units,
            )
        )

    [item] = check("LANE 3", note)
    assert item["kind"] == "width" and item["rotate_ccw"] == 270
    assert item["unit_note"] == note
    assert item["bbox"] == [170, 475, 198, 525]
    assert item["label_bbox"] == [205, 470, 230, 530]
    assert not check("LANE 3", None)
    assert not check("LANE 3", dict(note, unit="m"))
    assert not check("LANE 3 MIN", note)
    assert not check("EXISTING LEVEL", note)
    values = iter(["3240", "3240", "8240"])
    monkeypatch.setattr(call, "_read", lambda *args: row(next(values)))
    assert not check("LANE 3", note)


def test_rotated_ink_restores_labels_and_rule_but_retains_unit_source():
    d = {
        "method": "ocr",
        "bbox": [251, 325, 264, 330],
        "unit_note": metric("ocr"),
        "line_bbox": [220, 331, 301, 334],
        "label_bbox": [252, 337, 267, 348],
    }
    rec._original(d, (2400, 1700), -1.5)
    assert d["bbox"] != [251, 325, 264, 330] and d["label_bbox"] != [252, 337, 267, 348]
    assert d["line_bbox"] != [220, 331, 301, 334] and d["unit_note"]["bbox"] != metric()["bbox"]
    assert d["unit_note"]["raw"] == metric()["raw"]


def test_figure_collision_with_anonymous_line_is_not_counted_twice(monkeypatch):
    base = {
        "kind": "unassigned",
        "bbox": [101, 315, 118, 322],
        "method": "layout",
        "value_mm": "3600",
    }
    named = dict(base, kind="width")
    monkeypatch.setattr(dim, "labelled", lambda *_: [base, named, base])
    assert rec._dimensions(None, [], None, []) == [named]
    named["value_mm"] = "3800"
    issues = []
    assert not rec._dimensions(None, [], None, issues)
    assert "check_dimension_conflict" in issues


def test_archived_drawing_needs_its_own_label_and_complete_code():
    lead = Word("Drawing", 821, 810, 842, 819, 87)
    code = [Word("HW", 822, 830, 831, 837, 93), Word("/Q342/9", 833, 830, 858, 837, 88)]
    words = [lead, *code]
    check = [lead, Word("Number", 844, 810, 861, 819, 90), *code]
    [mark] = grid.archive_cells(words, lambda *args: check)
    assert mark["value"] == "HW/Q342/9"
    assert not grid.archive_cells(words, lambda *args: words)
    assert not grid.archive_cells(words, lambda *args: check[:-1])
    assert not grid.archive_cells(code, fail)
