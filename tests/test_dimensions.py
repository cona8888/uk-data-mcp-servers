"""Review evidence, failure handling and controlled scans. No external documents required."""

from __future__ import annotations

import json
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw
from test_title_block import encoded, problems, sheet, tiff

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance.drawing import _extract, extract_documents
from uk_data_mcp.assurance.examples import example
from uk_data_mcp.assurance.exports import export
from uk_data_mcp.assurance.review import review
from uk_data_mcp.assurance.title_block import (
    Word,
    anchors,
    status_hits,
    status_warnings,
    uncertain_stamp,
)

SAMPLE = Path(rec.__file__).parent / "samples/title-layout.pdf"


def line(text, *, x=80, y=215, height=9, score=None):
    words = []
    for part in text.split():
        edge = x + max(3, len(part) * 4)
        words.append(Word(part, x, y, edge, y + height, score))
        x = edge + 3
    return words


@pytest.mark.parametrize(
    ("text", "label", "value", "basis"),
    [
        ("Width: 1,900 mm", "width", "1900", "value"),
        ("Footway length 2.030 m", "length", "2030", "value"),
        ("Pipe dia. 250MM", "diameter", "250", "value"),
        ("Internal diameter (mm) 357", "diameter", "357", "label"),
        ("Overall width(mm) 3200", "width", "3200", "label"),
        ("Length=1.605km", "length", "1605000", "value"),
        ("Clear height = 2.625 m", "height", "2625", "value"),
        ("Cover 7.5 cm", "cover", "75", "value"),
        ("Span 18.0001 m", "span", "18000.1", "value"),
        ("Depth 0.06 m", "depth", "60", "value"),
        ("Wall thickness 0.30m", "thickness", "300", "value"),
        ("Radius 0.3km", "radius", "300000", "value"),
        ("Clearance 4.5M", "clearance", "4500", "value"),
    ],
)
def test_printed_metric_dimensions_are_reversible(text, label, value, basis):
    [r] = dim.labelled(list(reversed(line(text))), "layout")
    assert (r["kind"], r["value_mm"], r["unit"], r["unit_basis"]) == (label, value, "mm", basis)
    assert r["method"] == "layout" and r["review_required"] and r["confidence"] is None
    assert r["label_bbox"] and r["bbox"] and r["raw"] in text


@pytest.mark.parametrize(
    "text",
    [
        "1:100",
        "Scale 1:50",
        "Width 40",
        "Width 0 mm",
        "Height 99,00mm",
        "Length 1001km",
        "Width -22m",
        "Height 2 m ± 50 mm",
        "Depth 20mm MIN.",
        "Minimum cover 50mm",
        "Maximum overall width 2.0 m",
        "Length 12-15m",
        "Length 12m to 16m",
        "Nominal diameter 500 mm",
        "Approx. thickness 10mm",
        "Width TBC",
        "Width 100 mm x 200mm",
        "Width 1.0 mm 2.0 m",
        "Width (cm) 5.0m",
        "Width (mm) (m) 80",
        "Width 2.O m",
        "Width 5mm/m",
        "Scale 12m",
        "Height 20m AOD",
        "Top level 80m",
        "10m radius",
        "Length 3 m (typ.)",
        "Depth 2m below ground",
        "Depth 3,2 m",
        "Span 50 ft",
        "Thickness 30mm + 10mm",
        "Date 01/02/2026",
        "Width 1m²",
        "Width 36 inches",
    ],
)
def test_refuse_qualified_ranges_units_and_unrelated_figures(text):
    assert not list(dim.labelled(line(text), "layout"))


def test_unit_note_is_traced_only_when_needed():
    [note] = dim.unit_notes(
        line("1. All dimensions are in millimetres unless noted otherwise"), "layout"
    )
    [r] = dim.labelled(line("Width 1800"), "layout", note)
    assert r["value_mm"] == "1800" and r["unit_basis"] == "sheet_note" and r["unit_note"] == note
    [r] = dim.labelled(line("Width 1.9 m"), "layout", note)
    assert r["value_mm"] == "1900" and "unit_note" not in r
    for text in (
        "Span 302",
        "Cover 707",
        "Bore 02",
        "Width 72 ft",
        "Width 14 inches",
        "Width 55 mm²",
    ):
        assert not list(dim.labelled(line(text), "layout", note))
    for text in (
        "Do not read dimensions in m",
        "All dimensions in mm or m",
        "Some dimensions in cm",
        "All levels are in metres",
        "Distances in mm",
    ):
        assert not dim.unit_notes(line(text), "layout")
    assert not dim.unit_notes(line("All dimensions in mm", score=54), "ocr")


def test_dont_link_columns_or_accept_unreliable_digits():
    assert not list(dim.labelled(line("Width") + line("2.1 m", x=180), "layout"))
    assert not list(dim.labelled(line("Width") + line("2.1 m", x=110, y=227), "layout"))
    assert not list(dim.labelled(line("Width 9 m", score=54), "ocr"))
    with pytest.raises(ValueError, match="overlapping"):
        list(dim.labelled([Word("Width", 0, 0, 10, 18)] * 300, "layout"))


