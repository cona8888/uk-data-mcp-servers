"""Synthetic microfilm, selectable overlays and divided title cells."""

import io
import struct
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_title_block import encoded, sheet

from uk_data_mcp.assurance import _pdf_worker as worker
from uk_data_mcp.assurance import (
    component_grid,
    drawing,
    film_decimals,
    microfilm,
    outlined_grid,
    recognition,
    searchable_scan,
    sheet_reference,
    title_ink,
)
from uk_data_mcp.assurance.title_block import Word


def test_single_region_limits_and_second_opinion():
    dimensions = struct.pack(">II", 12000, 8200)
    info = struct.pack(">IBBBI", 0, 48, 0, 1, 19) + dimensions + bytes(8) + b"\x40\0\0"
    region = dimensions + bytes(8) + b"\x02\0" + bytes(15) + b"\xff\xac"
    data = info + struct.pack(">IBBBI", 1, 38, 0, 1, len(region)) + region
    ok = searchable_scan._single_region
    assert ok(data, 12000, 8200)
    assert not ok(data, 12001, 8200)
    assert not ok(data[:-1], 12000, 8200)
    assert not ok(data + b"\xff\xac", 12000, 8200)
    assert not ok(data[:49] + b"\x01" + data[50:], 12000, 8200)
    assert not ok(data.replace(dimensions, struct.pack(">II", 20000, 20000)), 20000, 20000)


def overlay():
    original = sheet(
        "FAKE-99", extra=[(100, 400, 15, "3500mm THICK WING WALL"), (100, 700, 18, "BRIDGE")]
    )
    doc = PdfWriter()
    page = doc.add_page(PdfReader(io.BytesIO(original)).pages[0])
    obj = DecodedStreamObject()
    obj.set_data(page.get_contents().get_data().replace(b"BT ", b"BT 3 Tr "))
    page[NameObject("/Contents")] = doc._add_object(obj)
    out = io.BytesIO()
    doc.write(out)
    return out.getvalue()


def test_unpainted_text_is_not_a_dimension_or_spatial_title():
    data = worker.read_one(encoded(overlay()), recognition.Reader(), False)
    (region,) = data["regions"]
    assert not region["dimensions"] and not region["hits"]
    assert "verify_image_text" in region["issues"]


def test_failed_scan_geometry_check_does_not_use_hidden_layer(monkeypatch):
    data = overlay()
    # Simulate the first parser accepting the structure. PDFium sees no image.
    monkeypatch.setattr(
        worker, "_strict", lambda data: {"pages": [""], "searchable": {0: (12000, 8200, 1, b"")}}
    )

    def no_fallback(*a, **kw):
        pytest.fail("A rejected scan should never reach a text or rewrite fallback")

    monkeypatch.setattr(worker, "_bounded_copy", no_fallback)
    reader = recognition.Reader()
    monkeypatch.setattr(reader, "examine", no_fallback)
    result = worker.read_one(encoded(data), reader, False)
    assert result["pages"] == [""]
    assert result["regions"] == [{"issues": ["pdf_raster_limit", "verify_image_text"]}]
    assert not drawing._extract(result, "issued", "hash", "test")["fields"]


def phrase(last="BUILT", confidence=85):
    return [Word("AS", 25, 120, 210, 700, 88), Word(last, 260, 120, 940, 700, confidence)]


def test_frame_header_needs_scanner_and_scale_context():
    words = [Word(text, 1, 2, 3, 4) for text in ("MICROFILM", "SCALE", "ROLL", "DATE", "INCHES")]
    assert microfilm._header(words)
    assert not microfilm._header(words[:-1])
    assert not microfilm._header(words[1:])


@pytest.mark.parametrize("bad", ["NOT", "VOID", "SUPERSEDED", "DRAFT"])
def test_frame_rejects_negative_or_mixed_words_even_when_other_votes_agree(monkeypatch, bad):
    image = Image.new("L", (1050, 800), 255)
    line = image.crop((0, 0, 260, 60))
    monkeypatch.setattr(microfilm, "_windows", lambda im: [(line, 0, 4, 4, (20, 50, 400, 140))])
    monkeypatch.setattr(microfilm, "_single_line", lambda im: line)

    def voted(votes):
        reads = iter(votes)
        monkeypatch.setattr(recognition, "tess_words", lambda *a: next(reads))
        return microfilm.stamp(
            image, SimpleNamespace(started=(time.monotonic(), time.process_time()))
        )

    negative = [Word(bad, 0, 10, 15, 40, 97), *phrase()]
    assert not voted([phrase(), phrase(), phrase(), negative])
    assert not voted([phrase(), phrase(), phrase("CONSTRUCTED"), []])
    assert not voted([[]] * 4 + [phrase(), negative, phrase(), phrase()])
    assert not voted([[]] * 4 + [phrase(), [], [], []])
    assert not voted([[]] * 4 + [phrase(confidence=72)] * 4)
    hit = voted([[]] * 4 + [phrase(), [], phrase(), []])
    assert hit["value"] == "as-built" and hit["separate_mark"] and hit["method"] == "ocr"


def test_disputed_digit_requires_an_independent_read_without_competing_numerals(monkeypatch):
    patch = Image.new("L", (60, 34), 0)

    def confirm(votes, value="450", readings=("450", "480")):
        digits = iter(votes)
        monkeypatch.setattr(
            recognition, "tess_words", lambda *a: [Word(next(digits), 0, 0, 20, 24, 94)]
        )
        return microfilm._confirm_digit(
            None, patch, [(0, 18), (20, 38), (40, 58)], value, set(readings)
        )

    assert confirm("55S55")
    assert not confirm("55585")
    assert not confirm("55SSS")
    assert not confirm("55555", readings=("480", "490"))
    assert not confirm("55555", readings=("450", "481"))
    assert not confirm("ZZZZZ", value="Z", readings=("Z", "X"))


