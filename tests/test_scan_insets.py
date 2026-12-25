"""Regression cases for confusing references, schedules, revised drawings and embedded images."""

from types import SimpleNamespace

import pytest
from PIL import Image
from test_dimensions import line

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance._pdf_worker import RasterLimit, _large_image
from uk_data_mcp.assurance.drawing import _extract
from uk_data_mcp.assurance.title_block import Word, ambiguous_ocr_number, recognise, status_hits


@pytest.mark.parametrize(
    "ref",
    [
        "TSRGD Dia 1024.2",
        "SYMBOL DIA. 921",
        "Dia 300",
        "sign dia 604mm",
        "Traffic signs Dia 340",
        "Dia 209.5",
    ],
)
def test_sign_diagrams_do_not_borrow_diameter_units(ref):
    [note] = dim.unit_notes(line("All dimensions in metres"), "layout")
    assert not list(dim.labelled(line(ref), "layout", note))


@pytest.mark.parametrize("ref", ["pipe dia 200mm", "Internal diameter 0.20m", "Dia (mm) 200"])
def test_diameter_with_own_unit(ref):
    [r] = dim.labelled(line(ref), "layout")
    assert r["kind"] == "diameter" and r["value_mm"] == "200"


def test_paper_size_does_not_supply_a_missing_serial():
    original = "Drawing No:\nA2\nScale 1:100"
    result = _extract({"pages": [original]}, "doc", "hash", "reader")
    assert result["fields"]["drawing_id"]["value"] is None
    [h] = recognise(
        line("Drawing No.", x=710, y=911, height=5) + line("813-55-178", x=710, y=929), "layout"
    )
    info = {"hits": [h], "issues": ["verify_title_block"]}
    doc = _extract({"pages": [original], "regions": [info]}, "doc", "hash", "reader")
    assert doc["fields"]["drawing_id"]["value"] == "813-55-178" and doc["status"] == "partial"


@pytest.mark.parametrize("v", ["1of3", "21OF", "PDO7-DJ-DR-210", "DI1234", "G001O8-A"])
def test_ambiguous_scan_serial(v):
    assert ambiguous_ocr_number(v)


def test_cropped_serial_rejected_even_if_prefix_confident(monkeypatch):
    hit = {
        "bbox": [832, 928, 902, 936],
        "value": "SA/BD/309/A3",
        "confidence": 95,
        "label": "Drawing number",
    }
    word = Word("SA/BD/309/A35/245", 832, 928, 932, 936, 88)
    monkeypatch.setattr(rec, "region", lambda *args: None)
    monkeypatch.setattr(rec, "tess_words", lambda *args: [word])
    assert not rec._serial_extent(None, None, hit)
    monkeypatch.setattr(
        rec, "tess_words", lambda *args: [Word(hit["value"], 832, 928, 902, 936, 91)]
    )
    assert rec._serial_extent(None, None, hit)


def test_named_record_needs_suitability_revision_and_code():
    words = line("Drawing Title", x=760, y=818, height=5) + line(
        "Suitability", x=760, y=887, height=5
    )
    words += line("Rev", x=957, y=906, height=5) + line("C2", x=957, y=917)
    words += line("Name", x=760, y=920, height=6) + line("TW1-CIV-00-ZZ-DR-01851", x=760, y=932)
    got = {item["key"]: item["value"] for item in recognise(words, "layout")}
    assert got == {"drawing_id": "TW1-CIV-00-ZZ-DR-01851", "revision": "C2"}
    for missing in ["Suitability", "Name", "Rev", "Title"]:
        assert not any(
            h["key"] == "drawing_id"
            for h in recognise([w for w in words if w.text != missing], "layout")
        )
    assert not any(
        h["key"] == "drawing_id"
        for h in recognise(words + line("File", x=733, y=920, height=6), "layout")
    )


@pytest.mark.parametrize(
    ("subject", "ok"),
    [
        ("AS BUILT DRAINAGE", True),
        ("AS-BUILT SURCHARGE MOUNDS", True),
        ("AS BUILT DRAINAGE REQUIRED", False),
        ("NOT AS BUILT DRAINAGE", False),
        ("AS BUILT DRAINAGE FOR APPROVAL", False),
        ("AS BUILT DRAINAGE REFERENCE", False),
    ],
)
def test_description_is_not_an_instruction(subject, ok):
    words = line("Description", x=800, y=833, height=6) + line(subject, x=807, y=846)
    assert bool(status_hits(words, [], "layout")) == ok


def test_section_number_above_an_ocr_title_needs_a_complete_heading():
    row = line("S278 AS BUILT", x=701, y=854, score=95)
    heading = line("DRAWING DETAIL", x=701, y=840, height=6, score=96)
    assert status_hits(heading + row, [], "ocr")
    assert not status_hits(row, [], "ocr")
    assert not status_hits(heading + row + line("VOID", x=723, y=866), [], "ocr")


def test_inset_mark_is_a_hint_without_an_authoritative_heading(monkeypatch):
    monkeypatch.setattr(rec, "_inset_fields", lambda *args: ([], []))
    monkeypatch.setattr(rec, "region", lambda *args: None)
    words = line("AS BUILT", x=749, y=780, height=6, score=94)
    monkeypatch.setattr(rec, "tess_words", lambda *args: words)
    hints = []
    assert rec._inset_record(None, None, (101, 110, 910, 880), hints) == ([], [])
    assert len(hints) == 1 and hints[0]["review_required"]
    words += line("NOT", x=731, y=780, height=6, score=94)
    hints = []
    rec._inset_record(None, None, (101, 110, 910, 880), hints)
    assert not hints


