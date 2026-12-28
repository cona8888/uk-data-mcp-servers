"""Synthetic checks for the archive reader and its refusal to guess."""

from __future__ import annotations

import zlib
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from uk_data_mcp.assurance import (
    component_grid,
    dimensions,
    outlined_grid,
    recognition,
    ruled_scans,
    scan_frames,
)
from uk_data_mcp.assurance import contract_detail as detail
from uk_data_mcp.assurance import outline_dimensions as outlines
from uk_data_mcp.assurance import support_spans as spans
from uk_data_mcp.assurance.title_block import Word, ambiguous_ocr_number
from uk_data_mcp.bridge_check import raster

NOTE = dict(
    unit="mm", raw="DIMENSIONS IN MM", method="layout", confidence=None, bbox=[814, 53, 942, 60]
)


def word(value, x, y, width=7, confidence=None):
    return Word(value, x - width / 2, y - 2.5, x + width / 2, y + 2.5, confidence)


def row(text, x, y):
    out = []
    for part in text.split():
        width = 2 * len(part)
        out.append(word(part, x + width / 2, y, width))
        x += 1 + width
    return out


def reads(words, note=NOTE):
    return list(spans.labelled(words, {v.token for v in words}, note, dimensions._candidate))


def axes():
    return [
        *row("ELEVATION OF BRIDGE", 40, 30),
        word("CL", 100, 70),
        word("ABUTMENT", 110, 70, 14),
        word("CL", 300, 70),
        word("PIER", 311, 70, 8),
        word("21450", 200, 83, 13),
    ]


def test_axis_pair_is_neither_clear_span_nor_scale_measurement():
    words = axes()
    (v,) = reads(words)
    assert v["kind"] == "span" and v["value_mm"] == "21450"
    assert "axes" in v["label"] and "clear span" in v["context"]
    assert v["review_required"] and v["unit_note"] == NOTE
    assert not reads(words, None)
    assert not reads(words, dict(NOTE, method="ocr"))
    assert not reads(words, dict(NOTE, unit="m"))
    assert not reads(words[:-1])
    assert not reads([*words, word("CL", 240, 70), word("PIER", 248, 70)])


@pytest.mark.parametrize("flag", ["MIN", "MAX.", "SQUARE", "TBC", "SKEW", "±", "TO", "NOT"])
def test_axis_pair_vetoes_nearby_qualifiers(flag):
    assert not reads([*axes(), word(flag, 201, 77)])


def test_approximate_metric_span_requires_whole_direction_and_keeps_qualifier():
    words = [
        *axes()[:-1],
        word("34.0m", 193, 83, 12),
        word("APPROX.", 206, 83, 12),
        word("ALONG", 189, 89, 11),
        word("CENTRELINE", 206, 89, 21),
    ]
    (v,) = reads(words, None)
    assert "Approximate" in v["label"] and "along centreline" in v["context"]
    assert v["value_mm"] == "34000" and "unit_note" not in v
    assert not reads(words[:-1])
    assert not reads([*words[:-2], words[-1]])
    assert not reads([*words, word("ONLY", 223, 89)])


def test_distinguish_clear_and_overall_dimensions():
    words = [
        *row("SECTION BRIDGE", 90, 30),
        word("2600", 300, 80),
        word("CLEAR", 294, 87, 10),
        word("WIDTH", 306, 87, 10),
    ]
    (v,) = reads(words)
    assert v["kind"] == "width" and v["label"] == "Clear width"
    assert not reads([*words, word("MIN.", 279, 87)])
    assert not reads([*words, word("TBC", 300, 93)])
    assert not reads(words, None)
    assert not reads([*words[:-1], word("LENGTH", 306, 87, 10)])
    (v,) = reads([*words[:-2], word("OVERALL", 294, 87, 10), word("LENGTH", 306, 87, 10)])
    assert v["kind"] == "length" and v["value_mm"] == "2600"


def test_starred_distances_need_an_unambiguous_direction_note():
    words = [*row("SECTION BRIDGE", 90, 30)]
    for x, n in [(115, "2200"), (180, "3200"), (246, "4250")]:
        words.extend([word(n + "*", x, 80), word("VERGE", x, 87, 11)])
    note = [
        *row("* DIMENSIONS SHOWN ARE MEASURED SQUARE TO THE", 50, 143),
        *row("A23 MAINLINE AND NOT SKEWED WITH THE STRUCTURE", 50, 148),
        word("BELOW", 57, 153),
    ]
    assert not reads(words)
    assert not reads(words + note[:-1])
    assert not reads([*words, *note, word("*", 83, 205)])
    results = reads(words + note)
    assert len(results) == 3
    assert all(v["raw"].endswith("*") and "A23" in v["context"] for v in results)
    assert results[1]["value_mm"] == "3200" and "square" in results[1]["label"]