def test_raised_decimal_is_ink_distinct_from_a_dash_or_baseline_period():
    def check(dot):
        im = Image.new("L", (68, 32), 255)
        draw = ImageDraw.Draw(im)
        for rect in ((0, 2, 12, 29), (28, 1, 44, 29), (48, 9, 66, 29), dot):
            draw.rectangle(rect, fill=0)
        return film_decimals._parts(im)

    assert check((18, 14, 21, 17))
    assert not check((18, 25, 21, 28))
    assert not check((15, 15, 24, 16))
    assert not check((18, 14, 18, 14))


def test_blank_and_single_dash_not_a_run_of_noise():
    ink = Image.new("L", (44, 36), 0)
    assert title_ink._separator(ink) == " "
    ImageDraw.Draw(ink).rectangle((7, 16, 31, 19), fill=255)
    assert title_ink._separator(ink) == "-"
    ImageDraw.Draw(ink).rectangle((7, 27, 31, 30), fill=255)
    assert title_ink._separator(ink) is None


def test_zone_confirms_readings_without_inserting_the_prefix():
    word = Word("AB4_YZ_KL", 100, 100, 140, 110, 90)
    valid = [word, replace(word, confidence=73), replace(word, confidence=66)]
    confirm = outlined_grid._confirmed_location
    assert confirm(valid, "AB4").text == word.text
    assert not confirm(valid[:2], "AB4")
    assert not confirm(valid, "AB7")
    assert not confirm(valid, None)
    assert not confirm(valid + [replace(word, text="AB4_YZ_K1")], "AB4")


def test_title_number_and_rev_cells_need_all_three_headings_and_a_unique_issue():
    cells = [
        Word("Title:", 770, 910, 790, 915),
        Word("Bridge", 800, 920, 860, 928),
        Word("Number:", 770, 950, 790, 955),
        Word("Rev:", 912, 950, 930, 955),
        Word("XY2700/223", 799, 960, 880, 969),
        Word("P05", 938, 960, 953, 969),
    ]
    assert [v["value"] for v in component_grid.title_serial(cells)] == ["XY2700/223", "P05"]
    assert not component_grid.title_serial(cells[1:])
    assert not component_grid.title_serial(cells + [replace(cells[-1], text="P04")])


def test_raised_issue_needs_adjacent_size_and_scale():
    hit = {"key": "drawing_id", "value": "EX-334", "bbox": [710, 930, 920, 940], "method": "layout"}
    words = [
        Word("ORIGINAL", 888, 820, 904, 826),
        Word("SIZE", 905, 820, 915, 826),
        Word("REVISION", 920, 820, 950, 826),
        Word("A3", 901, 827, 911, 834),
        Word("P03", 921, 827, 942, 834),
        Word("SCALE", 897, 840, 913, 846),
    ]
    assert component_grid.issue_by_size(words, [hit])["value"] == "P03"
    assert not component_grid.issue_by_size(words[:-1], [hit])
    assert not component_grid.issue_by_size(words, [hit, {"key": "revision", "value": "P01"}])
    assert not component_grid.issue_by_size(words + [replace(words[4], text="P06")], [hit])
    # A different font engine can shrink the height of the heading,
    # leaving intact horizontal alignment in the neighbouring size cell.
    narrow = [
        Word("ORIGINAL", 897, 821, 908, 825),
        Word("SIZE", 910, 821, 916, 825),
        Word("REVISION", 920, 821, 938, 825),
        Word("A1", 899, 826, 912, 832),
        Word("P03", 921, 826, 934, 831),
        Word("SCALE", 897, 836, 909, 840),
    ]
    assert component_grid.issue_by_size(narrow, [hit])["value"] == "P03"
    narrow[-1] = replace(narrow[-1], left=862, right=881)
    assert not component_grid.issue_by_size(narrow, [hit])


def test_set_number_requires_sheet_count_and_explicit_competition_survives():
    cells = [
        Word(w, x, 923, x + 8, 929)
        for x, w in zip([810, 821, 831, 841, 851], ["Sheet", "2", "of", "4", "Rev"])
    ]
    panel = [800, 900, 900, 915]
    assert sheet_reference._numbered_sheet(cells, panel)
    assert not sheet_reference._numbered_sheet(cells[:-1], panel)
    assert not sheet_reference._numbered_sheet([*cells, replace(cells[3], text="7")], panel)
    assert not sheet_reference._numbered_sheet(
        [*cells[:3], replace(cells[3], text="1"), cells[4]], panel
    )
    hit = {
        "key": "drawing_id",
        "value": "XX-QA-ZZ-DR-9876",
        "label": "Drawing number (ProjectWise footer)",
        "method": "layout",
        "bbox": [810, 976, 920, 985],
    }
    region = {"hits": [hit], "issues": ["check_application_reference"]}

    def read(extra):
        doc = {"pages": ["Drawing Number: TR12345/APP/2.19\n" + extra], "regions": [region]}
        return drawing._extract(doc, "issued", "hash", "test")["fields"]["drawing_id"]

    assert read("")["value"] == hit["value"]
    assert read("Drawing Number: XX-QA-ZZ-DR-9999")["state"] == "ambiguous"