def page(images):
    def obj(rect, size):
        return SimpleNamespace(get_bounds=lambda: rect, get_px_size=lambda: size)

    return SimpleNamespace(
        get_size=lambda: (1000, 1000),
        get_bbox=lambda: (0, 0, 1000, 1000),
        get_rotation=lambda: 0,
        get_objects=lambda **kw: [obj(*p) for p in images],
    )


def test_strips_need_coverage_not_just_image_count():
    strips = [((10, y, 990, y + 100), (1200, 95)) for y in range(0, 1000, 100)]
    assert _large_image(page(strips)) == (True, True, None)
    assert _large_image(page(strips[:3] * 5)) == (True, False, None)
    with pytest.raises(RasterLimit):
        _large_image(page(strips * 10))


def test_inset_bounds_and_decoration():
    assert _large_image(page([((110, 100, 914, 796), (1650, 940))])) == (
        True,
        False,
        (110, 204, 914, 900),
    )
    assert _large_image(page([((210, 130, 310, 290), (800, 260))])) == (True, False, None)


def test_grey_watermark_must_match_twice_and_sit_above_status(monkeypatch):
    status = {"bbox": [832, 903, 881, 915]}
    monkeypatch.setattr(rec, "region", lambda *args: Image.new("L", (400, 240), 158))
    good = line("AS BUILT", x=825, y=870, height=17, score=96)
    monkeypatch.setattr(rec, "tess_words", lambda *args: good)
    mark = rec._grey_overprint(None, None, status)
    assert mark and mark["separate_mark"] and mark["bbox"] == [825, 870, 856, 887]
    reads = iter((good, []))
    monkeypatch.setattr(rec, "tess_words", lambda *args: next(reads))
    assert not rec._grey_overprint(None, None, status)


@pytest.mark.parametrize(
    ("annotation", "expected"),
    [
        ("Surface Course - 40mm HRA 55/14 C SURF 40/60 TO BS EN13108-4", "40"),
        ("- 65mm AC20 HDM bin 40/60 Clause 929", "65"),
        ("- 170mm Type 1 Sub base", "170"),
        ("- 240mm Capping Class '6F5'", "240"),
        ("Binder course: 45mm", "45"),
        ("400x450x58mm thick precast slab", "58"),
        ("80mm thick precast concrete", "80"),
        ("Depth to sump 1.25m", "1250"),
        ("80mm Type 2", None),
        ("AC16 DENSE SURF", None),
        ("Capping Class '6F5'", None),
        ("Minimum depth to sump 0.5m", None),
        ("Depth to sump 1.2m minimum", None),
        ("Binder course: min 50mm", None),
        ("400x450x58mm minimum", None),
        ("400x450x58mm thick min", None),
        ("80mm deep min", None),
    ],
)
def test_specifications_are_review_only(annotation, expected):
    items = list(dim.labelled(line(annotation), "layout"))
    assert [v["value_mm"] for v in items] == ([expected] if expected else [])
    assert all(v["review_required"] and v["context"] and v["label_bbox"] for v in items)


def test_road_drainage_note_needs_both_lines_and_labels():
    first = line("Road gullies shall be trapped 390mm", x=200, y=200)
    second = line("diameter x 810mm deep with class B", x=200, y=212)
    result = list(dim.labelled(first + second, "layout"))
    assert [(r["kind"], r["value_mm"]) for r in result] == [("diameter", "390"), ("depth", "810")]
    assert not list(dim.labelled(second, "layout"))
    assert not list(
        dim.labelled(first + line("diameter x 810mm deep with class B", x=360, y=212), "layout")
    )


def test_sheet_schedule_does_not_supply_a_unit_from_an_unrelated_column():
    labels = line("Width (mm)", x=200, y=110, height=12) + line(
        "Height (mm)", x=255, y=110, height=12
    )
    rows = line("1230", x=213, y=129) + line("2540", x=271, y=129)
    rows += line("1430", x=213, y=142) + line("2710", x=271, y=142)
    got = list(dim.labelled(labels + rows, "layout"))
    assert [v["value_mm"] for v in got] == ["1230", "2540", "1430", "2710"]
    assert all(v["unit_note"]["unit"] == "mm" for v in got)
    assert not list(dim.labelled(labels[:-1] + rows, "layout"))
    assert not list(dim.labelled(labels + rows[:2], "layout"))


def test_rocker_pipe_range_is_a_condition_not_a_dimension():
    heads = line("ROCKER PIPES", x=380, y=289, height=5)
    heads += line("SEWER DIAMETER", x=345, y=300, height=5) + line(
        "EFFECTIVE LENGTH", x=402, y=300, height=5
    )
    heads += line("(mm)", x=345, y=307, height=5) + line("(mm)", x=402, y=307, height=5)
    cells = line("125 to 450", x=348, y=318, height=5) + line("525", x=427, y=318, height=5)
    cells += line("OVER 450", x=348, y=326, height=5) + line("1050", x=425, y=326, height=5)
    got = list(dim.labelled(heads + cells, "layout"))
    assert [v["value_mm"] for v in got] == ["525", "1050"]
    assert "125 to 450 mm" in got[0]["context"]
    assert not list(dim.labelled(heads[:-1] + cells, "layout"))