def test_conflicting_notes_block_implicit_values():
    issue = []
    words = line("All dimensions are in mm") + line("Dimensions in m", y=240)
    words += line("Width 2500", y=280) + line("Thickness 50mm", y=320)
    got = rec._dimensions(None, words, None, issue)
    assert [v["value_mm"] for v in got] == ["50"] and issue == ["check_dimension_units"]


def test_horizontal_callouts_need_end_witnesses_and_two_consistent_reads(monkeypatch):
    im = Image.new("L", (1000, 700), 255)
    draw = ImageDraw.Draw(im)
    draw.line((100, 200, 600, 200), fill=0)
    draw.rectangle((338, 193, 362, 197), fill=0)
    assert not dim.rules(im)
    for x in (100, 600):
        draw.line((x, 180, x, 235), fill=0)
    [(x, y, rule)] = dim.rules(im)
    assert rule == [100, 286, 600, 286]
    note = line("All dimensions in mm", x=800, y=30)
    monkeypatch.setattr(dim, "rules", lambda img: [(x, y, rule)])
    monkeypatch.setattr(rec, "tess_words", lambda *args: [])
    number = Word("2940", x - 11, y - 12, x + 11, y - 3, 94)
    other = Word("2948", x - 11, y - 12, x + 11, y - 3, 93)
    assert not dim.centre_word([number, *line("MIN", x=x + 13, y=y - 12)], x, y)
    for pair, expected in [([number, other], []), ([number, number], ["2940"])]:
        tries = iter(pair)
        monkeypatch.setattr(rec, "_figure_words", lambda *args: [next(tries)])
        result = rec._dimensions(im, note, object(), [])
        assert [q["value_mm"] for q in result] == expected
        for r in result:
            assert r["kind"] == "unassigned" and r["line_bbox"] == rule
            assert r["unit_note"]["unit"] == "mm" and r["method"] == "ocr"
    assert not rec._dimensions(im, [], object(), [])


def test_caps_preserve_manual_review_and_page_positions():
    extras = [(150, 1250 - i * 47, 18, f"Kerb height {150 + i} mm") for i in range(16)]
    doc = extract_documents({"doc": encoded(sheet(*["BM-5280"] * 3, extra=extras))})["doc"]
    assert len(doc["dimensions"]) == dim.MAX_PER_DOCUMENT
    assert sum(item["page"] == 1 for item in doc["dimensions"]) == dim.MAX_PER_PAGE
    assert {"check_dimension_limit", "check_dimension"} <= problems(doc)
    assert not {"height", "width"} & doc["fields"].keys()
    assert "preview_png" not in json.dumps(doc)


def test_spatial_evidence_alone_prevents_edit_even_in_optional_document():
    [item] = dim.labelled(line("Clear width 300 cm"), "layout")
    doc = _extract({"pages": [""], "regions": [{"dimensions": [item]}]}, "test", "unused", "test")
    assert not doc["fields"] and problems(doc) == {"no_text", "check_dimension"}
    pack = example("highways", "revised")
    pack["documents"]["photo_record"] = encoded(SAMPLE.read_bytes())
    report = review(**pack)
    assert all(not c["proposed_edit"] for c in report["comparisons"])
    assert report["decision"] == "resolve_queries" and report["technical_acceptance"] is None
    returned = report["documents"]["photo_record"]
    assert "check_dimension" in problems(returned)
    assert not {"width", "length"} & returned["fields"].keys()
    returned["dimensions"][0]["raw"] = "<unsafe>"
    html = export(report, "report").decode()
    assert "Printed dimensions for review" in html and "&lt;unsafe&gt;" in html
    assert "24000" in html and "1800" in html and "check box" in html and "<unsafe>" not in html


def test_exact_form_duplicate_does_not_block_valid_form():
    [item] = dim.labelled(line("Width 1800 mm"), "layout")
    doc = _extract(
        {"pages": ["Width: 1.80 m"], "regions": [{"dimensions": [item]}]}, "test", "unused", "test"
    )
    assert not doc["problems"] and doc["dimensions"][0]["also_in_text"]
    assert doc["fields"]["width"]["value"] == "1800"
    item["method"] = "ocr"
    doc = _extract(
        {"pages": ["Width: 1.80 m"], "regions": [{"dimensions": [item]}]}, "test", "unused", "test"
    )
    assert "check_dimension" in problems(doc) and doc["fields"]["width"]["review_required"]


@pytest.mark.parametrize(
    "mark", ["AS-BUILT", "AS BUILT", "AS-BUILTS", "AS CONSTRUCTED", "AS BUILT DRAWING"]
)
def test_stamp_wording_and_review_location(mark):
    words = line(mark, x=790, y=725, height=16, score=94)
    [h] = status_hits(words, [], "ocr")
    assert h["key"] == "document_type" and h["value"] == "as-built"
    assert h["bbox"][0] == 790 and h["source_text"] in mark


