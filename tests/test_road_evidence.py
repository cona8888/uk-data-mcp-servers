"""Independent checks for title corrections, plotted labels and section geometry."""

import io
import re
from contextlib import closing
from dataclasses import replace

import pypdfium2 as pdfium
import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_bridge_fields import MM, centred
from test_dimensions import line
from test_title_block import sheet

from uk_data_mcp.assurance import (
    bridge_labels,
    component_grid,
    drawing,
    outline_evidence,
    outlined_notes,
    recognition,
    revision_layers,
    route_notes,
    section_widths,
    sheet_reference,
    underbridge,
)
from uk_data_mcp.assurance.title_block import Word, bbox, hit


def ink(s, x, y, h=5, score=94):
    return replace(centred(s, x, y, h), confidence=score)


def test_two_ocr_reads_must_see_the_whole_square_width():
    row = [ink("Carriageway", 201, 99), ink("(6500", 196, 105), ink("SQ.)", 207, 105)]

    def square(words):
        return list(underbridge._squares(words, MM))

    first = square(row)
    [v] = underbridge._matches([first, first])
    assert (v["value_mm"], v["raw"], v["unit_basis"]) == ("6500", "(6500 SQ.)", "sheet_note")
    assert v["review_required"] and "square" in v["label"]
    assert not underbridge._matches(
        [first, first, square([row[0], replace(row[1], text="(8500"), row[2]])]
    )
    assert not square(row[:2])
    assert not square(row + [ink("SKEW", 214, 105)])
    assert not square([ink("Verge", 220, 99), *row[1:]])
    assert not square([*row[:2], replace(row[2], text="M)")])
    assert not square([row[0], replace(row[1], confidence=48), row[2]])


def test_no_inferred_spans_from_two_numbers_or_lengths_of_rules():
    x = Image.new("L", (650, 340), 255)
    assert not underbridge._ends(x, 30, 320, 16)
    rows = [
        ink("23000", 250, 60),
        ink("22000", 250, 91),
        ink("5100", 200, 160),
        ink("(min.)", 213, 160),
    ]
    head = centred("Elevation", 250, 340)
    assert not list(underbridge._opening(rows, MM, head, x, (0, 0, 650, 340)))
    assert not list(underbridge.read(None, [head], MM, lambda: pytest.fail("unlabelled elevation")))


def test_overlapping_revision_is_never_flattened(monkeypatch):
    title = centred("Revision", 916, 832, 5)
    val = Word("02", 912, 839, 920, 849)
    glyphs = [Word("0", 913, 839, 919, 849), Word("2", 914, 839, 920, 849)]
    assert revision_layers.collision([title, val], glyphs) == val
    assert not revision_layers.collision(
        [title, val], [Word("0", 912, 839, 916, 849), Word("2", 916, 839, 920, 849)]
    )
    code = hit("drawing_id", centred("BR-675", 826, 844), "Drawing number", "layout")
    hits = [code, hit("revision", val, "Revision", "layout")]
    issues = []
    monkeypatch.setattr(revision_layers, "replacement", lambda *a: None)
    revision_layers.check(None, [title, val], glyphs, hits, issues)
    assert hits == [code] and issues == ["check_revision_layers"]
    doc = {"pages": ["Revision: 02\n"], "regions": [{"hits": hits, "issues": issues}]}
    assert "revision" not in drawing._extract(doc, "sample", "0" * 64, "test")["fields"]
    other = hit("revision", centred("1", 830, 870), "Revision", "layout")
    monkeypatch.setattr(revision_layers, "replacement", lambda *a: pytest.fail("conflicting issue"))
    revision_layers.check(None, [title, val], glyphs, [code, other], [])


def _overlaid(mask, extra=b""):
    page = PdfReader(io.BytesIO(sheet("SP-7734"))).pages[0]
    contents = DecodedStreamObject()
    contents.set_data(
        b"BT /F1 14 Tf 1870 130 Td (1) Tj ET\n"
        + mask
        + b"\n0 g BT /F1 14 Tf 1870 130 Td (3) Tj ET\n"
        + extra
    )
    page[NameObject("/Contents")] = contents
    out = io.BytesIO()
    writer = PdfWriter()
    writer.add_page(page)
    writer.write(out)
    with pdfium.PdfDocument(out.getvalue()) as doc, closing(doc[0]) as pg:
        return revision_layers.replacement(pg, Word("13", 934.9, 898, 939.3, 908))


