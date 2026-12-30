"""The source-only check can abstain without fabricating part of a title."""

import io
import json

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_title_block import sheet

from uk_data_mcp._page_worker import copy_page
from uk_data_mcp.assurance.title_block import Word
from uk_data_mcp.title_review import cells


def read(data):
    return json.loads(copy_page(data, 1, title_only=True)[1])


def revise_stream(change):
    source = PdfReader(io.BytesIO(sheet("ROAD-999")))
    page = source.pages[0]
    content = DecodedStreamObject()
    content.set_data(change(page.get_contents().get_data()))
    page[NameObject("/Contents")] = content
    out = io.BytesIO()
    with PdfWriter() as writer:
        writer.add_page(page)
        writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("mode", [b"3 Tr", b"7 Tr", b"1 1 1 rg"])
def test_suspect_layer_in_corner_withholds_both_cells(mode):
    pdf = revise_stream(lambda s: s.replace(b"BT ", b"BT " + mode + b" ", 1))
    assert read(pdf) == {"outcome": "uncertain_text", "fields": {}}


def test_rotated_source_and_multiple_competing_numbers():
    # Counter-rotate the page and content so the title is upright on screen.
    out = io.BytesIO()
    with PdfWriter() as writer:
        page = writer.add_page(PdfReader(io.BytesIO(sheet("ROAD-999"))).pages[0])
        page.rotate(90)
        page.transfer_rotation_to_content()
        page.rotate(270)
        writer.write(out)
    assert read(out.getvalue())["fields"] == read(sheet("ROAD-999"))["fields"]
    result = read(sheet("ROAD-999", extra=[(1550, 240, 11, "Drawing Number")]))
    assert not result["fields"]
    for code in ("B02", "P05"):
        result = read(sheet("ROAD-999", extra=[(1880, 106, 16, code)]))
        assert result == {"outcome": "uncertain_text", "fields": {}}
    # PDFium can eliminate an exact duplicate run. It must never double digits.
    item = read(sheet("ROAD-999", extra=[(1880, 106, 16, "C03")]))["fields"].get("revision")
    assert item is None or item["value"] == "C03"


def test_raised_revision_beside_sheet_size_requires_context():
    words = [
        Word("Drawing", 797, 950, 812, 955),
        Word("Number", 813, 950, 830, 955),
        Word("DR-880-64007", 798, 957, 946, 965),
        Word("Original", 922, 862, 933, 867),
        Word("Size", 934, 862, 940, 867),
        Word("Revision", 945, 862, 959, 867),
        Word("A1", 925, 869, 933, 875),
        Word("B08", 946, 869, 955, 875),
        Word("Scale", 923, 880, 931, 885),
    ]
    assert cells(words)["revision"]["value"] == "B08"
    assert "revision" not in cells(words[:-1])
    assert "revision" not in cells(words + [Word("Rev", 910, 813, 918, 818)])


def test_map_label_overprint_away_from_title_does_not_hide_issue():
    data = sheet("ROAD-999", extra=[(1260, 303, 14, "105"), (1260, 303, 14, "110")])
    assert read(data)["fields"]["revision"]["value"] == "C03"


def test_only_a_known_catalogue_pane_conflict_is_permitted():
    from test_bridge_crosscheck import duplicate_setting

    from uk_data_mcp.drawing_page import check_pdf_title

    title = check_pdf_title(duplicate_setting(), 1)
    assert title["check_pdf_view"] is True and "visible layers" in title["warning"]
    assert not title["fields"]
    for data in (
        duplicate_setting(conflict=True),
        duplicate_setting(nested=True),
        duplicate_setting().replace(b"/UseOC", b"/Other"),
    ):
        with pytest.raises(ValueError, match="Cannot isolate"):
            check_pdf_title(data, 1)


def test_do_not_report_an_application_or_a_filename_as_a_drawing():
    for number in ("TR123456/APP/2.9", "ABC-123.dwg"):
        assert "drawing_id" not in read(sheet(number))["fields"]
    words = [
        Word("Application", 815, 944, 833, 949),
        Word("Document", 834, 944, 849, 949),
        Word("Number", 850, 944, 862, 949),
        Word("Rev", 914, 944, 920, 949),
        Word("TR019999", 827, 953, 863, 966),
        Word("D06", 915, 953, 926, 966),
    ]
    assert cells(words) == {"revision": {"value": "D06", "bbox": [915, 953, 926, 966]}}
    assert not cells(words[1:])
    assert not cells(words + [Word("P", 909, 953, 914, 966)])