@pytest.mark.parametrize(
    "text",
    [
        "NOT AS BUILT",
        "CANCELLED AS BUILT",
        "NOT-AS-BUILT",
        "NO AS-BUILT",
        "AS BUILT 07/09/2024",
        "AS BUILT DRAWING REQUIRED",
        "as-built.dwg",
        "A-1214/AB",
        "FOR AS BUILT",
        "AS BUILT ONLY",
        "PRELIMINARY AS BUILT",
        "AS BUILT SUPERSEDED",
        "AS BUILT ISSUE",
        "PROPOSED AS-BUILT",
    ],
)
def test_unmarked_status_notes_and_history_are_not_stamps(text):
    words = line(text, x=740, y=810, height=14)
    assert not status_hits(words, anchors(words)[2], "layout")


def test_choice_alone_never_assigns_a_status_and_uncertain_is_not_a_field():
    words = line("PRELIMINARY", x=730, y=865) + line("CONSTRUCTION", x=730, y=882)
    words += line("AS-BUILT", x=730, y=899)
    assert status_warnings(words) == ["check_status_options"]
    assert not status_hits(words, [], "layout")
    words += line("AS BUILT", x=721, y=916, height=13)
    [h] = rec._safe_stamps(status_hits(words, [], "layout"), status_warnings(words))
    assert h["separate_mark"] and h["bbox"][1] == 916
    blurry = line("AS BULT", x=830, y=720, score=77)
    assert not status_hits(blurry, [], "ocr")
    assert uncertain_stamp(blurry)["bbox"][0] == 830
    assert not uncertain_stamp(line("NOT AS BULT", x=821, y=720, score=81))
    assert not uncertain_stamp(line("AS BUT", x=821, y=720, score=81))


def test_isolated_number_needs_clear_space_to_left():
    mark = [{"bbox": [894, 902, 924, 915]}]
    words = [Word("274-TFL-010-TR-00004", 893, 950, 969, 957, 87)]
    assert rec._footer_pair(words, mark)
    assert not rec._footer_pair([Word("STPJ", 880, 950, 892, 957, 87), *words], mark)
    assert not rec._footer_pair(words, [])


def test_partial_line_at_the_crop_edge_is_never_a_positive_stamp():
    text = line("AS BUILT", x=781, y=783, height=10, score=96)
    marks = status_hits(text, [], "ocr")
    assert marks and not rec._in_context(marks, rec.CORNER)
    assert rec._in_context(marks, (620, 725, 980, 840))
    assert not status_hits(line("NOT", x=760, y=783, height=10, score=97) + text, [], "ocr")


def test_a_larger_option_without_a_separate_mark_is_not_selected():
    words = line("TENDER", x=725, y=891, height=8) + line("AS-BUILT", x=724, y=905, height=11)
    assert not status_hits(words, [], "layout")


def test_contrast_and_inverse_transform():
    im = Image.new("L", (320, 140), 255)
    draw = ImageDraw.Draw(im)
    for y in range(15, 130, 25):
        draw.line((10, y, 310, y), 245, width=2)
    corrected = rec.enhance(im.rotate(-1.65, Image.Resampling.BICUBIC, fillcolor=255))
    assert corrected.getextrema()[0] < 160
    assert rec.deskew(corrected) == pytest.approx(1.65, abs=0.35)
    assert rec.deskew(Image.new("L", (320, 140), 255)) == 0
    box = rec.restore_box([781, 821, 951, 930], (750, 800, 1000, 990), (1100, 420), 2)
    assert box[0] < 781 and box[2] > 951 and box[3] > 930


def test_pale_skew_real_ocr_never_promotes_dimensions_to_fields():
    pytest.importorskip("tesserocr")
    pytest.importorskip("tessdata")
    with pdfium.PdfDocument(SAMPLE.read_bytes()) as doc:
        base = doc[0].render(scale=1.5, grayscale=True).to_pil().convert("L")
    im = base.rotate(-1.65, Image.Resampling.BICUBIC, fillcolor=255).point(
        lambda v: 245 + round(v * 10 / 255)
    )
    r = extract_documents({"scan": encoded(tiff(im))}, include_previews=True)["scan"]
    assert r["fields"]["drawing_id"]["value"] == "BX-7216"
    assert r["fields"]["document_type"]["value"] == "as-built"
    assert not {"width", "length"} & r["fields"].keys()
    assert "1800" in [q["value_mm"] for q in r["dimensions"]]
    assert all(d["method"] == "ocr" and d["review_required"] for d in r["dimensions"])
    assert "check_dimension" in problems(r)
    assert json.dumps(r).count("preview_png") <= rec.MAX_PREVIEWS