def test_actual_opaque_cover_required_for_replacement():
    mask = b"1 g 1865 125 m 1884 125 l 1884 148 l 1865 148 l 1865 125 l h f"
    value = _overlaid(mask)
    assert value and value["value"] == "3" and value["method"] == "layout"
    assert not _overlaid(mask.replace(b"1 g", b"0.5 g"))
    with pytest.raises(ValueError, match="Not a rectangle"):
        _overlaid(mask.replace(b"1865 148", b"1871 148"))
    assert not _overlaid(mask, b"0 g 1871 132 3 4 re f")
    assert not _overlaid(b"1 g 1868 125 4 21 re f")
    assert not _overlaid(mask.replace(b" h f", b" h S"))


def test_nonrectangular_mask_is_never_inferred_from_its_bounds():
    rect = [(0, 0), (11, 0), (11, 11), (0, 11)]
    assert revision_layers._rectangle(rect) == (0, 0, 11, 11)
    with pytest.raises(ValueError):
        revision_layers._rectangle([rect[0], rect[2], rect[1], rect[3]])


def test_standalone_revision_heading_followed_by_a_different_title_cell():
    for text in ("HE PIN:", "Safety, Health and Environmental"):
        assert not list(drawing._lines("Rev:\n" + text, spatial=True))
    assert list(drawing._lines("Rev:\nB17", spatial=True)) == [(1, "revision", "rev", "B17")]
    assert list(drawing._lines("Rev: A02", spatial=True))
    assert list(drawing._lines("Rev:\nHE PIN:", spatial=False))


def test_large_issue_shares_baseline_with_set_number():
    code = hit(
        "drawing_id", Word("TR999991/APP/3.1", 820, 934, 943, 949), "Drawing number", "layout"
    )
    words = [
        Word("Rev:", 952, 917, 958, 921),
        centred("1", 966, 942, 15),
        centred("Drawing", 828, 919, 4),
        Word("A1", 942, 963, 951, 971),
    ]
    assert sheet_reference._large_digit(words, code)["value"] == "1"
    assert not sheet_reference._large_digit(words + [centred("2", 965, 942)], code)
    assert not sheet_reference._large_digit(words, {**code, "value": "BR-991"})
    assert not sheet_reference._large_digit(words[:-1], code)


def _pin():
    def cell(text, offset, y, h=3):
        return Word(
            text, 802 + offset, 919 + y - h / 2, 802 + offset + len(text) * 1.4, 919 + y + h / 2, 94
        )

    heads = [
        cell(k, a, b)
        for k, a, b in [
            ("Drawing", -7, -6),
            ("Number", 9, -6),
            ("HE", -5, 0),
            ("PIN", 0, 0),
            ("Originator", 35, 0),
            ("Volume", 63, 0),
            ("Project", 125, -6),
            ("Revision", 125, 18),
            ("Location", 0, 34),
            ("Type", 52, 34),
            ("Role", 67, 34),
            ("Number", 88, 34),
            ("HE999991", 130, 5),
        ]
    ]
    data = [
        cell(s, x, y, 6)
        for s, x, y in [
            ("HE999991", -5, 9),
            ("DSN", 30, 9),
            ("SRV", 61, 9),
            ("SIT4_NTH", -1, 24),
            ("DR", 52, 24),
            ("CB", 66, 24),
            ("28405", 88, 24),
        ]
    ]
    return heads + data


def test_ocr_pin_grid_requires_repeat_reference_underscore_and_serial(monkeypatch):
    words = _pin()

    def detect(first, second):
        return component_grid.pin_cells(
            first, lambda *a: Image.new("L", (60, 35), 255), lambda *a: second
        )

    monkeypatch.setattr(component_grid, "_values", lambda *a, **k: ink("P13", 941, 948))
    code, rev = detect(words, words)
    assert code["value"] == "HE999991-DSN-SRV-SIT4_NTH-DR-CB-28405"
    assert rev["value"] == "P13"
    for i, s in [(12, "HE999993"), (16, "SIT4NTH"), (19, "28406")]:
        bad = words[:]
        bad[i] = replace(bad[i], text=s)
        assert not detect(bad, words)
    assert not detect(words, [v for v in words if v.text != "Drawing"])
    monkeypatch.setattr(component_grid, "_values", lambda *a, **k: None)
    assert detect(words, words) == [code]


