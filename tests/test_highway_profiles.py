"""Geometric guards for UK road profiles and drawing-number grids."""

from dataclasses import replace

import pytest
from test_bridge_fields import centred
from test_dimensions import line

from uk_data_mcp.assurance import drawing, route_notes, sheet_reference
from uk_data_mcp.assurance.title_block import Word, hit


def captions(text, extra=()):
    words = line("BRIDGE", y=55) + line(text) + list(extra)
    return list(route_notes.read(words, {}, None, [], None))


@pytest.mark.parametrize("label", ["Minimum Headroom Clearance", "Min. Headroom"])
def test_headroom_keeps_minimum_and_literal_units(label):
    (entry,) = captions(f"{label} = 4.93m")
    assert (entry["kind"], entry["value_mm"], entry["unit_basis"]) == ("clearance", "4930", "value")
    assert "Minimum" in entry["label"]
    assert entry["review_required"]


@pytest.mark.parametrize(
    "caption",
    [
        "Minimum Headroom = 4.93",
        "Minimum Headroom = 4930mm",
        "Not Minimum Headroom = 4.93m",
        "Minimum Headroom = 4.93m or 5.03m",
        "Minimum Headroom = 4.93m + 25mm",
        "Minimum Headroom = 4.93m AOD",
        "Minimum Headroom = 4.93m ± 25mm",
        "Minimum Headroom = 4.93m ASSUMED",
    ],
)
def test_qualified_or_nonmetric_equality_is_not_literal_minimum(caption):
    assert not captions(caption)


@pytest.mark.parametrize("qualifier", ["NOT", "TBC", "mm", "+", "OR", "VARIABLE"])
def test_minimum_continuations_survive_line_segmentation(qualifier):
    assert not captions("Minimum Headroom = 4.93m", line(qualifier, x=169, y=226))


def _gather(words, prior=()):
    return list(sheet_reference.missing_fields(words, [], 1.4, prior))


def _row(labels, xs, y, height=4):
    return [centred(t, x, y, height) for t, x in zip(labels.split(), xs, strict=True)]


def test_section_direction_table_without_footer_requires_complete_headings_and_revision():
    grid = (
        _row("Drawing Number Revision", [812, 828, 963], 910)
        + _row("Project Originator Volume", [810, 875, 913], 916)
        + _row("HX123456 ABC XYZ", [818, 875, 913], 924, 7)
        + _row("AB1 DR CH 1234", [875, 894, 913, 939], 938, 7)
        + _row(
            "Section Type ID Direction Type Role Number", [811, 835, 851, 875, 894, 913, 939], 945
        )
        + _row("PW Stage Code", [958, 966, 976], 931)
        + _row("P03", [967], 920, 7)
    )
    code, revision = _gather(grid)
    assert (code["value"], revision["value"]) == ("HX123456-ABC-XYZ-AB1-DR-CH-1234", "P03")
    for word in grid:
        assert not _gather([v for v in grid if v is not word]), word
    assert not _gather(grid + [replace(grid[-1], text="P04")])
    assert not _gather(grid, [{**revision, "value": "P04"}])
    assert not _gather(grid + [Word("HX123456-ABC-XYZ-AB1-DR-CH-1237", 805, 949, 943, 956)])


def test_component_key_is_distinct_from_a_job_code():
    words = (
        line("Drawing Identifier", x=790, y=877, height=5)
        + _row(
            "Project - Originator - Zone - Level - File Type - Role - Number Revision",
            [797, 807, 819, 832, 839, 845, 852, 859, 866, 876, 882, 889, 895, 903, 962],
            886,
        )
        + [Word("A100-ABC-STN-XX-DR-BG-0099", 790, 891, 906, 899), centred("P07", 962, 895, 8)]
    )
    code, revision = _gather(words)
    assert code["value"] == words[-2].text and revision["value"] == "P07"
    assert not _gather(words[1:])
    assert not _gather(words[:-1])
    assert not _gather(words + [centred("P10", 961, 895, 8)])


@pytest.mark.parametrize("heading", ["Drawingnumber", "Drawing number"])
def test_figure_in_drawing_number_box_cannot_come_from_body_text(heading):
    words = (
        line("Drawing Status FINAL", x=798, y=863, height=10)
        + line(heading, x=798, y=888, height=10)
        + _row("Figure 7.3", [883, 921], 895, 16)
        + _row("Rev", [971], 893, 10)
        + _row("2", [971], 900, 16)
    )
    code, revision = _gather(words)
    assert code["value"] == "Figure 7.3" and revision["value"] == "2"
    assert not _gather(words[1:]) and not _gather(words[:-1])
    assert not _gather(words + [centred("B", 975, 900, 16)])
    assert not _gather(words, [hit("drawing_id", words[1], "Ref", "layout")])
    assert not drawing.drawing_identifier("Figure 7.3")
    doc = {"pages": ["See Figure 7.3."], "regions": [{"hits": [code, revision], "issues": []}]}
    assert "drawing_id" in drawing._extract(doc, "sample", "0" * 64, "test")["fields"]