def test_same_position_duplicate_digits_require_independent_title_check():
    words = [
        *row("ORIGINATOR TYPE ROLE", 730, 815),
        word("NUMBER", 860, 881, 22),
        word("000013", 860, 875, 22),
    ]
    glyphs = [word(c, 852 + i * 3, 875, 2) for i, c in enumerate("000013")]
    assert not component_grid.overprint(words, glyphs)
    over = [word(c, 854 + (i // 2) * 6, 875, 2) for i, c in enumerate("000013")]
    assert component_grid.overprint(words, over)
    assert not component_grid.overprint(words[1:], over)
    assert not component_grid.overprint(words, [replace(v, text="X") for v in over])


def test_ocr_serial_boundary_abstains_instead_of_correcting():
    assert ambiguous_ocr_number("HE123456-ABC-BRO3-ZZ-DR-DC-000033")
    assert not ambiguous_ocr_number("HE123456-ABC-BR03-ZZ-DR-DC-000033")


def test_anchored_outline_grid_needs_every_caption_and_empty_body():
    words = [
        word(n, 806 + x, 910 + y)
        for n, x, y in [
            ("DRAWING", 0, 0),
            ("NUMBER", 11.7, 0),
            ("REV", 95.3, 0),
            ("PIN", 22.6, 5.8),
            ("ORIGINATOR", 40.3, 5.8),
            ("VOLUME", 70.8, 5.8),
            ("LOCATION", 0, 34.4),
            ("TYPE", 50.3, 34.4),
            ("ROLE", 63.1, 34.4),
            ("NUMBER", 77.2, 34.4),
        ]
    ]
    frame = outlined_grid.find(words)
    assert frame and frame.left == 806
    assert not outlined_grid.find(words[:-1])
    assert not outlined_grid.find([*words, word("REV", 930, 943)])
    assert not outlined_grid.find([*words, word("067832", 890, 935)])
    assert not outlined_grid.find([*words[:-1], word("NUMBER", 860, 940)])


def test_ink_confirmation_vetoes_conflicting_repeated_cell(monkeypatch):
    frame = outlined_grid.Frame(804, 915, 1, 1)
    parts = ["HE123456", "ABC", "DET", "ZN1_E_Z_ZZ", "DR", "ZZ", "0055", "P01"]
    calls = []

    def read(image, rect, idx, pattern, ocr):
        calls.append(idx)
        answer = "0056" if disagree and idx == 6 and calls.count(idx) == 2 else parts[idx]
        return [Word(answer, *rect, 90)]

    def crop(box, size):
        return Image.new("L", (600, 170), 255)

    monkeypatch.setattr(outlined_grid, "_read_cell", read)
    disagree = False
    number, rev = outlined_grid.read(frame, crop, None)
    assert number["value"] == "-".join(parts[:-1]) and rev["value"] == "P01"
    calls.clear()
    disagree = True
    assert not outlined_grid.read(frame, crop, None)


def test_intersecting_grey_grid_is_removed_only_in_the_ocr_copy():
    image = Image.new("L", (140, 70), 255)
    painter = ImageDraw.Draw(image)
    painter.line((70, 0, 70, 69), fill=120)
    painter.line((45, 30, 79, 30), fill=0, width=2)
    painter.rectangle((66, 41, 68, 43), fill=0)
    crop, changed = detail._separate_rule(image, (36, 20, 96, 45))
    assert changed and crop.getpixel((36, 2)) == 255 and crop.getpixel((36, 11)) == 0
    assert image.getpixel((70, 27)) == 120 and crop.getpixel((34, 23)) == 0
    painter.line((82, 0, 82, 69), fill=122)
    assert not detail._separate_rule(image, (36, 20, 96, 45))[1]


def test_contract_figure_needs_unanimous_digits(monkeypatch):
    image = Image.new("L", (192, 80), 255)
    box = (32, 13, 140, 45)

    def simulate(*texts):
        data = iter(texts)
        monkeypatch.setattr(
            recognition, "tess_words", lambda *a: [word(next(data), 45, 60, 40, 93)]
        )
        return detail._read(image, box, None)

    assert simulate("3000", "3000", "5000") is None
    assert simulate("4.0m", "40m", "4.0m") is None
    assert simulate("3.56m", "3.56m", "3.56m") == ("3.56m", 93)
    assert simulate("7800m Carriageway") is None
    assert simulate("1200 max") is None
    assert simulate("3,56m") is None
    ImageDraw.Draw(image).line((72, 0, 72, 79), fill=115)
    assert not simulate("1/34", "1234", "1234", "1234", "1254")


def test_contract_row_missing_or_broken_arrow():
    values = [13] * 6 + [27] * 4 + [40] * 2 + [67] * 5 + [13] * 7
    assert detail._wing(values) == (16, 67)
    assert not detail._wing(values[:23])
    assert not detail._wing([13] * 24)
    assert not detail._wing(values[:-2] + [0, 0])
    assert not detail._wing([100] * 24)


def test_contract_issue_needs_repeated_ink_and_no_contrary_revision(monkeypatch):
    view = Image.new("L", (112, 88), 0)
    monkeypatch.setattr(detail.cells, "passes", lambda *a: [("C", 95), ("C", 83), ("C", 75)])
    monkeypatch.setattr(recognition, "tess_words", lambda *a: [])
    import re

    code = re.compile("[A-Z]")
    assert detail._repeat(view, (20, 20, 65, 42), None, code).text == "C"
    monkeypatch.setattr(recognition, "tess_words", lambda *a: [word("CC", 55, 30, 12, 88)])
    assert not detail._repeat(view, (20, 20, 65, 42), None, code)


def test_outline_label_requires_repeated_rule_numbers(monkeypatch):
    image = Image.new("L", (160, 62), 255)
    ink = ImageDraw.Draw(image)
    for x in (55, 73, 91):
        ink.rectangle((x, 19, x + 11, 47), fill=0)
    monkeypatch.setattr(recognition, "_upright", lambda *a: image)

    def simulate(*texts):
        data = iter(texts)
        monkeypatch.setattr(
            recognition, "tess_words", lambda *a: [word(next(data), 35, 25, 20, 94)]
        )
        return outlines._figure(None, None, (100, 230, 650, 4), NOTE)

    v = simulate("420", "420", "420")
    assert v and v["kind"] == "unassigned" and v["rotate_ccw"] == 90 and v["unit_note"] == NOTE
    assert not simulate("420", "470", "420")
    assert not simulate("4.2")
    ink.rectangle((70, 43, 71, 47), fill=0)
    assert not simulate("420", "420", "420")


def test_blurred_status_is_a_review_pointer_even_with_perfect_votes(monkeypatch):
    image = Image.new("L", (844, 466), 255)
    ink = ImageDraw.Draw(image)
    for x in [62, 762]:
        ink.line((x, 0, x, 465), 0, 2)
    for y in [120, 184, 212, 240, 268, 350]:
        ink.line((62, y, 762, y), 0, 2)
    monkeypatch.setattr(ruled_scans.Panel, "line", lambda *a: [word("SHEET3OF7", 400, 200)])

    def read(*texts):
        values = iter(texts)
        return ruled_scans.sheet_hint(
            image, (802, 820, 962, 945), lambda *a: [word(next(values, "??"), 40, 50, 15, 100)]
        )

    v = read("ASBUILT", "ASBUILT")
    assert v["review_required"] and v["method"] == "ocr" and "value" not in v and "key" not in v
    assert not read("ASBUILT", "ASBULT")
    assert not read("NOTASBUILT", "NOTASBUILT")
    monkeypatch.setattr(ruled_scans.Panel, "line", lambda *a: [word("DRAFT", 400, 200)])
    assert not read("ASBUILT", "ASBUILT")


def test_general_note_in_another_drawing_cannot_supply_units(monkeypatch):
    words = row("REFER TO DRAWING", 850, 30)
    values = [
        dict(key="drawing_id", label="Drawing number (divided title)"),
        dict(key="revision", label="Revision (divided title)"),
    ]
    monkeypatch.setattr(recognition, "region", lambda *a: None)
    monkeypatch.setattr(
        recognition,
        "tess_words",
        lambda api, img, rect, *a: (
            words if rect[1] < 81 else row("DRAWING STATUS FOR INFORMATION", 850, 926)
        ),
    )
    monkeypatch.setattr(ruled_scans, "footer", lambda *a: (values, None))
    hits, figures = [], []
    assert scan_frames._divided(None, None, hits, figures, [])
    assert hits == values and figures == []


@pytest.mark.parametrize("width", [1, 9, 128, 1024])
def test_exact_hatching_band_limit(width):
    data = bytes((width + 7) // 8)
    assert raster._exact_band(data, width, False)
    zipped = zlib.compress(data)
    assert raster._exact_band(zipped, width, True)
    assert raster._exact_band(zipped + b"\n", width, True)
    assert not raster._exact_band(zipped[:-1], width, True)
    assert not raster._exact_band(zipped + zipped, width, True)
    assert not raster._exact_band(zipped + b"X", width, True)
    assert not raster._exact_band(zlib.compress(data * 4), width, True)
    assert not raster._exact_band(data, 1025, False)