def test_earthworks_preserve_significant_qualifiers_and_chainage():
    lead = line("APPROXIMATE HEIGHT OF EMBANKMENT ABOVE EXISTING GROUND LEVEL")
    row = line("AT CH. 15200m = 4.50m", y=228)
    words = lead + row
    [v] = route_notes._earthwork(lead, [lead, row], words)
    assert v["kind"] == "height" and v["value_mm"] == "4500" and v["raw"] == "4.50m"
    assert "Approximate" in v["label"] and "chainage 15200 m" in v["context"]
    assert not list(route_notes._earthwork(lead, [lead, row[:-2]], words))
    alt = line("APPROXIMATE HEIGHT OF CUTTING ABOVE EXISTING GROUND LEVEL")
    assert not list(route_notes._earthwork(alt, [alt, row], alt + row))
    assert not list(route_notes._earthwork(lead, [lead, row, row], words))


def test_profile_line_hidden_numbers_are_not_used():
    raw = "AT CH. 5100M = 4.40M 1.0"
    start = raw.index(" 1.0") + 1
    hidden = set(range(start, len(raw)))

    class Chars:
        def get_charbox(self, i, *, loose):
            return (220, 800, 225, 809) if i >= start else (431, 157, 436, 165)

    def keep(q):
        return recognition._profile_line(Chars(), re.match(".*", raw), q, (0, 0, 1000, 1000), 0)

    assert keep(hidden)
    assert not keep(hidden | {raw.index("4")})
    assert not keep(set())


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("5.65m MIN. PROPOSED HEADROOM", True),
        ("6.2m MINIMUM HEADROOM", True),
        ("5.65 MIN. PROPOSED HEADROOM", False),
        ("5.65m EXISTING HEADROOM", False),
        ("5.65m MINIMUM HEADROOM + 0.2m", False),
        ("16m PROPOSED HEADROOM", False),
    ],
)
def test_outlined_clearance_needs_a_complete_visible_label(text, ok):
    v = outline_evidence._minimum(line(text, height=5, score=94))
    assert bool(v) == ok
    if v:
        assert v["kind"] == "clearance" and v["review_required"]
        assert ("proposed" in v["label"]) == ("PROPOSED" in text)
        assert not outline_evidence._agreed([v, dict(v, raw="7.8m")])


def test_ocr_paving_detail_does_not_turn_aggregate_size_into_thickness(monkeypatch):
    rect = (10, 85, 366, 117)

    def read(*phrases):
        first = iter(line(s, x=50, y=96, height=7, score=96) for s in phrases)
        monkeypatch.setattr(recognition, "region", lambda *a: None)
        monkeypatch.setattr(recognition, "tess_words", lambda *a: next(first))
        return list(outlined_notes.details(None, None, [rect]))

    good = "55mm AC14 dense surf 100/150 to clause 912"
    [v] = read(good, good)
    assert v["method"] == "ocr" and v["value_mm"] == "55" and v["kind"] == "thickness"
    assert not read(good, good.replace("55mm", "65mm"))
    assert not read("14mm aggregate", "14mm aggregate")
    assert not read("50mm upstand at crossings")
    assert not read("45mm minimum AC20 dense bin")


def test_road_label_in_isolation_cannot_produce_a_width():
    words = [centred("C/R", 360, 421), centred("1.3m", 360, 429)]
    assert not list(section_widths.labelled_metres(words, {"SECTION", "LANE", "STRIP", "HARD"}))


def test_elevation_grid_requires_two_distinct_aligned_markers():
    fig = centred("22500", 460, 432, 6)
    head = [centred("ELEVATION", 455, 620, 11), centred("A", 487, 620, 11)]
    other = line("BRIDGE PLAN SECTION OVERBRIDGE PARAPET CARRIAGEWAY", x=200, y=920)

    def apply(marks):
        entry = {
            "kind": "unassigned",
            "line_bbox": [360, 435, 560, 436],
            "bbox": bbox(fig),
            "method": "layout",
            "unit_basis": "sheet_note",
            "unit_note": MM,
            "raw": "22500",
            "value_mm": "22500",
        }
        bridge_labels.apply_captions([fig, *head, *other, *marks], [entry])
        return entry

    lft = centred("G2", 360, 404, 11)
    rgt = centred("G3", 560, 404, 11)
    value = apply([lft, rgt])
    assert value["kind"] == "span" and "G2 to G3" in value["label"]
    assert apply([lft])["kind"] == "unassigned"
    assert apply([lft, replace(rgt, text="G4")])["kind"] == "unassigned"
    assert apply([lft, rgt, centred("SKEW", 475, 432)])["kind"] == "unassigned"
