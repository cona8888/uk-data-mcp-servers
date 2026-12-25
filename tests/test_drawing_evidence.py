"""Adversarial footer, stamp, measurement and mixed-PDF controls."""

import base64
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from test_dimensions import line
from test_ocr_cells import cell
from test_scan_insets import page

from uk_data_mcp.assurance import _pdf_worker as worker
from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import title_block as tb
from uk_data_mcp.assurance.drawing import _extract


def test_strips_must_form_one_contiguous_drawing():
    a = ((58, 100, 924, 430), (1620, 760))
    b = ((58, 430, 924, 760), (1620, 760))
    assert worker._large_image(page([a, b])) == (True, False, (58, 240, 924, 900))
    for other in [
        a,
        ((65, 430, 924, 760), (1620, 760)),
        ((58, 435, 924, 765), (1620, 760)),
        ((58, 430, 924, 760), (1620, 940)),
        ((58, 430, 924, 760), (1260, 760)),
    ]:
        assert worker._large_image(page([a, other]))[2] is None


def test_raster_limit_allows_native_geometry_only_and_keeps_hold(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Text-only fallback attempted to render a raster or open OCR")

    def limited(*args):
        raise worker.RasterLimit("Simulated many objects")

    reader = rec.Reader()
    monkeypatch.setattr(worker, "_large_image", limited)
    monkeypatch.setattr(reader, "engine", fail)
    monkeypatch.setattr(rec, "region", fail)
    monkeypatch.setattr(rec, "preview", fail)
    monkeypatch.setattr(rec, "_scan_image", fail)
    monkeypatch.setattr(rec, "_locate_ink", fail)
    for kind in ("layout", "scan"):
        data = (Path(rec.__file__).parent / f"samples/title-{kind}.pdf").read_bytes()
        result = worker.read_one(base64.b64encode(data), reader, True)
        doc = _extract(result, "doc", "hash", "reader")
        assert doc["status"] == "partial"
        assert not any(p["problem"] == "check_dimension_unreadable" for p in doc["problems"])
        assert any(p["problem"] == "pdf_raster_limit" for p in doc["problems"])
        if kind == "scan":
            assert not doc["fields"] and not doc["dimensions"]
        else:
            assert [(d["kind"], d["value_mm"]) for d in doc["dimensions"]] == [
                ("width", "1800"),
                ("length", "24000"),
            ]
            assert all(d["method"] == "layout" and d["review_required"] for d in doc["dimensions"])
            assert doc["fields"]["drawing_id"]["value"] == "BX-7216"
            assert doc["fields"]["document_type"]["review_required"]
    assert reader.remaining == rec.MAX_OCR_PAGES


def table():
    def token(s, x, y, w=9, h=5):
        return cell(s, x, y, w, h)

    return [
        token("Number", 706, 847, 10),
        token("ZX345678", 710, 859, 22),
        token("-", 733, 861, 1, 1),
        token("XYZ", 736, 859),
        token("-", 747, 861, 1, 1),
        token("ABC", 750, 859),
        token("-", 761, 861, 1, 1),
        token("Revision", 785, 859, 12),
        token("WEST_FIELD", 710, 868, 22),
        token("-", 733, 870, 1, 1),
        token("DR", 736, 868, 5),
        token("-", 743, 870, 1, 1),
        token("C", 746, 868, 3),
        token("-", 751, 870, 1, 1),
        token("0303", 754, 868),
        token("P01", 788, 868, 7),
    ]


def test_every_divider_and_both_labels_required_for_split_line(monkeypatch):
    ws = table()
    number, issue, parts = rec._inset_code(ws)
    assert number["value"] == "ZX345678-XYZ-ABC-WEST_FIELD-DR-C-0303" and len(parts) == 7
    assert issue["value"] == "P01"
    for i in range(len(ws)):
        assert not rec._inset_code(ws[:i] + ws[i + 1 :] + [cell("Foot", 200, 700)])
    assert not rec._inset_code(ws + [cell("OTHER", 683, 859, 20)])
    assert not rec._inset_code(ws + [cell("U12", 773, 868)])
    monkeypatch.setattr(rec, "region", lambda *a: Image.new("L", (30, 30)))
    passes = iter([ws, ws, ws, ws[:-1] + [replace(ws[-1], text="P02")], ws, ws[:-1]])
    monkeypatch.setattr(rec, "tess_words", lambda *a: next(passes))

    def read():
        return rec._inset_fields(None, None, (120, 200, 810, 920))

    assert [r["value"] for r in read()[0]] == [number["value"], "P01"]
    assert read() == ([], ["check_ocr_conflict"])
    assert read() == ([], [])


def location_words():
    return [
        cell("Reference", 829, 859, 18, 4),
        cell("123456", 898, 866, 18, 6),
        cell("Drawing", 829, 944, 14, 5),
        cell("No.", 846, 944, 6, 5),
        cell("Revision", 965, 944, 16, 5),
        *[
            cell(word, x, 952, w, 4)
            for word, x, w in [
                ("PIN", 829, 7),
                ("Originator", 850, 16),
                ("Volume", 868, 11),
                ("Location", 882, 13),
                ("Type", 929, 7),
                ("Role", 939, 6),
                ("Number", 949, 12),
            ]
        ],
        *[
            cell(word, x, 959, w, 5)
            for word, x, w in [
                ("123456", 831, 14),
                ("NH", 855, 6),
                ("ABC", 868, 9),
                ("-B12-Example-Route", 879, 45),
                ("DR", 929, 6),
                ("CH-", 939, 7),
                ("1212", 951, 9),
            ]
        ],
    ]


def test_long_location_requires_every_cell_two_reads_and_same_project_number():
    ws = location_words()
    got = rec._location_pair(ws, ws)
    assert got["value"] == "123456-NH-ABC-B12-Example-Route-DR-CH-1212"
    assert got["bbox"] == [831, 959, 960, 964]
    for i in range(len(ws)):
        assert rec._location_pair(ws[:i] + ws[i + 1 :], ws) is None
    assert rec._location_pair(ws, ws[:-1] + [replace(ws[-1], text="1213")]) is None
    assert rec._location_pair([ws[0], replace(ws[1], text="123450")] + ws[2:], ws) is None
    assert rec._location_pair(ws + [cell("01", 946, 959, 3, 5)], ws) is None


@pytest.mark.parametrize("symbol", ["☐", "☑", "□", "■"])
def test_never_read_native_checkbox_as_a_selected_issue(symbol):
    words = line("AS BUILT", x=822, y=644) + line(symbol, x=816, y=644)
    assert "check_status_options" in tb.status_warnings(words)
    assert not tb.status_hits(words, [], "layout")


@pytest.mark.parametrize("score", [None, 91])
def test_detailed_and_preliminary_are_choices_even_if_boxes_are_paths(score):
    words = line("Preliminary", x=675, y=597, score=score)
    words += line("Detailed", x=744, y=597, score=score)
    words += line("As Built", x=810, y=597, score=score)
    assert "check_status_options" in tb.status_warnings(words)
    assert not tb.status_hits(words, [], "layout")


def test_never_return_a_partial_location_from_an_adjacent_word():
    head = line("Drawing No", x=620, y=812) + line("Rev", x=872, y=812)
    row = line("470-ZXY-100-West Cross-DR-02", x=620, y=827)

    def hits(r):
        return [x["value"] for x in tb.recognise(head + r, "layout") if x["key"] == "drawing_id"]

    assert hits(row) == ["470-ZXY-100-West Cross-DR-02"]
    assert not hits(row + [cell("AA", 761, 827)])
    assert not hits(row[:1] + [replace(row[1], text="Cross-DR-")])


def test_design_intent_warning_keeps_the_actual_clause():
    mark = line("AS BUILT", x=704, y=313, height=15)
    sentence = line(
        'The term "AS BUILT" means as intended for construction.', x=704, y=333, height=4
    )
    hit = tb.status_hits(mark + sentence, [], "layout")[0]
    assert hit["record_note"]["basis"] == "design_intent" and hit["separate_mark"]
    assert "intended for construction" in hit["record_note"]["raw"]
    assert not tb.status_hits(mark + sentence + line("NOT", x=686, y=314), [], "layout")
    assert not tb.status_hits(mark + sentence + line("□", x=696, y=313, height=15), [], "layout")


def test_revision_history_is_a_warning_and_does_not_decide_issue():
    history = line("FINAL CONSTRUCTION ISSUE", x=710, y=705)
    assert tb.construction_history(history)
    assert not tb.competing_issue(history, "layout")
    assert not tb.status_hits(history, [], "layout")
    assert not tb.construction_history(history[:2] + line("ISSUE", x=920, y=705))
    assert not tb.construction_history(line("FINAL CONSTRUCTION ISSUE", score=42))


def test_wrapped_maximum_never_appears_as_a_fixed_diameter():
    figure = line("600mmØ", x=320, y=270)
    for t in ("Sewers not exceeding", "Less than", "MAX.", "minimum", "up to"):
        assert not list(dim.labelled(figure + line(t, x=320, y=258), "layout"))
    assert not list(dim.labelled(figure + line("minimum", x=320, y=283), "layout"))
    [d] = dim.labelled(figure + line("Minimum", x=250, y=258), "layout")
    assert d["value_mm"] == "600"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("50mm AC20 dense bin 40/60 to Clause 910 SHW and BS EN 13108-1", [("thickness", "50")]),
        ("120mm Type 1 sub-base to SHW and BS EN 13285", [("thickness", "120")]),
        ("230mm 6F1 capping to SHW", [("thickness", "230")]),
        ("225mm thick ground bearing slab.", [("thickness", "225")]),
        ("2 x 12.5mm wallboards", [("thickness", "12.5")]),
        ("600mm subsoil cover", [("cover", "600")]),
        ("100mm dp. solid prestressed slab", [("depth", "100")]),
        ("10m2 x 0.75m deep soakaway", [("depth", "750")]),
        ("Post 8 Length: 2110mm", [("length", "2110")]),
        ("Width: 1400mm, Height: 760mm", [("width", "1400"), ("height", "760")]),
        (
            "12No. 8.1mm Ø + 4No 9.6mm Ø Y1860S7 STRANDS PER 1.8m WIDE PLANK",
            [("diameter", "8.1"), ("diameter", "9.6"), ("width", "1800")],
        ),
        ("80mm AC20 dense bin 40/60 to Clause 910 if required", []),
        ("2 x 25mm wallboards minimum", []),
        ("125mm upper limit", []),
        ("AC20 dense bin 40/60 to Clause 910 SHW and BS EN 13108-1", []),
        ("A193 mesh, B785 mesh, section 4", []),
    ],
)
def test_distinguish_design_dimensions_from_counts_and_grades(text, expected):
    result = list(dim.labelled(line(text), "layout"))
    assert [(q["kind"], q["value_mm"]) for q in result] == expected
    assert all(q["review_required"] and q["label_bbox"] for q in result)


def test_section_needs_multiple_aligned_widths_and_explicit_units():
    def place(tag, x, value):
        return [cell(tag, x, 730, 40), cell(value, x + 11, 740, 18)]

    road = place("Carriageway", 340, "5.50m")
    kerb = place("Offset", 425, "0.3m")
    verge = place("Verge", 540, "3.0m")

    def got(w):
        return sorted(q["value_mm"] for q in dim.labelled(w, "layout"))

    assert got(road + kerb + verge) == ["3000", "5500"]
    assert not got(road + kerb)
    assert not got(road + place("Footway", 520, "Varies"))
    assert not got(road + place("Verge", 520, "3.0"))
    assert not got(road + place("=Verge()", 520, "3.0m"))
    assert not got(road + verge + [cell("min", 514, 730, 16)])
